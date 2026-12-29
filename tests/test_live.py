import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from bots import live, sources
from bots.competitor_intelligence import live_competitors
from bots.shared.store import Store


class LiveTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = Store(":memory:")
        self.addCleanup(self.db.db.close)
        self.now = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.today = self.now.astimezone(live.IST).date()
        self.tracker = self.dir / "input.json"
        self.record = dict(id="User-A", kind="distributor", city="Guntur", stage="demo", permission="demo")
        self.save_tracker()
        self.cli = argparse.ArgumentParser()
        live.add_live(self.cli.add_subparsers())

    def save_tracker(self, **changes):
        data = dict(sample=False, as_of=self.now.isoformat(), businesses=[self.record])
        self.tracker.write_text(json.dumps({**data, **changes}), encoding="utf8")

    def get(self, *opts, callback=None):
        def offline(req):
            raise AssertionError("Unexpected network request")
        with httpx.Client(transport=httpx.MockTransport(callback or offline)) as client:
            return live.collect(self.cli.parse_args(["live", *opts]), self.db, client)

    def test_demo_and_stale_inputs_fail_before_write(self):
        for updates in ({"sample": True}, {"as_of": (self.now - timedelta(days=2)).isoformat()}):
            self.save_tracker(**updates)
            with self.assertRaises(ValueError):
                self.get("--tracker", str(self.tracker), "--no-public")
            self.assertEqual(self.db.latest(), {})

    @patch("bots.live.sources.youtube_feed", return_value=[dict(title="New route", views=22, url="https://youtube.com/")])
    @patch("bots.live.website", return_value=dict(status=200, elements={"title": True}))
    def test_public_sources_and_recovery(self, website, videos):
        row = dict(name="Vyapar", source="https://vyaparapp.in/", observation="inventory")
        failure = dict(name="Vyapar", source=row["source"], status="unavailable")
        with patch("bots.live.watch.collect", side_effect=[([row], []), ([], [failure]),
                                                          ([dict(row, observation="inventory, UPI")], [])]):
            first, failed = self.get()
            self.assertFalse(failed)
            self.assertIn("New route", first["bots"]["marketing"][2]["video_share_draft"])
            self.assertEqual(first["bots"]["monitoring"]["checked"], 1)
            self.assertEqual(first["bots"]["video"]["channel_uploads"][0]["views"], 22)
            self.assertNotIn("ExampleCo", str(first))
            second, failed = self.get()
            self.assertEqual(failed, ["competitors"])
            self.assertEqual(second["bots"]["competitors"], [failure])
            third, failed = self.get()
            self.assertEqual(third["bots"]["competitors"][0]["new_mentions"], ["UPI"])
            self.assertEqual(self.db.latest(), third)

    def test_visible_mentions_only(self):
        page = "<h1>Vyapar</h1>" + "<p>Inventory</p>" * 60 + "<script>UPI</script>"
        self.assertEqual(live_competitors.observe("Vyapar", page), "inventory")
        with self.assertRaises(ValueError):
            live_competitors.observe("Vyapar", "Blocked")

    def test_waitlist_read_only(self):
        path = self.dir / "waitlist.db"
        db = sqlite3.connect(path)
        db.execute("create table waitlist_signup(id, business_type, source, created_at, consent, phone)")
        db.executemany("insert into waitlist_signup values(?, 'fmcg', 'home-demo', '2026-01-01', ?, 'private')",
                       [(4, 1), (5, 0)])
        db.commit()
        db.close()
        with patch.dict(os.environ, BOLCASH_WAITLIST_SQLITE=str(path), BOLCASH_WAITLIST_DSN=""):
            report, failed = self.get("--no-public", "--waitlist")
        self.assertFalse(failed)
        self.assertEqual(report["bots"]["leads"][0]["alias"], "WEB-4")
        self.assertEqual(report["bots"]["operations"]["counts"]["website_demo_requests"], 1)
        self.assertEqual(report["bots"]["sales"], [])
        self.assertNotIn("private", str(report))
        self.assertNotIn("WEB-5", str(report))

    def test_whatsapp_stop_precedes_later_message(self):
        events, mapping = self.dir / "events", self.dir / "map"
        mapping.write_text('{"12345678":"User-A"}')
        def event(body, mid):
            msg = {"from": "12345678", "timestamp": str(int(self.now.timestamp()) + mid),
                   "text": {"body": body}, "id": str(mid), "type": "text"}
            value = {"metadata": {"phone_number_id": "101"}, "messages": [msg]}
            return json.dumps({"object": "whatsapp_business_account",
                               "entry": [{"changes": [{"field": "messages", "value": value}]}]})
        opts = ["--no-public", "--tracker", str(self.tracker), "--whatsapp"]
        with patch.dict(os.environ, WA_EVENTS=str(events), WA_ALIASES=str(mapping), WA_PHONE_NUMBER_ID="101"):
            events.write_text(event("hello", 1))
            report, failed = self.get(*opts)
            self.assertIn("draft", report["bots"]["sales"][0])
            self.assertNotIn("12345678", str(report))
            events.write_text(event("STOP", 2) + "\n" + event("private text", 3))
            report, _ = self.get(*opts)
            self.assertEqual(report["bots"]["sales"], [])
            self.assertTrue(self.db.blocked("User-A"))
            self.assertNotIn("private text", str(report))
            events.write_text("{")
            with self.assertRaises(ValueError):
                self.get(*opts)
            self.assertEqual(self.db.latest(), report)

    def test_missing_credentials_and_failed_source(self):
        with patch.dict(os.environ, {}, clear=True):
            report, failed = self.get("--no-public", "--youtube", "--gsc", "--health")
        self.assertEqual(set(failed), {"youtube", "gsc", "health"})
        self.assertTrue(report["bots"]["monitoring"]["incidents"])

    def test_google_sources_discovery_and_outcomes(self):
        day = self.today
        start, repeat = str(day - timedelta(days=15)), str(day - timedelta(days=8))
        def respond(req):
            if req.url.host == "sheets.googleapis.com":
                self.assertEqual(len(req.url.params.get_list("ranges")), 4)
                controls = [["mode", "live"], ["as_of", self.now.isoformat()], ["campaign", "route"], ["slot", 1]]
                businesses = [["id", "city", "kind", "stage", "start", "first", "repeat", "assigned",
                               "variant", "campaign", "complete"],
                              ["Alias-A", "City", "agency", "pilot", start, start, repeat, start, "B", "route", True]]
                tickets = [["id", "role", "version", "language", "question"],
                           ["Case-A", "owner", "v1", "en", "install bolcash"]]
                return httpx.Response(200, json={"valueRanges": [{"values": x} for x in
                                      [controls, businesses, tickets, [["name", "status"], ["api", 503]]]]})
            if req.url.host == "api.search.brave.com":
                return httpx.Response(200, json={"web": {"results": [{"title": "Firm", "url": "https://example.org"}]}})
            if req.url.host == "androidpublisher.googleapis.com":
                return httpx.Response(200, json={"reviews": [{"authorName": "private-name", "comments": [
                    {"userComment": {"text": "crash private-feedback", "starRating": 1}}]}]})
            items = {"channels": [{"contentDetails": {"relatedPlaylists": {"uploads": "uploads"}}}],
                     "playlistItems": [{"contentDetails": {"videoId": "abcd"}}],
                     "videos": [{"id": "abcd", "snippet": {"title": "Test clip", "channelId": "channel",
                                  "publishedAt": start}, "statistics": {"viewCount": "7"}}]}
            return httpx.Response(200, json={"items": items[req.url.path.split("/")[-1]]})
        with patch.dict(os.environ, BOLCASH_SHEET_ID="book", BOLCASH_CHANNEL_ID="channel",
                        SHEETS_ACCESS_TOKEN="secret", BRAVE_API_KEY="secret",
                        PLAY_ACCESS_TOKEN="secret", YOUTUBE_API_KEY="secret"):
            report, failed = self.get("--no-public", "--sheets", "--play", "--youtube",
                                      "--discover", "Guntur", callback=respond)
        self.assertFalse(failed)
        bots = report["bots"]
        self.assertEqual(bots["pilots"]["repeats"], 1)
        self.assertEqual(bots["learning"]["groups"]["B"]["success"], 1)
        self.assertEqual(bots["support"][1]["recent_play_reviews"]["mentions"]["stability"], 1)
        self.assertEqual(bots["video"]["channel_uploads"][0]["views"], 7)
        self.assertEqual(bots["partners"][0]["title"], "Firm")
        self.assertEqual(bots["leads"][0]["title"], "Firm")
        self.assertIn("503", bots["operations"]["priorities"][0])
        for private in ["secret", "private-name", "private-feedback"]:
            self.assertNotIn(private, str(self.db.latest()))
