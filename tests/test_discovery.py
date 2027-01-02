"""Phase 4 regional discovery and approved drafts. No external requests."""
from datetime import date, datetime, timedelta
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import httpx
from bots.lead_generation import qualified as q, zoho as z
from tests.test_outreach import HOST, ADDR, OWNER, business
from tests.test_zoho import Client, wire

DAY = date.today()
SIGNALS = "Hyderabad FMCG distributor supplying retailers with daily delivery"


def candidates(*domains):
    return q.rank([dict(url="https://"+host+"/", title="Search result", description=SIGNALS)
                   for host in domains])


def inspect(url, extra="", contact=None, status=200, signals=SIGNALS):
    host = q.website(url)
    address = "info@"+host if contact is None else contact
    def fetch(target, timeout):
        if target.endswith("robots.txt"):
            return 404,""
        if target.endswith("/contact"):
            return 200,"Contact us "+address
        return status,f'<title>{host.split(".")[0]}</title>{signals} {extra}<a href="/contact">Contact</a>'
    return q.inspect_site(url,fetch)


class Discovery(unittest.TestCase):
    def test_both_states_every_run_with_two_or_more_queries(self):
        for days in range(30):
            for n in range(2,13):
                batch=q.topics_for("both",n,DAY+timedelta(days=days))
                places={name.split(" / ")[0] for name,_ in batch}
                self.assertEqual(len(batch),n)
                self.assertTrue(places.intersection(q.MARKETS["telangana"]))
                self.assertTrue(places.intersection(q.ANDHRA))

    def test_short_snippet_needs_live_city_and_business_evidence(self):
        def respond(request):
            return httpx.Response(200,json={"web":{"results":[dict(
                url="https://bluefoods.in/",title="Wholesale FMCG",description="Supplies kiranas")]}})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            rows,n=q.search("key","Warangal wholesale",client)
        self.assertEqual(n,1)
        self.assertEqual(rows[0]["cities"],["Warangal"])
        self.assertFalse(q.shortlist(rows,{}, {},{},DAY,inspect)[0])

    def test_bad_site_or_missing_contact_never_recommended(self):
        for opts in [dict(status=503),dict(status=404),dict(contact=""),dict(extra="domain for sale"),
                     dict(extra="we are a logistics company"),dict(extra="permanently closed"),
                     dict(signals="E-commerce services"),dict(contact="care@another.in")]:
            with self.subTest(opts=opts):
                rows,_=q.shortlist(candidates(HOST),{},{},{},DAY,lambda url:inspect(url,**opts))
                self.assertFalse(rows)

    def test_site_proof_outranks_search_text(self):
        def lookup(url):
            if HOST in url:
                return inspect(url, "Our sales team handles retailer dues.", "info@bluefoods.in Phone +91 61234 51234")
            return inspect(url,contact="Tel: 9123456789")
        rows,_=q.shortlist(candidates("applefoods.in",HOST),{},{},{},DAY,lookup)
        self.assertEqual([(r["host"],r["score"]) for r in rows],[(HOST,100),("applefoods.in",65)])
        self.assertTrue(rows[0]["phone"] and rows[0]["email"])
        self.assertFalse(rows[1]["email"])
        self.assertEqual(rows[0]["evidence"]["contacts"][ADDR],"https://bluefoods.in/contact")

    def test_limits_and_duplicate_channels(self):
        hosts=[f"brand{n}.in" for n in range(75)]
        lookup=Mock(side_effect=inspect)
        rows,totals=q.shortlist(candidates(*hosts),{},{},{},DAY,lookup)
        self.assertEqual((len(rows),lookup.call_count,totals["over"]),(20,60,15))
        rows,_=q.shortlist(candidates(*hosts[:3]),{},{},{},DAY,
                           lambda url:inspect(url,contact="Phone +91 61234 51234"))
        self.assertEqual(len(rows),1)

    def test_suppress_domain_recipient_and_saved_phone(self):
        lookup=Mock(side_effect=inspect)
        book=business()
        mail={"records":{"contacted.in":{"sent":DAY.isoformat()}},
              "blocked":[q.fingerprint("info@other.in")]}
        rows,_=q.shortlist(candidates(HOST,"www.contacted.in","sub.contacted.in","other.in"),
                           book,mail,{},DAY,lookup)
        self.assertEqual(lookup.call_count,1)
        self.assertFalse(rows)
        rows,_=q.shortlist(candidates("other.in"),business(contact="+916123451234"),{},{},DAY,
                           lambda url:inspect(url,contact="Tel: 6123451234"))
        self.assertFalse(rows)

    def test_report_history_and_same_day_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for _ in range(2):
                rows,report=q.discovery_run(folder,candidates(HOST),20,"Both","HTTP 429",inspect)
                self.assertEqual(len(rows),1)
            self.assertEqual((folder/"daily-report.txt").read_text("utf-8-sig"),report)
            for text in ["Below target",HOST,"HTTP 429","not connected"]:
                self.assertIn(text,report)
            history=(folder/"discovery-history.json").read_text()
            self.assertNotIn(ADDR,history+report)
            self.assertNotIn(HOST,history)
            self.assertNotIn("Search result",report)
            lookup=Mock()
            self.assertFalse(q.shortlist(candidates(HOST),{},{},json.loads(history),DAY+timedelta(days=1),lookup)[0])
            lookup.assert_not_called()
            self.assertEqual(q.recent_history(folder,DAY+timedelta(days=30)),{})

    def test_replies_demo_requests_and_bookings(self):
        mail={"provider":"zoho","updated":DAY.isoformat(),"records":{
            "request.in":dict(reply=DAY.isoformat(),interest="Demo requested"),
            "closed.in":dict(reply=DAY.isoformat(),interest="Demo requested",stop="yes"),
            "yesterday.in":dict(reply=(DAY-timedelta(days=1)).isoformat())}}
        _,totals=q.shortlist([],{},mail,{},DAY)
        report=q.daily_report([],business(stage="Demo booked"),mail,totals,0,"Both","",datetime.now())
        for expected in ("Replies today · 2","Latest reply yesterday · 1","Pending demonstrations · 2",
                         "closed.in · Paused","request.in · Requested",HOST+" · Booked"):
            self.assertIn(expected,report)

    def test_live_run_with_missing_search_still_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,LOCALAPPDATA=tmp), \
                patch.object(q,"live",side_effect=q.Problem("quota")),patch.object(q,"verify_customers",return_value={}), \
                patch.object(q,"server_for") as server,patch.object(q.webbrowser,"open_new_tab",return_value=True), \
                patch.object(q,"console"),patch.object(q.sys,"argv",["review","--region","both","--queries","12"]):
            done=threading.Event()
            done.set()
            server.return_value=(server,"http://127.0.0.1/",done)
            self.assertEqual(q.main(),1)
            self.assertIn("Search incomplete",(Path(tmp)/"Bolcash/Leads/daily-report.txt").read_text("utf-8-sig"))


class Introductions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)/"Bolcash"/"Leads"
        self.folder.mkdir(parents=True)
        self.book=business()
        self.client=Client()
        self.folders=z.mailboxes(self.client)
        self.enterContext(patch.object(z,"SENDER_KEY",q.fingerprint(OWNER)))
        self.enterContext(patch("builtins.print"))
        self.state=z.sync(self.folder,self.client,self.folders,OWNER,self.book)
        self.ev=inspect("https://"+HOST+"/")
        self.token=q.intro_token(HOST,self.book[HOST],self.state)

    def queue(self):
        self.book[HOST]=q.confirm_intro(HOST,self.book,self.state,self.ev,self.token)

    def process(self):
        return z.approved_introductions(self.folder,self.client,self.folders,OWNER,self.book,self.state)

    def test_review_approval_and_cancellation(self):
        path=self.folder/"reviews.json"
        path.write_text(json.dumps(self.book))
        server,url,_=q.server_for(self.folder,[],0,"Review",checks={HOST:self.ev})
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        with server,httpx.Client(trust_env=False,headers={"Origin":"http://"+urlsplit(url).netloc}) as client:
            try:
                page=client.get(url).text
                token=re.search('name="permission" value="([0-9a-f]+)"',page)[1]
                self.assertEqual(token,self.token)
                form=dict(operation="queue_intro",source=HOST)
                self.assertEqual(client.post(url,data=form).status_code,400)
                self.assertEqual(client.post(url,data=dict(form,permission=token)).status_code,303)
                self.assertEqual(q.read_book(path)[HOST]["intro_key"],token)
                self.assertIn("Cancel queued introduction",client.get(url).text)
                self.assertEqual(client.post(url,data=dict(form,operation="cancel_intro")).status_code,303)
                self.assertNotIn("intro_key",q.read_book(path)[HOST])
            finally:
                server.shutdown()

    def test_no_permission_or_changed_evidence(self):
        self.process()
        self.queue()
        with patch.object(q,"inspect_site",return_value={}):
            self.process()
        with patch.object(q,"inspect_site",return_value=self.ev):
            self.book[HOST]["name"]="Changed name"
            self.process()
        self.client.append.assert_not_called()

    def test_new_activity_after_approval_blocks_append(self):
        self.queue()
        self.client.mail["Sent Items"]=wire(subject="Other subject")
        with patch.object(q,"inspect_site",return_value=self.ev):
            self.process()
        self.client.append.assert_not_called()

    def test_real_sync_path_and_read_only(self):
        self.queue()
        (self.folder/"reviews.json").write_text(json.dumps(self.book))
        self.client.login=Mock(return_value=("OK",[]))
        with patch.dict(os.environ,LOCALAPPDATA=str(self.folder.parents[1])), \
                patch.object(z,"settings",return_value=(OWNER,"imappro.zoho.in","test")), \
                patch.object(q,"inspect_site",return_value=self.ev) as inspect_site, \
                patch.object(z.imaplib,"IMAP4_SSL") as connect:
            connect.return_value.__enter__.return_value=self.client
            self.assertEqual(z.main(["sync","--read-only"]),0)
            inspect_site.assert_not_called()
            for _ in range(2):
                self.assertEqual(z.main(["sync"]),0)
        self.client.append.assert_called_once()
        target,flag,_,raw=self.client.append.call_args.args
        self.assertEqual((target,flag),('"Drafts"',r"(\Draft)"))
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual((msg["From"],msg["To"]),(OWNER,ADDR))
        body=msg.get_body().get_content()
        for phrase in ["Blue Foods","eight of ten","play.google.com"]:
            self.assertIn(phrase,body)
        self.assertNotIn("attached",body)

    def test_expired_approval(self):
        self.queue()
        self.book[HOST]["intro_date"]=(DAY-timedelta(days=2)).isoformat()
        with patch.object(q,"inspect_site") as check:
            self.process()
            check.assert_not_called()
        self.client.append.assert_not_called()

    def test_uncertain_append_cannot_be_repeated(self):
        self.queue()
        self.client.append.side_effect=TimeoutError()
        with patch.object(q,"inspect_site",return_value=self.ev):
            with self.assertRaises(q.Problem):
                self.process()
            self.state=z.sync(self.folder,self.client,self.folders,OWNER,self.book)
            self.process()
        self.client.append.assert_called_once()
