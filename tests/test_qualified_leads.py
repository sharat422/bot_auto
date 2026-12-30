"""Offline checks for the Windows lead review and its local browser forms."""
import json
import tempfile
import threading
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
import sys
from urllib.parse import urlsplit

import httpx

from bots.lead_generation import qualified as leads

SOURCE = Path(leads.__file__)
SIGNALS = ("Hyderabad FMCG distributor supplying retailers. Our sales team "
           "tracks retailer dues and operates a fleet.")


def row(host, text=SIGNALS, title="Example Foods"):
    return {"url": f"https://{host}/", "title": title, "description": text}


class Ranking(unittest.TestCase):
    def test_directory_only_results_yield_no_prospects(self):
        hosts = ["www.justdial.com", "dir.indiamart.com", "lotwaala.com",
                 "yappe.in", "www.vanik.com", "getdistributors.com"]
        self.assertEqual(leads.rank([row(host) for host in hosts]), [])

    def test_excludes_irrelevant_results(self):
        examples = [
            row("first.in", "Hyderabad software distributor"),
            row("second.in", "Chennai FMCG distributor"),
            row("third.in", "Hyderabad grocery store"),
            row("fourth.in", title="Jobs in Hyderabad"),
            row("fifth.in", title="Distribution software"),
            row("sixth.in", title="Hyderabad, Sindh"),
        ]
        self.assertEqual(leads.rank(examples), [])

    def test_stage_depends_on_channel_and_workflow(self):
        candidates = leads.rank([
            row("second.in", "Secunderabad grocery wholesaler with vans and a sales team"),
            row("first.in", "Hyderabad FMCG distributor with delivery routes serving retailers"),
            row("third.in", "Hyderabad FMCG wholesaler"),
        ])
        self.assertEqual([(c["host"], c["priority"], c["score"]) for c in candidates], [
            ("first.in", True, 80), ("second.in", False, 75), ("third.in", False, 55)
        ])

    def test_best_page_per_host_without_stacking_evidence(self):
        first = row("www.firm.in", "Hyderabad FMCG wholesaler with retailers")
        second = row("firm.in", "Hyderabad FMCG distributor with vans")
        picked = leads.rank([first, second, second])
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0]["score"], 70)
        self.assertFalse(picked[0]["priority"])
        self.assertEqual(leads.rank([first, row("firm.in")])[0]["score"], 100)

    def test_unusable_links_are_ignored(self):
        for link in ["javascript:alert(1)", "http://example.org/", "https://127.0.0.1",
                     "https://user@firm.in", "https://a.in\\@example.org", "file:///etc/",
                     "https://invalid host.in/", "https://local.lan", None]:
            with self.subTest(link=link):
                self.assertFalse(leads.website(link))

    def test_single_search_does_not_include_secret_in_query(self):
        calls = []

        def respond(request):
            calls.append(request)
            self.assertEqual(request.url.params["country"], "IN")
            self.assertEqual(request.url.params["count"], "20")
            self.assertNotIn("fixture-secret", str(request.url))
            self.assertEqual(request.headers["X-Subscription-Token"], "fixture-secret")
            return httpx.Response(200, json={"web": {"results": [
                row("firm.in"), row("www.justdial.com")
            ]}})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            ranked, count = leads.search("fixture-secret", leads.THEMES[0][1], client)
        self.assertEqual((len(calls), len(ranked), count), (1, 1, 2))

    def test_provider_errors_never_echo_the_response_body(self):
        for code in (401, 403, 422, 429, 500):
            transport = httpx.MockTransport(lambda _: httpx.Response(code, text="private"))
            with self.subTest(code=code), httpx.Client(transport=transport) as client:
                with self.assertRaises(leads.Problem) as caught:
                    leads.search("placeholder", "example", client)
                self.assertIn(str(code), str(caught.exception))
                self.assertNotIn("private", str(caught.exception))


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.form = dict(source="firm.in", domain="www.firm.in", name="Verified business",
                         decision="fit", identity="yes", trade="yes", operations="yes")

    def decide(self, **changes):
        return leads.decide({**self.form, **changes}, {"firm.in"}, {})[1]["status"]

    def test_only_verified_needs_and_permission_can_qualify(self):
        for field in ("identity", "trade", "operations", "name", "domain"):
            with self.subTest(field=field), self.assertRaises(leads.Problem):
                self.decide(**{field: ""})
        self.assertEqual(self.decide(), "Fit verified")
        self.assertEqual(self.decide(need=leads.NEEDS[0]), "Fit verified")
        self.assertEqual(self.decide(pilot="yes"), "Fit verified")
        self.assertEqual(self.decide(pilot="yes", need=leads.NEEDS[0]), "Qualified")
        with self.assertRaises(leads.Problem):
            self.decide(domain="unrelated.in")

    def test_do_not_contact_stays_suppressed(self):
        book = {"firm.in": {"status": "Do not contact"}}
        with self.assertRaises(leads.Problem):
            leads.decide(self.form, set(book), book)

    def test_offline_shortlist_uses_distinct_domains(self):
        hosts = [leads.website(pick[1]) for pick in leads.PICKS]
        self.assertTrue(all(hosts))
        self.assertEqual(len(hosts), len(set(hosts)))
        with patch.object(leads, "live") as live:
            page = leads.render([], 0, "Offline", {}, "/sample/", offline=True)
            self.assertIn("JasKaur Enterprises", page)
            live.assert_not_called()

    def test_cli_dispatch_does_not_open_a_dashboard_database(self):
        from bots import __main__ as cli
        with patch.object(sys, "argv", ["bots", "qualify", "--offline"]), \
                patch.object(leads, "main", return_value=0) as review, \
                patch.object(cli, "Store") as store, self.assertRaises(SystemExit) as exit_info:
            cli.main()
        self.assertEqual(exit_info.exception.code, 0)
        self.assertTrue(review.call_args.args[0].offline)
        store.assert_not_called()

    def test_existing_qualification_runner_keeps_its_original_backup(self):
        runner = self.folder / "bolcash_daily_leads.py"
        original = self.folder / "bolcash_daily_leads.before-qualification.py"
        original.write_bytes(b"v1")
        runner.write_bytes(b"v2")
        with patch.object(leads, "ORIGINAL", leads.signature(b"v1")), \
                patch.object(leads, "PREVIOUS_REVIEW", leads.signature(b"v2")):
            leads.change_runner(self.folder)
            self.assertEqual(runner.read_bytes(), SOURCE.read_bytes())
            self.assertEqual(original.read_bytes(), b"v1")
            leads.change_runner(self.folder, restore=True)
            self.assertEqual(runner.read_bytes(), b"v1")

    def test_browser_review_saves_only_independent_checks(self):
        rows = leads.rank([row("firm.in", title="&lt;script&gt;example&lt;/script&gt;")])
        server, url, finished = leads.server_for(self.folder, rows, 1, "Daily")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        origin = "http://" + urlsplit(url).netloc
        with httpx.Client(trust_env=False, headers={"Origin": origin}) as client:
            page = client.get(url)
            self.assertNotIn("<script>", page.text)
            self.assertIn("no-store", page.headers["cache-control"])
            self.assertEqual(list(self.folder.iterdir()), [])
            self.assertEqual(client.post(url, data=self.form,
                                         headers={"Origin": "https://elsewhere.in"}).status_code, 403)
            self.assertEqual(client.post(url, data=self.form, headers={"Origin": "null"}).status_code, 403)
            self.assertEqual(client.post(url, data=self.form).status_code, 303)
            saved = json.loads((self.folder / "reviews.json").read_text())
            self.assertEqual(set(saved["firm.in"]), {"status", "name", "need", "checked"})
            self.assertNotIn(SIGNALS, json.dumps(saved))
            self.assertNotIn(SIGNALS, client.get(url).text)
            self.assertEqual(client.post(url + "close").status_code, 200)
            self.assertTrue(finished.wait(2))

    def test_install_and_restore_preserve_old_bytes_and_reject_local_edits(self):
        runner = self.folder / "bolcash_daily_leads.py"
        previous = b"# known runner\r\n"
        runner.write_bytes(previous)
        with patch.object(leads, "ORIGINAL", sha256(previous.strip()).hexdigest()):
            leads.change_runner(self.folder)
            self.assertEqual(runner.read_bytes(), SOURCE.read_bytes())
            leads.change_runner(self.folder, restore=True)
            self.assertEqual(runner.read_bytes(), previous)
            runner.write_bytes(b"# edited locally")
            with self.assertRaises(leads.Problem):
                leads.change_runner(self.folder)
            self.assertEqual(runner.read_bytes(), b"# edited locally")


if __name__ == "__main__":
    unittest.main()
