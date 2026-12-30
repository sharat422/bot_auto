"""Regression tests for acquisition. All network fixtures are synthetic."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx

from bots.lead_generation import qualified as q, pipeline_sheets as sheets

TEXT = "Hyderabad FMCG distributor supplying retailers with daily delivery and cash collections"
SITE = "https://samplefoods.in/"
FORM = dict(name="Sample Foods",source="samplefoods.in",domain="samplefoods.in",decision="fit",
            trade="yes",operations="yes",identity="yes",stage="Contacted",
            segment="Route delivery", follow="2026-12-30",approved="yes")


def listing(url=SITE,title="Sample Foods",text=TEXT):
    return dict(title=title,description=text,url=url)


def fixture(url, timeout):
    if url.endswith("robots.txt"):
        return 404,""
    if url == SITE:
        return 200, f'<h1>Sample Foods</h1>{TEXT}<a href="/contact">Call</a>'
    return 200, """<script>sales@samplefoods.in</script><form>office@samplefoods.in</form>
        <p>person@samplefoods.in</p><a href="mailto:info@samplefoods.in">Write</a>
        <a href="tel:+916123451234">Call</a> <p>info@other.in</p>"""


def decide(old=None, **changes):
    return q.decide({**FORM,**changes},{"samplefoods.in"},
                    {"samplefoods.in":old} if old else {})[1]


class Discovery(unittest.TestCase):
    def test_screenshot_cases_and_unseen_variants(self):
        self.assertFalse(q.rank([
            listing("https://spirestock.com/"), listing("https://www.okcredit.in/"),
            listing("https://someone.in/blog/distributors"),
            listing(title="FMCG Distributors in Hyderabad: Check out the complete list here"),
            listing(title="Outlet Sales Analysis FMCG Distributor India"),
            listing(title="FMCG brands exporter", text="Distribution in Uppal Hyderabad"),
        ]))
        self.assertTrue(q.rank([listing(title="Importer and exporter of spices")]))

    def test_multiple_searches_deduplicate_and_keep_partial_results(self):
        responses = iter([httpx.Response(200,json={"web":{"results":[listing(text="Hyderabad FMCG wholesaler")]}}),
                          httpx.Response(200,json={"web":{"results":[listing()]}}),
                          httpx.Response(429)])
        transport = httpx.MockTransport(lambda request:next(responses))
        with httpx.Client(transport=transport) as client:
            rows,count,err = q.discover("fixture",["one","two","three","stop"],client,lambda _:None)
        self.assertEqual((len(rows),count,rows[0]["priority"]),(1,2,True))
        self.assertIn("429",err)

    def test_extraction_only_from_allowed_pages(self):
        ev = q.inspect_site(SITE,fixture)
        self.assertEqual(ev["state"],"Company site match")
        self.assertEqual(ev["contacts"],{"+916123451234":SITE+"contact","info@samplefoods.in":SITE+"contact"})
        self.assertFalse(q.inspect_site(SITE,lambda *_:(200,"User-agent: *\nDisallow: /"))["pages"])

    def test_different_host_redirect_skipped(self):
        calls = []
        def fetch(url,timeout):
            calls.append(url)
            return (404,"") if url.endswith("robots.txt") else (302,"https://other.in/")
        self.assertFalse(q.inspect_site(SITE,fetch)["pages"])
        self.assertEqual(calls,[SITE+"robots.txt",SITE])

    def test_private_resolution_never_connects(self):
        for ip in ["127.0.0.1","169.254.169.254","10.0.0.1","::1","::ffff:127.0.0.1"]:
            with patch.object(q.socket,"getaddrinfo",return_value=[(None, (ip,443))]), \
                    patch.object(q.socket,"create_connection") as connect, self.assertRaises(q.Problem):
                q.fetch_page(SITE,1)
            connect.assert_not_called()

    def test_respects_budget_and_skips_suppressed_domains(self):
        domains = ["samplefoods.in", "jaskaurenterprises.com"]+[f"brand{i}.in" for i in range(8)]
        hits = q.rank([listing(f"https://{d}/") for d in domains])
        queue = q.research_queue(hits, {"samplefoods.in":{"status":"Do not contact"}},
                                 lambda url:q.inspect_site(url,fixture))
        self.assertEqual(len(queue),8)
        self.assertEqual(sum("evidence" in row for row in queue),5)
        self.assertFalse(set(domains[:2]) & {r["host"] for r in queue})

    def test_site_software_heading_excluded(self):
        def fetch(url, timeout):
            return (404,"") if url.endswith("robots.txt") else (200,"<title>FMCG ERP software</title>"+TEXT)
        self.assertEqual(q.inspect_site(SITE,fetch)["state"],"Excluded")


class Pipeline(unittest.TestCase):
    def test_gates_and_followup(self):
        old = decide()
        self.assertEqual(q.due_list({"firm.in":old},"2026-12-30"),[("2026-12-30","firm.in")])
        self.assertFalse(q.due_list({"firm.in":old},"2026-12-29"))
        for values in [dict(stage="Pilot active"),dict(stage="Won"),dict(follow="n/a"),dict(stage="other")]:
            with self.assertRaises(q.Problem):
                decide(old,**values)
        new = decide(old,stage="Won",pilot="yes",need=q.NEEDS[0])
        self.assertFalse(new["follow"])
        self.assertEqual([event[1] for event in new["history"]],["Contacted","Won"])
        self.assertEqual(q.outcomes({"firm.in":new})["Route delivery"],[1,1])
        self.assertNotIn("approved",decide(new,decision="block"))

    def test_manual_channels_require_a_public_business_source(self):
        lead = decide()
        q.save_channel("samplefoods.in",lead,dict(manual="office@samplefoods.in",manual_url=SITE),{})
        self.assertEqual(lead["contact"],"office@samplefoods.in")
        q.save_channel("samplefoods.in",lead,dict(remove_contact="yes"),{})
        self.assertNotIn("contact",lead)
        for url,value in [(SITE,"person@samplefoods.in"),("https://different.in/","info@samplefoods.in")]:
            with self.assertRaises(q.Problem):
                q.save_channel("samplefoods.in",lead,dict(manual=value,manual_url=url),{})

    def test_learning_requires_five_outcomes(self):
        row = q.rank([listing()])[0]
        wins = {str(i):decide(stage="Won",segment="Retailer collections",pilot="yes",need=q.NEEDS[0]) for i in range(5)}
        neutral = q.priority(row,{},q.outcomes({}))
        self.assertLess(q.priority(row,{},q.outcomes(wins)),neutral)
        wins.pop("0")
        self.assertEqual(q.priority(row,{},q.outcomes(wins)),neutral)

    def test_approved_only_snapshot_with_no_contact_data(self):
        book = {"samplefoods.in":dict(decide(),contact="info@samplefoods.in"),
                "other.in":decide(approved="no"),"blocked.in":decide(decision="block")}
        data = sheets.snapshot(book)
        self.assertEqual(len(data),2)
        self.assertNotIn("@",json.dumps(data))
        self.assertNotIn("other.in",json.dumps(data))

    def test_snapshot_idempotent_guard_and_withdrawal(self):
        rows = sheets.snapshot({"samplefoods.in":decide()})
        remote = []
        writes = []
        def mock(request):
            self.assertIn("BolcashPipeline!",request.url.path)
            if request.method=="GET":
                return httpx.Response(200,json={"values":remote})
            self.assertEqual(request.url.params["valueInputOption"],"RAW")
            writes.append(json.loads(request.content)["values"])
            remote[:] = [row for row in writes[-1] if any(row)]
            return httpx.Response(200,json={})
        with httpx.Client(transport=httpx.MockTransport(mock)) as client:
            for data in [rows,rows,[sheets.HEADERS]]:
                sheets.sync(client,"abc","token",data)
            self.assertEqual(len(writes),2)
            self.assertEqual(writes[-1][-1],[""]*8)
            remote.append(["manual edit"])
            with self.assertRaises(q.Problem):
                sheets.sync(client,"abc","token",rows)
            self.assertEqual(len(writes),2)

    def test_previous_review_and_contact_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"reviews.json"
            prior = {"okcredit.in":dict(name="Old entry",status="Not a fit",need="",checked="2026-12-30")}
            path.write_text(json.dumps(prior))
            rows = q.rank([listing()])
            server,url,_ = q.server_for(root,rows,1,"Route sales")
            worker = threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            with server, patch.object(q,"inspect_site",return_value=q.inspect_site(SITE,fixture)), \
                    httpx.Client(trust_env=False,headers={"Origin":"http://"+urlsplit(url).netloc}) as client:
                try:
                    form = dict(FORM,channel="info@samplefoods.in")
                    self.assertEqual(client.post(url,data=form).status_code,400)
                    self.assertEqual(client.post(url,data=dict(source="samplefoods.in",operation="research")).status_code,303)
                    self.assertIn("info@samplefoods.in",client.get(url).text)
                    self.assertEqual(client.post(url,data=form).status_code,303)
                    saved = q.read_book(path)
                    self.assertEqual(saved["okcredit.in"],prior["okcredit.in"])
                    self.assertEqual(saved["samplefoods.in"]["source_url"],SITE+"contact")
                    self.assertNotIn(TEXT,path.read_text())
                    self.assertIn("Update review and follow-up",client.get(url).text)
                    self.assertEqual(client.post(url,data=dict(FORM,decision="block")).status_code,303)
                    self.assertNotIn("info@",path.read_text())
                    self.assertNotIn("info@",client.get(url).text)
                finally:
                    server.shutdown()
