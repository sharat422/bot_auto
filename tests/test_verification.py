"""Local company verification and approval. All sites and mail are synthetic."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx

from bots.lead_generation import qualified as q, pipeline_sheets
from tests.test_acquisition import SITE, FORM, fixture, TEXT

HOST = "samplefoods.in"
NAMED = "person@"+HOST
ROLE = "info@"+HOST
DAY = (date.today()-timedelta(days=4)).isoformat()


def activity(address=NAMED, **changes):
    record=dict(sent=DAY,last=DAY,recipient=q.fingerprint(address),confirmed=True,
                campaign=True,count=1,sequence=[DAY])
    record.update(changes)
    return dict(provider="zoho",account="owner",blocked=[],records={HOST:record},updated=DAY)


def inspect(address=NAMED, fetch=fixture):
    return q.inspect_site(SITE,fetch,recipient=q.fingerprint(address) if address else None)


class Verify(unittest.TestCase):
    def test_new_company_requires_single_business_email_and_proof(self):
        ev=inspect(None)
        self.assertEqual(ev["company"],"Sample Foods")
        self.assertEqual(q.proposed_contact(HOST,ev,{}, {})[:2],(ROLE,SITE+"contact"))
        self.assertNotIn(NAMED,str(ev))
        ev["contacts"]["sales@"+HOST]=SITE
        self.assertIsNone(q.proposed_contact(HOST,ev,{},{}))
        self.assertIsNone(q.proposed_contact(HOST,dict(ev,proof=None),{},{}))

    def test_matching_named_address_only_for_prior_recipient(self):
        ev=inspect()
        self.assertNotIn(NAMED,ev["contacts"])
        self.assertEqual(q.proposed_contact(HOST,ev,{},activity())[:2],(NAMED,SITE+"contact"))
        self.assertNotIn(NAMED,str(inspect(ROLE)))
        self.assertIsNone(q.proposed_contact(HOST,ev,{},activity(ROLE)))
        self.assertIsNone(q.proposed_contact(HOST,inspect("other@"+HOST),{},activity("other@"+HOST)))
        with self.assertRaises(q.Problem):
            q.save_channel(HOST,dict(status="Fit verified"),dict(manual=NAMED,manual_url=SITE),ev)

    def test_brand_mailbox_on_partial_site_is_only_an_address_match(self):
        addr="samplefoods999@gmail.com"
        def fetch(url,timeout):
            if url.endswith("robots.txt"):
                return 404,""
            return 200,"<title>Sample Foods | Wholesale</title>"+addr
        ev=inspect(addr,fetch)
        self.assertFalse(ev["contacts"])
        self.assertNotIn("proof",ev)
        self.assertEqual(q.proposed_contact(HOST,ev,{},activity(addr))[0],addr)
        self.assertIn("independent check",q.proposal_field(HOST,ev,{},activity(addr)))
        self.assertFalse(q.proposed_contact(HOST,ev,{},{}))

    def test_do_not_use_hidden_text_unrelated_mail_or_blocked_pages(self):
        for addr in ("sales@"+HOST,"office@"+HOST,"info@other.in"):
            self.assertNotIn("matched",inspect(addr))
        self.assertNotIn("matched",inspect(fetch=lambda *_:(200,"User-agent: *\nDisallow: /")))
        self.assertNotIn("matched",inspect(fetch=lambda *_:(301,"https://another.in/")))
        def closed(url,timeout):
            return (404,"") if url.endswith("robots.txt") else (200,"<title>Sample Foods</title>permanently closed "+NAMED)
        self.assertEqual(inspect(fetch=closed)["state"],"Excluded")

    def test_contact_page_hint_is_fetched_and_must_match(self):
        visited=[]
        def fetch(url,timeout):
            visited.append(url)
            if url.endswith("robots.txt"):
                return 404,""
            if url==SITE+"feedback-and-contact-us":
                return 200,"<div>Business contact "+NAMED+"</div>"
            return 200,"<title>Sample Foods</title>"+TEXT
        with patch.dict(q.CONTACT_PAGES,{HOST:SITE+"feedback-and-contact-us"}):
            ev=inspect(fetch=fetch)
            self.assertEqual(ev["matched"][NAMED],SITE+"feedback-and-contact-us")
            self.assertNotIn("matched",inspect(ROLE,fetch))
        self.assertFalse(any("@" in url for url in visited))

    def test_skip_suppressed_held_and_duplicate_mail(self):
        ev=inspect()
        for field in ("stop","hold","reply","bounce","draft","follow_reserved"):
            state=activity(**{field:DAY})
            self.assertIsNone(q.proposed_contact(HOST,ev,{},state))
            self.assertNotIn(HOST,q.verification_sites({},state))
        for state in (activity(count=2),activity(confirmed=False),activity(campaign=False),
                      dict(activity(),provider="gmail"),dict(activity(),blocked=[q.fingerprint(NAMED)])):
            self.assertIsNone(q.proposed_contact(HOST,ev,{},state))
        for old in ({HOST:dict(status="Do not contact")},{HOST:dict(status="Not a fit")},
                    {HOST:dict(status="Fit verified",contact=ROLE)},
                    {"another.in":dict(status="Fit verified",contact=NAMED)}):
            self.assertIsNone(q.proposed_contact(HOST,ev,old,activity()))

    def test_batch_is_bounded_and_has_no_side_effects(self):
        book={f"firm{i}.in":dict(status="Fit verified") for i in range(12)}
        before=json.dumps(book)
        def unavailable(*args,**kwargs):
            raise OSError()
        checks=q.verify_customers(book,{},unavailable)
        self.assertEqual(len(checks),6)
        self.assertTrue(all(ev["state"]=="Manual check needed" for ev in checks.values()))
        self.assertEqual(json.dumps(book),before)

    def test_proposal_is_invalidated_on_history_change_or_conflicting_input(self):
        ev=inspect()
        token=q.proposed_contact(HOST,ev,{},activity())[2]
        for mail,other in [(activity(ROLE),{}),(activity(reply=DAY),{}),(activity(),{"manual":ROLE}),
                           (activity(),{"remove_contact":"yes"}),(activity(),{"channel":ROLE})]:
            with self.assertRaises(q.Problem):
                q.accept_contact(HOST,dict(status="Fit verified"),dict(accept_contact=token,**other),ev,{},mail)

    def test_form_prefill_approval_history_and_no_permission_grant(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            reviews=folder/"reviews.json"
            activity_path=folder/"zoho-activity.json"
            activity_path.write_text(json.dumps(activity()))
            server,url,_=q.server_for(folder,[],0,"Customer verification",checks={HOST:inspect()})
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            with server,httpx.Client(trust_env=False,headers={"Origin":"http://"+urlsplit(url).netloc}) as client:
                try:
                    page=client.get(url).text
                    self.assertFalse(reviews.exists())
                    self.assertIn("Customer verification · 1 to review",page)
                    self.assertIn('name="name" value="Sample Foods"',page)
                    self.assertIn('<option selected>Contacted</option>',page)
                    self.assertIn('href="'+SITE+'contact"',page)
                    self.assertNotIn('name="auto_drafts" value="yes" checked',page)
                    token=re.search(r'name="accept_contact" value="([0-9a-f]+)"',page)[1]
                    form=dict(FORM,accept_contact=token,approved="",follow="")
                    self.assertEqual(client.post(url,data=dict(form,trade="")).status_code,400)
                    activity_path.write_text(json.dumps(activity(stop=DAY)))
                    self.assertEqual(client.post(url,data=form).status_code,400)
                    self.assertNotIn(NAMED,client.get(url).text)
                    self.assertFalse(reviews.exists())
                    activity_path.write_text(json.dumps(activity()))
                    self.assertEqual(client.post(url,data=form).status_code,303)
                    book=q.read_book(reviews)
                    lead=book[HOST]
                    self.assertEqual((lead["contact"],lead["source_url"]),(NAMED,SITE+"contact"))
                    self.assertEqual(lead["history"],[[DAY,"Contacted"]])
                    self.assertNotIn("auto_to",lead)
                    self.assertEqual(len(pipeline_sheets.snapshot(book)),1)
                    self.assertTrue(q.eligible(HOST,book,activity(),True))
                    for state,follow in ((activity(),False),(activity(ROLE),True),(activity(stop=DAY),True)):
                        with self.assertRaises(q.Problem):
                            q.eligible(HOST,book,state,follow)
                    self.assertNotIn('name="accept_contact"',client.get(url).text)
                finally:
                    server.shutdown()

    def test_no_acceptance_no_email_and_old_phone_is_retained(self):
        old=dict(status="Fit verified",contact="+916123451234",source_url=SITE,contact_date=DAY)
        q.accept_contact(HOST,old,{},inspect(),{},activity())
        self.assertEqual(old["contact"],"+916123451234")
        self.assertNotIn("public_recipient",old)

    def test_verification_mode_avoids_brave_and_offline_avoids_web(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,LOCALAPPDATA=tmp), \
                patch.object(q,"verify_customers",return_value={}) as verify, \
                patch.object(q,"live") as live, patch.object(q,"server_for") as server, \
                patch.object(q.webbrowser,"open_new_tab",return_value=True),patch.object(q,"console"):
            finished=threading.Event()
            finished.set()
            server.return_value=(server,"http://127.0.0.1/",finished)
            for flag in ("--offline","--verify"):
                with patch.object(q.sys,"argv",["review",flag]):
                    self.assertEqual(q.main(),0)
                self.assertEqual(verify.call_count,int(flag=="--verify"))
            live.assert_not_called()

    def test_six_company_review_checks_only_the_three_open_contacts(self):
        hosts=[q.website(p[1]) for p in q.PICKS]
        self.assertEqual(len(hosts),6)
        mail=activity()
        mail["records"]={host:activity("info@"+host)["records"][HOST] for host in hosts}
        for host in (hosts[0],hosts[2]):
            mail["records"][host]["count"]=2
            mail["records"][host].pop("sequence")
        mail["records"][hosts[3]]["draft"]=DAY
        book={host:dict(name=host,status="Fit verified",need="",checked=DAY) for host in hosts[-2:]}
        def check(url,cities,recipient):
            host=q.website(url)
            self.assertEqual(recipient,q.fingerprint("info@"+host))
            return dict(state="Partial match",pages=[url],tags=[],contacts={},matched={"info@"+host:url})
        checks=q.verify_customers(book,mail,check)
        self.assertEqual(set(checks),{hosts[1],hosts[4],hosts[5]})
        page=q.render([],0,"Customer verification",book,"/",mail=mail,evidence=checks)
        self.assertEqual(page.count('name="accept_contact"'),3)
        self.assertIn("Customer verification · 3 to review",page)
        self.assertIn("Multiple prior emails",page)
        self.assertIn("Existing Zoho draft",page)
