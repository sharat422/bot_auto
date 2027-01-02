"""Offline Zoho transport and sender checks with synthetic accounts."""
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bots.lead_generation import gmail, mailbox, qualified as q, zoho as z
from tests.test_outreach import business, ADDR, HOST, OWNER, PLAY


def wire(sender=OWNER, recipient=ADDR, body="Introduction", subject=mailbox.SUBJECT, reply=False):
    msg=EmailMessage(policy=policy.SMTP)
    msg["From"]=sender
    msg["To"]=recipient
    msg["Subject"]=subject
    msg["Message-ID"]="<response@example.org>" if reply else "<intro@example.org>"
    if reply:
        msg["In-Reply-To"]="<intro@example.org>"
    msg.set_content(body)
    return msg.as_bytes()


class Client:
    def __init__(self,**mail):
        self.mail=mail
        self.append=Mock(return_value=("OK",[]))
        self.reads=[]
        self.searches=[]

    def list(self):
        return "OK",[b'(\\HasNoChildren) "/" "INBOX"', b'(\\Sent) "/" "Sent Items"',
                     b'(\\Drafts) "/" "Drafts"', b'(\\Junk) "/" Spam']

    def select(self,name,readonly):
        assert readonly
        self.name=name.strip('"')
        return "OK",[]

    def uid(self,cmd,uid,expr):
        raw=self.mail.get(self.name)
        if cmd=="SEARCH":
            self.searches.append((self.name,expr))
            return "OK",[b"7" if raw else b""]
        assert cmd=="FETCH" and uid==b"7" and "BODY.PEEK" in expr
        self.reads.append((self.name,expr))
        return "OK",[(b'7 (UID 7 INTERNALDATE "10-Dec-2026 01:00:00 +0000" BODY[] {123}',raw),b")"]


class Zoho(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.video=self.folder/"demo.mp4"
        self.video.write_bytes(b"1234ftypabcd")
        self.args=SimpleNamespace(action="draft",domain=HOST,follow_up=False,video=self.video,
                                  create=True,confirm_permission=True)
        self.enterContext(patch.object(z,"SENDER_KEY",q.fingerprint(OWNER)))
        self.enterContext(patch("builtins.print"))

    def scan(self,client):
        return z.sync(self.folder,client,z.mailboxes(client),OWNER,business())

    def test_sender_and_server_are_restricted(self):
        self.assertEqual(z.check_sender(OWNER.upper()),OWNER)
        for wrong in ("test@example.org","other@gmail.com","impostor",""):
            with self.assertRaises(q.Problem):
                z.check_sender(wrong)
        for host in ("imap.zoho.com","imappro.zoho.in","imappro.zoho.com.au"):
            self.assertEqual(z.check_server(host),host)
        for bad in ("imappro.zoho.com.evil.net","imappro.zoho.com:993","imappr.zoho.com","localhost"):
            with self.assertRaises(q.Problem):
                z.check_server(bad)

    def test_inbox_sent_and_drafts_scan(self):
        client=Client(**{"Sent Items":wire(),"INBOX":wire(ADDR,OWNER,"Interested",reply=True)})
        state=self.scan(client)
        row=state["records"][HOST]
        self.assertEqual(row["count"],1)
        self.assertTrue(row["reply"])
        self.assertEqual(q.mail_view(business(),state)[HOST]["stage"],"Replied")
        self.assertIn("Zoho Mail activity",q.render([],0,"x",business(),"/",mail=state))
        self.assertIn("BODY.PEEK[HEADER]",client.reads[0][1])
        self.assertTrue(any(ADDR in expr for _,expr in client.searches))
        for secret in (ADDR,OWNER,"Interested","<intro@example.org>"):
            self.assertNotIn(secret,(self.folder/z.ACTIVITY).read_text())
        self.assertEqual(self.scan(client)["records"],state["records"])

    def test_stop_and_delivery_report(self):
        client=Client(INBOX=wire(ADDR,OWNER,"Do not email me again",reply=True))
        self.assertIn("stop",self.scan(client)["records"][HOST])
        bounce=wire("mailer-daemon@example.org",OWNER,"Final-Recipient: rfc822; "+ADDR,"Delivery failure")
        state=self.scan(Client(INBOX=bounce))
        self.assertIn("bounce",state["records"][HOST])
        self.assertIn("stop",state["records"][HOST])

    def test_draft_uses_pinned_from_and_reply_to(self):
        client=Client()
        state=self.scan(client)
        self.args.create=False
        z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),state,self.args)
        client.append.assert_not_called()
        self.args.create=True
        z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),state,self.args)
        target,flag,_,raw=client.append.call_args.args
        self.assertEqual((target,flag),('"Drafts"',r"(\Draft)"))
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual((msg["From"],msg["Reply-To"],msg["To"]),(OWNER,OWNER,ADDR))
        self.assertIn(PLAY,msg.get_body().get_content())
        self.assertEqual(next(msg.iter_attachments()).get_payload(decode=True),self.video.read_bytes())
        with self.assertRaises(q.Problem):
            z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),self.scan(client),self.args)
        client.append.assert_called_once()

    def test_follow_up_and_other_alias(self):
        self.args.follow_up=True
        client=Client(**{"Sent Items":wire(sender="alias@example.org")})
        with self.assertRaises(q.Problem):
            z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),self.scan(client),self.args)
        client.mail["Sent Items"]=wire()
        with patch.object(q,"date") as clock:
            clock.today.return_value.isoformat.return_value="2030-01-01"
            book=business(follow="2029-12-31")
            z.draft(self.folder,client,z.mailboxes(client),OWNER,book,self.scan(client),self.args)
        msg=BytesParser(policy=policy.default).parsebytes(client.append.call_args.args[-1])
        self.assertEqual(msg["From"],OWNER)
        self.assertFalse(list(msg.iter_attachments()))

    def test_no_mailbox_write_on_failed_scan_or_missing_permission(self):
        client=Client()
        state=self.scan(client)
        self.args.confirm_permission=False
        with self.assertRaises(q.Problem):
            z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),state,self.args)
        client.uid=Mock(return_value=("NO",[]))
        with self.assertRaises(q.Problem):
            self.scan(client)
        client.append.assert_not_called()
        self.assertEqual(q.mail_state(self.folder),state)

    def test_failed_append_reserves_and_legacy_history_preserved(self):
        client=Client()
        client.append.return_value=("NO",[])
        for attempt in range(2):
            with self.assertRaises(q.Problem):
                z.draft(self.folder,client,z.mailboxes(client),OWNER,business(),self.scan(client),self.args)
        client.append.assert_called_once()
        with self.assertRaises(q.Problem):
            gmail.run(self.folder,self.args)

    def test_legacy_contacts_are_held_on_switch(self):
        legacy={"account":"legacy","records":{HOST:{"sent":"2026-01-01"}},"blocked":["prior"]}
        (self.folder/"gmail-activity.json").write_text(json.dumps(legacy))
        state=self.scan(Client())
        self.assertIn("hold",state["records"][HOST])
        self.assertIn("prior",state["blocked"])
        self.assertEqual(json.loads((self.folder/"gmail-activity.json").read_text()),legacy)

    def test_missing_drafts_folder_and_unsupported_schedule(self):
        client=Client()
        client.list=Mock(return_value=("OK",[b'() "/" INBOX',b'() "/" Sent']))
        with self.assertRaises(q.Problem):
            z.mailboxes(client)
        with patch.object(z.subprocess,"run") as run:
            z.schedule("07:05")
            cmd=run.call_args.args[0]
            self.assertIn("zoho_daily.py",cmd[cmd.index("/TR")+1])
            self.assertNotIn("--create",cmd)
            with self.assertRaises(q.Problem):
                z.schedule("26:00")

    def test_scheduled_launcher_syncs_and_replaces_stale_status(self):
        script = Path(z.__file__).with_name("zoho_daily.py")
        root = self.folder / "Bolcash" / "Leads"
        root.mkdir(parents=True)
        status = root / "zoho-status.txt"
        status.write_text("old OK")
        client = Client(**{"Sent Items": wire()})
        client.login = Mock(return_value=("OK", []))
        with (patch.dict(os.environ, LOCALAPPDATA=str(self.folder)),
              patch.object(sys, "path", sys.path[:]),
              patch.object(z, "settings", return_value=(OWNER, "imappro.zoho.in", "test")) as settings,
              patch.object(z.imaplib, "IMAP4_SSL") as connect,
              self.assertRaises(SystemExit) as result):
            connect.return_value.__enter__.return_value = client
            runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(result.exception.code, 0)
        settings.assert_called_once_with(root, False)
        client.append.assert_not_called()
        self.assertTrue(client.searches)
        self.assertIn(HOST, q.mail_state(root)["records"])
        self.assertNotIn("old", status.read_text())
        self.assertTrue(status.read_text().strip().endswith(" OK"))

    def test_scheduled_launcher_logs_missing_setup_from_other_directory(self):
        script = Path(z.__file__).resolve().with_name("zoho_daily.py")
        root = self.folder / "Bolcash" / "Leads"
        root.mkdir(parents=True)
        status = root / "zoho-status.txt"
        status.write_text("old OK")
        result = subprocess.run([sys.executable, "-E", str(script)], cwd=self.folder,
                                env=dict(os.environ, LOCALAPPDATA=str(self.folder)),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("old OK", status.read_text())
        self.assertIn(result.stdout.strip(), status.read_text())
