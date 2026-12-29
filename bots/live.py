"""Live collection and review workflow. No posting, customer messages or source writes."""
import os
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener

import httpx

from . import sources
from .competitor_intelligence import live_competitors as watch
from .engine import run
from .seo_articles.search_console import search_console
from .shared.connectors import discover, copywriter
from .shared.models import Snapshot, Service, Competitor, IST
from .technical_monitoring.health import probe

SECTIONS = "operations leads partners sales support pilots learning competitors monitoring seo video marketing".split()


def add_live(sub):
    job = sub.add_parser("live", help="Collect real inputs and create a private review report")
    inputs = job.add_mutually_exclusive_group()
    inputs.add_argument("--tracker", type=Path, help="Fresh non-sample CRM JSON")
    inputs.add_argument("--sheets", action="store_true", help="Read private Google Sheets tracker")
    for flag, help_text in {
        "waitlist": "Read the Bolcash website waitlist",
        "whatsapp": "Read verified local WhatsApp events and alias map",
        "play": "Read recent Play reviews",
        "youtube": "Read public channel performance",
        "gsc": "Read Google Search Console",
        "health": "Check a configured backend health endpoint",
        "ai": "Request draft copy from the configured model",
        "no-public": "Skip default website, competitor and channel feed requests",
    }.items():
        job.add_argument("--" + flag, action="store_true", help=help_text)
    job.add_argument("--discover", metavar="CITY", help="Look up businesses through Brave Search")
    job.add_argument("--only", choices=SECTIONS, help="Filter the printed review. All selected sources still run.")


class Website(HTMLParser):
    def __init__(self):
        super().__init__()
        self.flags = {"title": False, "description": False, "h1": False, "canonical": False}
        self.section = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("title", "h1"):
            self.section = tag
        if tag == "meta" and attrs.get("name") == "description" and attrs.get("content"):
            self.flags["description"] = True
        if tag == "link" and attrs.get("rel") == "canonical" and attrs.get("href"):
            self.flags["canonical"] = True

    def handle_endtag(self, tag):
        if tag == self.section:
            self.section = None

    def handle_data(self, data):
        if self.section and data.strip():
            self.flags[self.section] = True


def website():
    url = "https://www.bolcash.com/"
    try:
        with build_opener(watch.FixedURLs()).open(
            Request(url, headers={"User-Agent": "BolcashWebsiteCheck/1.0"}), timeout=15
        ) as response:
            if response.headers.get_content_type() != "text/html":
                raise ValueError("Unexpected content type")
            text = response.read(2000001)
            if len(text) > 2000000:
                raise ValueError("Page too large")
            page = Website()
            page.feed(text.decode("utf8", "replace"))
            return {"url": url, "status": response.status, "elements": page.flags}
    except HTTPError as exc:
        return {"url": url, "status": exc.code}


def read_tracker(args, client, now):
    if args.sheets:
        s = sources.sheets(client)
    elif args.tracker:
        s = Snapshot.model_validate_json(args.tracker.read_text(encoding="utf-8-sig"))
    else:
        if args.whatsapp:
            raise ValueError("WhatsApp requires a tracker with explicit permissions")
        s = Snapshot(sample=False, businesses=[], as_of=now, slot=now.astimezone(IST).date().toordinal())
    if s.sample or not timedelta(0) <= now - s.as_of <= timedelta(hours=24):
        raise ValueError("Live mode needs a non-sample tracker from the last 24 hours, never a future date")
    return s


def collect(args, db, client):
    if db.latest().get("sample"):
        raise ValueError("Use a separate live database")
    now = datetime.now(timezone.utc)
    s = read_tracker(args, client, now)
    tracker = bool(args.sheets or args.tracker)
    status = {}
    if tracker:
        status["tracker"] = {"state": "ok", "as_of": s.as_of.isoformat(),
                             "businesses": len(s.businesses), "tickets": len(s.questions)}
    else:
        status["tracker"] = {"state": "not configured"}
    s.as_of = now

    def attempt(name, enabled, callback):
        if not enabled:
            status[name] = {"state": "not configured"}
            return None
        try:
            value = callback()
        except Exception as exc:
            # URLs, provider bodies, validation inputs and DSNs can contain private information.
            status[name] = {"state": "unavailable", "error": type(exc).__name__}
            if isinstance(exc, httpx.HTTPStatusError):
                status[name]["http"] = exc.response.status_code
            return None
        status[name] = {"state": "ok"}
        return value

    if args.whatsapp:
        # A malformed event file must never allow a draft based on older consent.
        info = sources.whatsapp(s, os.environ["WA_EVENTS"], os.environ["WA_ALIASES"],
                                os.environ["WA_PHONE_NUMBER_ID"], now)
        status["whatsapp"] = {"state": "ok", **info}
    else:
        status["whatsapp"] = {"state": "not configured"}
    waitlist = attempt("waitlist", args.waitlist, sources.waitlist)
    prospects = attempt("discovery", args.discover, lambda: discover(client, args.discover))
    reviews = attempt("play", args.play, lambda: sources.play_reviews(client))
    videos = attempt("youtube", args.youtube, lambda: sources.youtube(client))
    if not args.youtube and not args.no_public:
        videos = attempt("youtube", True, sources.youtube_feed)
        status["youtube"]["source"] = "public feed"
    keywords = attempt("gsc", args.gsc, lambda: search_console(s, client))
    if keywords is not None:
        s.search = keywords
    elif args.gsc:
        s.search = []
    health = attempt("health", args.health, lambda: probe(client))
    if args.health:
        s.services = [x for x in s.services if x.name != "health-probe"]
        s.services.append(health or Service(name="health-probe", status=0))
    site = attempt("website", not args.no_public, website)
    if not args.no_public:
        s.services = [x for x in s.services if x.name != "bolcash-web"]
        s.services.append(Service(name="bolcash-web", status=site["status"] if site else 0))
        if site and site["status"] != 200:
            status["website"] = {"state": "unavailable", "http": site["status"]}
    errors = []
    if not args.no_public:
        rows, errors = watch.collect()
        status["competitors"] = {"state": "unavailable" if errors else "ok", "checked": len(rows)}
        s.competitors = [Competitor.model_validate(row) for row in rows]
    else:
        status["competitors"] = {"state": "tracker" if s.competitors else "skipped"}

    # Revalidate after combining sources and use collection completion for the 24-hour reply screen.
    s.as_of = datetime.now(timezone.utc)
    s = Snapshot.model_validate(s.model_dump())
    report = run(s, db, save=False)
    bots = report["bots"]
    fresh = {c.name for c in s.competitors}
    bots["competitors"] = [row for row in bots["competitors"] if row["name"] in fresh] + errors
    for row in bots["competitors"]:
        if row["status"] == "changed":
            old, new = set(row["previous"].split(", ")), set(row["observation"].split(", "))
            row.update(new_mentions=sorted(new - old), missing_mentions=sorted(old - new))
    ops = bots["operations"]
    ops["sources"] = status
    ops["tracker_connected"] = tracker
    if not tracker:
        ops["counts"] = {"crm": "not connected"}
        ops["priorities"].insert(0, "Connect a tracker. Empty CRM, pilot and campaign totals are unknown.")
        bots["pilots"]["coverage"] = "No tracker connected"
        bots["learning"]["coverage"] = "No campaign outcomes connected"
    if status["whatsapp"].get("unmapped"):
        ops["priorities"].insert(0, "Reconcile unmapped WhatsApp senders. Hold sales until consent is verified.")
        bots["sales"] = []
        ops["counts"]["sales"] = 0
    if waitlist is not None:
        demos = [r for r in waitlist["rows"] if r["demo_request"]]
        ops["counts"].update(website_signups=len(waitlist["rows"]), website_demo_requests=len(demos))
        ops["waitlist_limited"] = waitlist["limited"]
        if demos:
            ops["priorities"].append("Reconcile website demo requests with CRM. Check permission separately.")
        bots["leads"].extend(dict(**r, task="Website signup. Reconcile with CRM before contact.")
                             for r in waitlist["rows"] if not db.blocked(r["alias"]))
    if prospects is not None:
        for group, hits in prospects.items():
            bots[group].extend(dict(**item, task="Research only. Verify identity and permission.")
                               for item in hits)
            ops["counts"][group + "_search_hits"] = len(hits)
    if reviews is not None:
        bots["support"].append({"recent_play_reviews": reviews, "action": "Review in Play Console"})
        low = sum(reviews["ratings"].get(str(n), 0) for n in (1, 2))
        if low:
            ops["priorities"].append(f"Review {low} low-rated Play comments in Play Console")
    if site:
        bots["seo"]["homepage"] = site
        missing = [k for k, ok in site.get("elements", {}).items() if not ok]
        if missing:
            ops["priorities"].append("Check homepage HTML for " + ", ".join(missing))
    if not s.search:
        bots["seo"]["status"] = "No search query data. Draft uses an editorial example."
    if videos is not None:
        previous = (db.previous("video") or {}).get("channel_uploads", [])
        previous_views = {v["url"]: v["views"] for v in previous}
        for video in videos:
            prior = previous_views.get(video["url"])
            if prior is not None and video["views"] is not None:
                video["view_change_since_last_run"] = video["views"] - prior
        bots["video"]["channel_uploads"] = videos
        best = next((v for v in videos if v["views"] is not None), None)
        if best:
            youtube_post = next(m for m in bots["marketing"] if m["channel"] == "youtube")
            youtube_post["most_viewed_recent_upload"] = best
            youtube_post["follow_up"] = "Review this clip for a follow-up and verify the demo before sharing."
            for channel in bots["marketing"]:
                if channel["channel"] in ("facebook", "group"):
                    channel["video_share_draft"] = (
                        f"How does your team handle this on a delivery route? {best['title']} "
                        f"{best['url']} Request a Bolcash walkthrough at {channel['link']}"
                    )
            bots["video"]["reference"] = best["url"]
            bots["video"]["brief"] = (
                f"Follow up on “{best['title']}”. Show the next day’s balance after a partial payment. "
                "Check the workflow on a test account before recording."
            )
            ops["priorities"].append("Review the strongest recent YouTube opening against the next demo")
    bots["monitoring"]["services"] = [x.model_dump() for x in s.services]
    draft = attempt("ai", args.ai, lambda: copywriter(bots["learning"]["next_draft"], client))
    if draft:
        report["ai_copy"] = draft
    failed = [name for name, state in status.items() if state["state"] == "unavailable"]
    if failed:
        ops["priorities"].insert(0, "Incomplete data from " + ", ".join(failed))
    db.remember(report)
    return report, failed


def execute(args, db):
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            report, failed = collect(args, db, client)
    except Exception as exc:
        # Complete tracker and consent data are required for safe processing.
        raise SystemExit(f"Live run stopped ({type(exc).__name__}). Check tracker dates, schema, "
                         "permissions, event files and database. See LIVE.md.") from None
    if args.only:
        return {"section": args.only, "results": report["bots"][args.only],
                "sources": report["bots"]["operations"]["sources"]}, bool(failed)
    return report, bool(failed)
