"""Offline Phase 3 workflows with a simulated Zoho mailbox and clock."""
from datetime import date, datetime, timedelta
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import httpx

from bots.lead_generation import qualified as q, zoho as z
from tests.test_outreach import ADDR, OWNER, HOST, business
from tests.test_zoho import Client, wire

TODAY = date.today()
KEY = q.fingerprint(ADDR)


def day(offset):
    return (TODAY+timedelta(days=offset)).isoformat()


def event(offset, kind="sent", raw=None):
    timestamp = int(datetime.fromisoformat(day(offset)+"T12:00").timestamp()*1000)
    return z.parse_event(raw or wire(),timestamp,kind,OWNER)


def reply(body, offset=0, parent="<intro@example.org>", **kw):
    data = wire(ADDR,OWNER,body,reply=True,**kw).replace(b"In-Reply-To: <intro@example.org>",
                                                        b"In-Reply-To: "+parent.encode())
    return event(offset,"inbox",data)


class Sales(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.book=business(follow="",auto_to=KEY)
        self.client=Client()
        self.folders=z.mailboxes(self.client)
        self.enterContext(patch.object(z,"SENDER_KEY",q.fingerprint(OWNER)))
        self.enterContext(patch("builtins.print"))
        self.collect=self.enterContext(patch.object(z,"collect"))

    def sync(self,*events):
        self.collect.return_value=list(events)
        return z.sync(self.folder,self.client,self.folders,OWNER,self.book)

    def auto(self,*events):
        state=self.sync(*events)
        return z.approved_drafts(self.folder,self.client,self.folders,OWNER,self.book,state)

    def item(self,state):
        return q.follow_queue(self.book,state,day(0))[0]

    def sent_draft(self,offset=0):
        target,flag,_,data=self.client.append.call_args.args
        self.assertEqual((target,flag),('"Drafts"',r"(\Draft)"))
        msg=BytesParser(policy=policy.default).parsebytes(data)
        self.assertEqual((msg["From"],msg["Reply-To"],msg["To"]),(OWNER,OWNER,ADDR))
        self.assertFalse(list(msg.iter_attachments()))
        self.assertIn("Blue Foods",msg.get_content())
        self.assertIn("partial deliveries",msg.get_content())
        return event(offset,"sent",data)

    def day_three_sent(self,offset=-4,delay=0):
        # Simulate an approved day-three draft saved and sent in the past.
        intro=event(offset-3-delay)
        with patch.object(z,"date") as cal:
            cal.today.return_value=TODAY+timedelta(days=offset)
            self.auto(intro)
        return intro,self.sent_draft(offset)

    def test_day_three_and_no_duplicate_on_replay_or_deleted_draft(self):
        with patch.object(z,"date") as cal:
            cal.today.return_value=TODAY-timedelta(days=1)
            state=self.auto(event(-3))
            self.assertEqual(self.item(state)["due"],day(0))
        self.client.append.assert_not_called()
        state=self.auto(event(-3))
        self.sent_draft()
        self.assertIn("3",state["records"][HOST]["reservations"])
        self.assertNotIn("samples",state["records"][HOST])
        self.assertIn("reserved",self.item(self.auto(event(-3)))["label"])
        self.client.append.assert_called_once()

    def test_day_seven_requires_real_first_send_and_stops_at_two(self):
        intro,first=self.day_three_sent()
        self.assertNotIn("body",self.item(self.sync(intro)))
        self.auto(first,intro)
        final=self.sent_draft()
        self.assertIn(final["subject"],q.SUBJECTS[7].values())
        state=self.auto(first,final,intro)
        self.assertIn("complete",self.item(state)["label"])
        self.assertEqual(self.client.append.call_count,2)
        self.assertEqual(len(state["records"][HOST]["samples"]),2)
        self.auto(first,intro)
        self.assertEqual(self.client.append.call_count,2)

    def test_postponement_and_late_first_send(self):
        self.book[HOST]["follow"]=day(2)
        self.auto(event(-9))
        self.client.append.assert_not_called()
        self.book[HOST]["follow"]=""
        intro,first=self.day_three_sent(-1,delay=5)
        state=self.auto(intro,first)
        self.assertEqual(self.item(state)["due"],day(3))
        self.client.append.assert_called_once()

    def test_changed_subject_or_untracked_extra_send_blocks_next_step(self):
        intro,first=self.day_three_sent()
        for other in [dict(first,subject="Different"),dict(first,sender={"alias@example.org"}),
                      event(-1),dict(first,recipients={"sales@"+HOST})]:
            self.assertNotIn("body",self.item(self.auto(intro,other)))
        self.client.append.assert_called_once()

    def test_new_reply_optout_bounce_and_draft_prevent_save(self):
        for incoming in [event(0,"drafts"),reply("Thanks"),reply("Interested"),
                         reply("Not now"),reply("Unsubscribe")]:
            self.auto(event(-4),incoming)
        self.client.append.assert_not_called()
        self.assertIn("stop",self.sync(event(-4))["records"][HOST])

    def test_declines_auto_responses_and_quote_handling(self):
        for text in ("No thank you","I am not interested","Please unsubscribe","No.","ఆసక్తి లేదు"):
            self.assertEqual(reply(text)["kind"],"stop")
        for ev in (reply("Thanks\nOn Mon, Sharat wrote:\nInterested in a demo?"),
                   reply("I watched the demo"),reply("Can't schedule a demo"),
                   reply("Interested",subject="Out of office")):
            self.assertNotIn("signal",ev)
        self.assertEqual(reply("Can we schedule a demo?")["signal"],"Demo requested")
        self.assertEqual(reply("What is your pricing?")["signal"],"Pricing inquiry")

    def test_priority_and_safe_render(self):
        state=self.auto(event(-5),reply("Please schedule a demo for our private project"))
        self.assertEqual(self.item(state)["priority"],0)
        self.assertNotIn("private project",json.dumps(state))
        self.book[HOST]["name"]="<script>alert(1)</script>"
        page=q.render([],0,"Test",self.book,"/",mail=state)
        self.assertIn("Demo requested",page)
        self.assertNotIn("<script>",page)
        self.assertNotIn("--confirm-permission",page)
        self.client.append.assert_not_called()

    def test_positive_attribution_is_immutable_per_send_and_requires_a_direct_reply(self):
        intro,first=self.day_three_sent(-8)
        direct=reply("Please arrange a demo",offset=-6,parent=first["thread"])
        state=self.sync(intro,first,reply("Interested",offset=-7))
        self.assertFalse(state["records"][HOST]["samples"]["3"]["positive"])
        for _ in range(2):
            state=self.auto(intro,first,direct)
            key=state["records"][HOST]["samples"]["3"]["variant"]
            self.assertEqual(q.template_stats(state,day(0))[3][key],[1,1])
            self.assertEqual(q.template_stats(state,day(-2))[3][key],[0,0])
        state=self.auto(intro,first,direct,reply("No thanks"))
        self.assertEqual(q.template_stats(state,day(0))[3][key],[0,1])
        self.client.append.assert_called_once()

    def test_learning_favors_better_arm_and_keeps_exploring(self):
        stats=q.template_stats({},day(0))
        domains=[f"food{i}.in" for i in range(300)]
        def choices():
            return [q.variant_for(h,3,stats) for h in domains]
        neutral=choices()
        stats[3]={"A":[0,8],"B":[4,4]}
        self.assertEqual(choices(),neutral)
        stats[3]["B"]=[4,5]
        self.assertGreater(choices().count("B"),neutral.count("B"))
        self.assertIn("A",choices())

    def test_unknown_append_result_reserves_only_once(self):
        self.client.append.side_effect=TimeoutError()
        with self.assertRaises(q.Problem):
            self.auto(event(-5))
        self.auto(event(-5))
        self.client.append.assert_called_once()

    def test_explicit_approval_and_read_only_cli(self):
        self.book[HOST].pop("auto_to")
        state=self.auto(event(-3))
        self.assertIn("Blue Foods",self.item(state)["body"])
        self.book[HOST]["auto_to"]=q.fingerprint("sales@"+HOST)
        self.auto(event(-3))
        self.book[HOST]["auto_to"]=KEY
        root=self.folder/"Bolcash"/"Leads"
        root.mkdir(parents=True)
        (root/"reviews.json").write_text(json.dumps(self.book))
        self.client.login=Mock(return_value=("OK",[]))
        with patch.dict(os.environ,LOCALAPPDATA=str(self.folder)), \
                patch.object(z,"settings",return_value=(OWNER,"imappro.zoho.in","test")), \
                patch.object(z.imaplib,"IMAP4_SSL") as connect:
            connect.return_value.__enter__.return_value=self.client
            self.assertEqual(z.main(["sync","--read-only"]),0)
            self.assertEqual(z.main(["followups"]),0)
            self.client.append.assert_not_called()
            self.assertEqual(z.main(["sync"]),0)
            self.client.append.assert_called_once()

    def test_approval_and_milestones_through_review(self):
        path=self.folder/"reviews.json"
        self.book[HOST].pop("auto_to")
        path.write_text(json.dumps(self.book))
        server,url,_=q.server_for(self.folder,[],0,"test",offline=True)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        with server, httpx.Client(trust_env=False,headers={"Origin":"http://"+urlsplit(url).netloc}) as client:
            try:
                form=dict(source=HOST,domain=HOST,name="Blue Foods",decision="fit",identity="yes",
                          operations="yes",trade="yes",need=q.NEEDS[0],pilot="yes",stage="Contacted")
                self.assertEqual(client.post(url,data=dict(form,auto_drafts="yes")).status_code,303)
                self.assertEqual(q.read_book(path)[HOST]["auto_to"],KEY)
                for stage in ("Demo booked","Demo completed","Installed","Pilot active","Won"):
                    self.assertEqual(client.post(url,data=dict(form,stage=stage)).status_code,303)
                saved=q.read_book(path)[HOST]
                self.assertNotIn("auto_to",saved)
                self.assertIn("Installed <b>1</b>",client.get(url).text)
                self.assertEqual(saved["stage"],"Won")
            finally:
                server.shutdown()

    def test_no_auto_approval_from_sheets_or_prior_contacts(self):
        preexisting=self.book[HOST]
        change=dict(preexisting,contact="sales@"+HOST)
        with self.assertRaises(q.Problem):
            q.approve_drafts(change,{"auto_drafts":"yes"},preexisting)
        q.approve_drafts(change,{},preexisting)
        self.assertNotIn("auto_to",change)
        self.book={}
        with patch.object(q,"PICKS",[("Blue Foods","https://"+HOST+"/","","","")]):
            self.assertIn("verify",self.item(self.auto(event(-6)))["label"])
            self.assertIn("Multiple prior",self.item(self.auto(event(-6),event(-4)))["label"])
        self.client.append.assert_not_called()

    def test_actual_reply_arriving_before_day_seven_stops_both_replays(self):
        intro,first=self.day_three_sent()
        state=self.auto(intro,first,reply("Not interested",parent=first["thread"]))
        self.assertIn("Do not contact",self.item(state)["label"])
        self.auto(intro,first)
        self.client.append.assert_called_once()

    def test_fresh_scan_before_second_company(self):
        second="redfoods.in"
        address="info@"+second
        self.book[second]=dict(self.book[HOST],name="Red Foods",contact=address,
                               source_url="https://"+second+"/",auto_to=q.fingerprint(address))
        other=event(-4,raw=wire(recipient=address).replace(b"<intro@",b"<red@"))
        refusal=event(0,"inbox",wire(address,OWNER,"No thanks",reply=True).replace(b"<intro@",b"<red@"))
        self.collect.side_effect=[[event(-4),other],[event(-4),other,refusal]]
        state=self.auto()
        self.assertIn("stop",state["records"][second])
        self.client.append.assert_called_once()
        self.sent_draft()

    def test_old_manual_mail_can_still_receive_priority(self):
        earlier=event(-7,raw=wire(subject="Earlier discussion").replace(b"<intro@",b"<older@"))
        state=self.auto(earlier,event(-5),reply("Interested"))
        self.assertEqual(self.item(state)["priority"],0)
        self.client.append.assert_not_called()

    def test_prior_contact_outside_starter_list_gets_a_manual_review_form(self):
        self.book={}
        state=self.sync(event(-5))
        page=q.render([],0,"test",{},"/",mail=state)
        self.assertIn('href="#site-'+HOST+'"',page)
        self.assertIn('id="site-'+HOST+'"',page)
        self.assertNotIn("--confirm-permission",page)
        self.assertNotIn(ADDR,page)

    def test_hold_or_manual_sales_milestone_blocks_followup(self):
        for stage in ("Replied","Demo booked","Installed","Pilot active","Won","Lost"):
            self.book[HOST]["stage"]=stage
            self.auto(event(-4))
        self.book[HOST]["stage"]="Contacted"
        self.auto(event(-4),reply("We will be back",subject="Out of office"))
        self.client.append.assert_not_called()
