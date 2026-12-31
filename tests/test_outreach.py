"""Offline regression tests for regional discovery, Gmail sync and review."""
import base64
from datetime import date, datetime, timedelta
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import httpx

from bots.lead_generation import gmail as g, qualified as q, mailbox as m, pipeline_sheets
from bots.shared.content import PLAY

HOST = "bluefoods.in"
ADDR = "info@"+HOST
OWNER = "me@example.org"
DAY = date.today()
PAST = DAY-timedelta(days=8)


def business(**more):
    return {HOST:dict(dict(name="Blue Foods",status="Fit verified",contact=ADDR,
                           checked=PAST.isoformat(),contact_date=PAST.isoformat(),
                           source_url="https://"+HOST+"/contact",need="",stage="Research",
                           segment="Route delivery",approved=True,follow=DAY.isoformat()),**more)}


def message(kind="sent", addr=ADDR, thread="abc", body="test", day=PAST, **extra):
    inbound = kind=="in"
    h = {"From":addr if inbound else OWNER,"To":OWNER if inbound else addr,
         "Subject":m.SUBJECT,**extra}
    return dict(threadId=thread,internalDate=str(int(datetime.combine(day,datetime.min.time()).timestamp()*1000)),
                labelIds=["INBOX" if inbound else kind.upper()],
                payload=dict(headers=[dict(name=k,value=v) for k,v in h.items()],mimeType="text/plain",
                             body=dict(data=base64.urlsafe_b64encode(body.encode()).decode())))


def sync_rows(*messages,book=None,previous=None):
    return m.reduce_events(business() if book is None else book,
                           [m.parse_message(msg) for msg in messages],previous or {},OWNER)


class Regional(unittest.TestCase):
    def test_fixed_budget_and_rotation(self):
        for name,cities in q.MARKETS.items():
            topics = [q.topics_for(name,3,DAY+timedelta(days=d)) for d in range(len(cities))]
            self.assertTrue(all(len(x)==3 for x in topics))
            self.assertEqual({title.split(" / ")[0] for x in topics for title, _ in x},set(cities))

        batch = [q.topics_for("both",3,DAY+timedelta(days=d)) for d in range(5)]
        self.assertEqual(len({t.split(" / ")[0] for x in batch for t,_ in x}),15)

    def test_area_match_must_be_on_proof_page(self):
        text = "Vijayawada FMCG distributor supplying retailers with daily delivery."
        row = dict(url="https://bluefoods.in/",title="Blue Foods",description=text)
        self.assertEqual(q.rank([row]),[])
        self.assertTrue(q.rank([row],q.ANDHRA)[0]["priority"])
        def fetch(url,timeout):
            if url.endswith("robots.txt"):
                return 404,""
            if url.endswith("contact-us"):
                return 200,"Contact bluefoods100@gmail.com. Phone +91 61234 51234"
            return 200,'<title>Blue Foods</title>'+text+'<a href="/pages/contact-us">Write</a>'
        self.assertFalse(q.inspect_site(row["url"],fetch,["Warangal"])["contacts"])
        ev = q.inspect_site(row["url"],fetch,["Vijayawada"])
        self.assertIn("bluefoods100@gmail.com",ev["contacts"])
        self.assertIn("+916123451234",ev["contacts"])

    def test_subdomains_do_not_bypass_suppression(self):
        row = dict(url="https://sales.bluefoods.in/",title="Blue Foods",
                   description="Hyderabad FMCG distributor with retailer delivery")
        inspect = Mock()
        self.assertFalse(q.research_queue(q.rank([row]),business(),inspect))
        inspect.assert_not_called()


class Mail(unittest.TestCase):
    def test_match_prior_campaign_on_branded_and_domain_addresses_no_auto_fit(self):
        # Make sure pre-existing Sent evidence is found without a saved review or hardcoded addresses.
        with patch.object(q,"PICKS",[("Blue Foods","https://bluefoods.in/","","","")]):
            for address in ["bluefoods999@gmail.com","manager@bluefoods.in"]:
                state = sync_rows(message(addr=address),book={})
                self.assertEqual(state["records"][HOST]["sent"],PAST.isoformat())
                self.assertFalse(q.mail_view({},state))
                self.assertNotIn(address,json.dumps(state))
                self.assertIn("First sent",q.render([],0,"test",{},"/",mail=state))

    def test_replay_idempotent_and_manual_status_preserved(self):
        state = sync_rows(message())
        self.assertEqual(sync_rows(message(),previous=state)["records"],state["records"])
        self.assertEqual(q.mail_view(business(),state)[HOST]["stage"],"Contacted")
        self.assertEqual(q.mail_view(business(stage="Won"),state)[HOST]["stage"],"Won")
        with self.assertRaises(q.Problem):
            q.eligible(HOST,business(),state)
        reply = sync_rows(message(),message("in",body="Can we see it?",day=DAY))
        live = q.mail_view(business(),reply)
        self.assertEqual(live[HOST]["stage"],"Replied")
        self.assertFalse(q.due_list(live,DAY.isoformat()))
        self.assertFalse("Can we see it" in json.dumps(reply))
        self.assertNotIn(ADDR,json.dumps(pipeline_sheets.snapshot(live)))

    def test_suppression_and_uncertain_replies(self):
        for label, event in [
            ("stop",message("in",body="Please remove me")),
            ("stop",message("in",body="వద్దు")),
            ("stop",message("in",body="Do not email me again")),
            ("bounce",message("in",addr="postmaster@example.org",thread="new",
                              body="Final-Recipient: rfc822; "+ADDR)),
            ("bounce",message("in",thread="new",**{"X-Failed-Recipients":ADDR})),
            ("hold",message("in",thread="new")),
            ("hold",message("in",Subject="Out of office")),
            ("draft",message("draft")),
        ]:
            with self.subTest(label=label):
                state = sync_rows(message(),event)
                self.assertIn(label,state["records"][HOST])
                with self.assertRaises(q.Problem):
                    q.eligible(HOST,business(),state,True)
                self.assertFalse(q.due_list(q.mail_view(business(),state),DAY.isoformat()))
        stopped = sync_rows(message(),message("in",body="unsubscribe"))
        after = sync_rows(previous=stopped)
        self.assertEqual(q.mail_view(business(),after)[HOST]["status"],"Do not contact")
        self.assertNotIn(ADDR,q.render([],0,"test",business(),"/",mail=after))
        self.assertEqual(len(pipeline_sheets.snapshot(q.mail_view(business(),after))),1)

    def test_unrelated_mail_cannot_qualify_or_modify_review(self):
        state = sync_rows(message("in",addr="elsewhere@example.net"))
        self.assertFalse(state["records"])
        self.assertEqual(q.mail_view(business(),state),business())

    def test_only_one_due_followup_same_mailbox(self):
        state = sync_rows(message())
        self.assertTrue(q.eligible(HOST,business(),state,True))
        for book in (business(follow=""),business(follow=(DAY+timedelta(days=1)).isoformat()),
                     business(stage="Replied"),business(contact="sales@"+HOST),business(status="Not a fit")):
            with self.assertRaises(q.Problem):
                q.eligible(HOST,book,state,True)
        for st in [sync_rows(message(),message()),sync_rows(message(Subject="other"))]:
            with self.assertRaises(q.Problem):
                q.eligible(HOST,business(),st,True)
        self.assertIn("Follow-up email preview",q.render([],0,"x",business(),"/",mail=state))

    def test_missing_sent_does_not_authorize_and_removed_manual_drafts_clear(self):
        previous = sync_rows(message())
        now = sync_rows(previous=previous)
        self.assertIn("sent",now["records"][HOST])
        for follow in (False,True):
            with self.assertRaises(q.Problem):
                q.eligible(HOST,business(),now,follow)
        cleared = sync_rows(previous=sync_rows(message("draft")))
        self.assertEqual(cleared["records"],{})

    def test_duplicate_and_blocked_aliases(self):
        a = "bluefoods@gmail.com"
        book = business(contact=a)
        book["bluefoods.com"] = dict(book[HOST],contact="blue.foods+tag@gmail.com")
        with self.assertRaises(q.Problem):
            q.eligible(HOST,book,{})
        book["bluefoods.com"] = q.advance({},book["bluefoods.com"],{"status":"Do not contact"})
        with self.assertRaises(q.Problem):
            q.eligible(HOST,book,{})

    @patch("builtins.print")
    def test_api_pagination_atomic_sync_and_draft_only(self, output):
        posted = []
        def request(req):
            resource = req.url.path.split("/me/")[1]
            if req.method=="POST":
                self.assertEqual(resource,"drafts")
                posted.append(json.loads(req.content))
                return httpx.Response(200,json={"id":"draft1"})
            if resource=="profile":
                return httpx.Response(200,json={"emailAddress":OWNER})
            if resource=="messages":
                if req.url.params.get("pageToken")=="next":
                    return httpx.Response(200,json={"messages":[{"id":"1"}]})
                return httpx.Response(200,json={"messages":[{"id":"1"}],"nextPageToken":"next"})
            self.assertEqual(resource,"messages/1")
            return httpx.Response(200,json=message())
        with tempfile.TemporaryDirectory() as tmp, httpx.Client(transport=httpx.MockTransport(request)) as c:
            folder = Path(tmp)
            api = g.Gmail(c)
            state = g.sync(folder,api,business())
            self.assertEqual(state["records"][HOST]["count"],1)
            self.assertEqual(state,q.mail_state(folder))
            with patch.object(api,"owner",return_value="other@example.com"),self.assertRaises(q.Problem):
                g.sync(folder,api,business())
            with patch.object(api,"message",side_effect=ValueError),self.assertRaises(ValueError):
                g.sync(folder,api,business())
            self.assertEqual(state,q.mail_state(folder))
            args = SimpleNamespace(domain=HOST,follow_up=True,video=None,create=True,confirm_permission=False)
            with self.assertRaises(q.Problem):
                g.draft(folder,api,business(),state,args)
            self.assertFalse(posted)
            args.confirm_permission = True
            g.draft(folder,api,business(),state,args)
            with self.assertRaises(q.Problem):
                g.draft(folder,api,business(),g.sync(folder,api,business()),args)
            self.assertEqual(len(posted),1)
            wire = base64.urlsafe_b64decode(posted[0]["message"]["raw"])
            msg = BytesParser(policy=policy.default).parsebytes(wire)
            self.assertEqual(msg["To"],ADDR)
            self.assertIn(PLAY,msg.get_content())
            self.assertFalse(list(msg.iter_attachments()))

    def test_intro_video_and_uncertain_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            video = folder/"demo.mp4"
            video.write_bytes(b"1234ftypabcd")
            msg = g.compose(business()[HOST],False,video)
            self.assertIn("Blue Foods",msg.get_body().get_content())
            self.assertIn(PLAY,msg.get_body().get_content())
            self.assertEqual(next(msg.iter_attachments()).get_payload(decode=True),video.read_bytes())
            args = SimpleNamespace(domain=HOST,follow_up=False,video=video,create=True,confirm_permission=True)
            api = Mock()
            api.create.side_effect=TimeoutError()
            with self.assertRaises(q.Problem):
                g.draft(folder,api,business(),sync_rows(),args)
            with self.assertRaises(q.Problem):
                g.draft(folder,api,business(),sync_rows(previous=q.mail_state(folder)),args)
            api.create.assert_called_once()

    def test_no_overlap_with_scheduled_task(self):
        with tempfile.TemporaryDirectory() as tmp, q.pipeline_lock(Path(tmp)):
            with self.assertRaises(q.Problem), q.pipeline_lock(Path(tmp)):
                self.fail("lock not held")

    @patch("builtins.print")
    def test_schedule_is_sync_only(self, output):
        with patch.object(g.subprocess,"run") as run:
            g.schedule("07:45")
            cmd = run.call_args.args[0]
            self.assertIn("gmail_daily.py",cmd[cmd.index("/TR")+1])
            self.assertNotIn("--create",cmd)
            with self.assertRaises(q.Problem):
                g.schedule("24:99")
