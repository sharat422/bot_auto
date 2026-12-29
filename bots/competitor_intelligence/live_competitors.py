"""Bolcash homepage monitor. Run from the bot_auto root with
python -m bots.competitor_intelligence.live_competitors

Only fetches three fixed public pages. Stores results in data/competitors-live.db.
Mentions reflect website copy, not verified features or release dates.
"""
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
import json
import re
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bots.engine import run
from bots.shared.models import Snapshot
from bots.shared.store import Store

SITES = {
    "Vyapar": "https://vyaparapp.in/",
    "myBillBook": "https://mybillbook.in/",
    "Bizom": "https://bizom.com/",
}
TOPICS = {
    "GST billing": r"gst[- ](?:compliant )?(?:billing|invoic\w*)",
    "inventory": r"inventory|stock(?:s| tracking)?",
    "bill scanning": r"ocr|scan (?:a |and record )?purchase bill|scan to bill",
    "Mira AI": r"mira ai",
    "payment reminders": r"payment reminders?|reminders? (?:for|on) payments?",
    "WhatsApp": r"whatsapp",
    "UPI": r"upi",
    "van sales": r"van sales",
    "distribution": r"distribution|distributor management",
    "field sales": r"salesman tracking|field sales|sales force automation",
    "returns": r"sales returns?|purchase returns?|billing, returns",
    "order tracking": r"order tracking|order capture",
    "offline": r"offline|without internet",
    "collections": r"collections?",
}
DB = Path("data/competitors-live.db")


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"style", "script", "template", "svg"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"style", "script", "template", "svg"}:
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


class FixedURLs(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Redirected. Check the official URL manually.")


def fetch(url):
    req = Request(url, headers={"User-Agent": "BolcashCompetitorMonitor/1.0",
                                "Accept": "text/html", "Accept-Language": "en-IN,en"})
    with build_opener(FixedURLs()).open(req, timeout=20) as response:
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise ValueError("Expected an HTML page with HTTP 200")
        raw = response.read(4000001)
        if len(raw) > 4000000:
            raise ValueError("Page above 4 MB limit")
        return raw.decode(response.headers.get_content_charset() or "utf-8", "replace")


def observe(name, html):
    page = PageText()
    page.feed(html)
    page.close()
    text = " ".join(" ".join(page.parts).split()).casefold()
    if len(text) < 500 or name.casefold() not in text:
        raise ValueError("Incomplete or unrecognized page")
    found = [label for label, pattern in TOPICS.items()
             if re.search(r"\b(?:" + pattern + r")\b", text)]
    if not found:
        raise ValueError("No recognized topics. Review the page before updating history.")
    return ", ".join(found)


def collect(download=fetch):
    rows, errors = [], []
    for name, url in SITES.items():
        try:
            rows.append(dict(name=name, source=url, observation=observe(name, download(url))))
        except (ValueError, LookupError, HTTPException, OSError) as exc:
            errors.append(dict(name=name, source=url, status="unavailable", error=type(exc).__name__))
    return rows, errors


def monitor(download=fetch, path=DB):
    rows, errors = collect(download)
    current = []
    if rows:
        snapshot = Snapshot(as_of=datetime.now(timezone.utc), sample=False,
                            businesses=[], competitors=rows)
        path.parent.mkdir(exist_ok=True, parents=True)
        db = Store(path)
        try:
            report = run(snapshot, db)
            fresh = {row["name"] for row in rows}
            # The suite remembers last good rows even if a website is down.
            for item in report["bots"]["competitors"]:
                if item["name"] not in fresh:
                    continue
                item = dict(item)
                if item["status"] == "changed":
                    old = set(item["previous"].split(", "))
                    new = set(item["observation"].split(", "))
                    item["new_mentions"] = sorted(new - old)
                    item["missing_mentions"] = sorted(old - new)
                current.append(item)
        finally:
            db.db.close()
    return current + errors


if __name__ == "__main__":
    result = monitor()
    print(json.dumps(result, indent=2))
    if any(row["status"] == "unavailable" for row in result):
        sys.exit(1)
