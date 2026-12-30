"""Regression cases from the Hyderabad sales review. No external requests."""
import unittest
from bots.lead_generation import qualified as q

SIGNALS = "Hyderabad FMCG distributor supplying retailers with daily delivery"


def inspect(body, title="Blue Foods", contact=""):
    def fetch(url, timeout):
        if url.endswith("robots.txt"):
            return 404, ""
        if url.endswith("/contact"):
            return 200, "<h1>Contact</h1>info@bluefoods.in " + contact
        return 200, f'<title>{title}</title><p>{body}</p><a href="/contact">Contact</a>'
    return q.inspect_site("https://bluefoods.in/", fetch)


class Evidence(unittest.TestCase):
    def test_six_bad_sources_are_removed(self):
        cases = [
            ("melvillereview.com", "Doorstep Kirana Wholesale Grocery Suppliers - Melville Review", ""),
            ("firstbloomindia.com", "First Bloom", "Actively onboarding distributors in major Indian cities"),
            ("magicpin.in", "J. M. Kirana Wholesale and Retail", "The outlet has shutdown."),
            ("businessoptions.in", "Distributor Opportunities", "Logistics company available for sale"),
            ("brandstory.in", "FMCG Creator Partnerships Agency", ""),
            ("supergatilogistics.com", "FMCG Distribution Transport | Retail Part Load", ""),
        ]
        for host, title, body in cases:
            for domain in (host, "previously-unknown.in"):
                with self.subTest(domain=domain,title=title):
                    self.assertFalse(q.rank([dict(url="https://"+domain+"/", title=title,
                                                  description=SIGNALS+" "+body)]))

    def test_site_identity_required(self):
        result = inspect(SIGNALS, title="Some Other Supplier")
        self.assertEqual(result["state"],"Partial match")
        self.assertFalse(result["contacts"])

    def test_separate_contact_page_cannot_complete_business_evidence(self):
        result = inspect("We supply Hyderabad FMCG wholesale goods.", contact="Retailers and daily delivery")
        self.assertFalse(result["contacts"])
        self.assertNotIn("proof",result)

    def test_recruiting_brands_are_not_local_distributors(self):
        result = inspect("Onboarding distributors in Hyderabad. "+SIGNALS)
        self.assertEqual(result["state"], "Excluded")
        self.assertFalse(result["contacts"])

    def test_proof_and_contact_have_separate_source_links(self):
        result = inspect(SIGNALS)
        self.assertEqual(result["proof"], "https://bluefoods.in/")
        self.assertEqual(result["contacts"]["info@bluefoods.in"],"https://bluefoods.in/contact")

    def test_three_queues_and_redaction(self):
        rows = q.rank([dict(url="https://bluefoods.in/", title="Blue Foods",
                            description=SIGNALS+" call +91 61234 51234 or care@portal.in")])
        for proof, count in [(None,0),(inspect("Incomplete"),0),(inspect(SIGNALS),1)]:
            evidence = {"bluefoods.in":proof} if proof else {}
            page = q.render(rows,20,"Sales",{},"/review/",evidence=evidence)
            self.assertIn(f"Site matches · {count}",page)
            self.assertIn(f"Manual checks · {1-count}",page)
            self.assertNotIn("care@portal.in",page)
            self.assertNotIn("61234 51234",page)
            self.assertEqual("info@bluefoods.in" in page,bool(count))
