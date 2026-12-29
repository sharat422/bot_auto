"""Read-only adapters. Never put raw provider responses or credentials into a report."""
import json
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .shared.consent import is_stop
from .shared.models import Snapshot, Business, Question, Service

WAITLIST_SQL = """SELECT id, business_type, source, created_at
                  FROM waitlist_signup WHERE consent = true ORDER BY id DESC LIMIT 501"""


def waitlist():
    """Use the website's four non-contact columns, never a production application login."""
    file = os.getenv("BOLCASH_WAITLIST_SQLITE")
    dsn = os.getenv("BOLCASH_WAITLIST_DSN")
    if bool(file) == bool(dsn):
        raise ValueError("Choose exactly one waitlist database")
    if file:
        uri = Path(file).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = conn.execute(WAITLIST_SQL).fetchall()
    else:
        import psycopg
        with psycopg.connect(dsn, connect_timeout=10, sslmode="verify-full",
                             options="-c default_transaction_read_only=on -c statement_timeout=10000") as conn:
            rows = conn.execute(WAITLIST_SQL).fetchall()
    items = []
    for key, kind, origin, created in rows[:500]:
        items.append(dict(alias=f"WEB-{int(key)}", kind=str(kind)[:60],
                          demo_request=origin == "home-demo", created_at=str(created)))
    return dict(rows=items, limited=len(rows) > 500)


def google(client, url, token, params):
    reply = client.get(url, params=params, headers={"Authorization": "Bearer " + os.environ[token]})
    reply.raise_for_status()
    return reply.json()


def table(values, model):
    if not values:
        raise ValueError("Missing sheet header")
    names = [str(x).strip() for x in values[0]]
    if not {k for k, field in model.model_fields.items() if field.is_required()} <= set(names):
        raise ValueError("Required column missing")
    if not set(names) <= set(model.model_fields) or len(set(names)) != len(names):
        raise ValueError("Unexpected or duplicate column")
    result = []
    for row in values[1:]:
        if len(row) > len(names):
            raise ValueError("Missing column name")
        fields = {key: val for key, val in zip(names, row) if val != ""}
        if fields:
            result.append(model.model_validate(fields))
    return result


def sheets(client):
    book = os.environ["BOLCASH_SHEET_ID"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", book):
        raise ValueError("Invalid spreadsheet ID")
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{book}/values:batchGet"
    data = google(client, url, "SHEETS_ACCESS_TOKEN", {
        "ranges": ["Control!A1:B4", "Businesses!A:AZ", "Questions!A:F", "Services!A:F"],
        "valueRenderOption": "UNFORMATTED_VALUE",
    })
    meta, businesses, questions, services = [v.get("values", []) for v in data["valueRanges"]]
    controls = dict(meta)
    if set(controls) != {"as_of", "campaign", "slot", "mode"} or controls.pop("mode") != "live":
        raise ValueError("Expected live Control settings")
    return Snapshot(sample=False, businesses=table(businesses, Business),
                    questions=table(questions, Question), services=table(services, Service), **controls)


def whatsapp(snapshot, events_path, aliases_path, phone_id, now):
    """Process previously authenticated, local Cloud API deliveries. Never grant consent here."""
    aliases = json.loads(Path(aliases_path).read_text(encoding="utf-8-sig"))
    records = {b.id: b for b in snapshot.businesses}
    if not phone_id or not isinstance(aliases, dict) or not aliases or len(set(aliases.values())) != len(aliases):
        raise ValueError("Expected one WhatsApp ID per alias")
    if not set(aliases.values()) <= records.keys():
        raise ValueError("Unknown business alias")
    latest, seen, stopped = {}, set(), set()
    unmapped = 0
    with Path(events_path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            if event["object"] != "whatsapp_business_account":
                raise ValueError("Wrong event source")
            for entry in event["entry"]:
                for change in entry["changes"]:
                    if change["field"] != "messages":
                        continue
                    value = change["value"]
                    if value["metadata"]["phone_number_id"] != phone_id:
                        raise ValueError("Wrong WhatsApp account")
                    for msg in value.get("messages", []):
                        if msg["id"] in seen:
                            continue
                        seen.add(msg["id"])
                        alias = aliases.get(msg["from"])
                        if not alias:
                            unmapped += 1
                            continue
                        at = datetime.fromtimestamp(int(msg["timestamp"]), timezone.utc)
                        if at > now:
                            raise ValueError("Future message")
                        body = msg["text"]["body"] if msg["type"] == "text" else "human review"
                        if is_stop(body):
                            stopped.add(alias)
                        if alias not in latest or at >= latest[alias][0]:
                            latest[alias] = at, body
    # Preserve withdrawals even if a subsequent message is not an opt-out.
    for alias, (at, body) in latest.items():
        b = records[alias]
        if alias in stopped or is_stop(b.message):
            b.permission = "withdrawn"
        if b.inbound is None or at >= b.inbound:
            b.inbound = at
            b.message = body if 0 < len(body.strip()) <= 2000 else "human review"
    return dict(mapped=len(latest), unmapped=unmapped, withdrawals=len(stopped))


def play_reviews(client):
    url = ("https://androidpublisher.googleapis.com/androidpublisher/v3/applications/"
           "com.syntaro.aismartcashbook/reviews")
    data = google(client, url, "PLAY_ACCESS_TOKEN", {"maxResults": 100})
    issues, ratings = Counter(), Counter()
    for review in data.get("reviews", []):
        users = [c["userComment"] for c in review.get("comments", []) if "userComment" in c]
        if not users:
            continue
        comment = users[-1]
        ratings[str(int(comment["starRating"]))] += 1
        text = comment.get("text", "").casefold()
        for category, pattern in {"sign-in": "otp|login|sign in", "stability": "crash|freeze|hang",
                                  "sync": "sync|offline", "billing": "invoice|bill|gst",
                                  "payments": "payment|upi|balance"}.items():
            if re.search(pattern, text):
                issues[category] += 1
    return dict(ratings=dict(ratings), mentions=dict(issues), count=sum(ratings.values()),
                limited=bool(data.get("tokenPagination", {}).get("nextPageToken")))


def youtube(client):
    """Use the public uploads playlist, then request metrics for those video IDs only."""
    def get(resource, **params):
        reply = client.get("https://youtube.googleapis.com/youtube/v3/" + resource,
                           params=params, headers={"X-Goog-Api-Key": os.environ["YOUTUBE_API_KEY"]})
        reply.raise_for_status()
        return reply.json()["items"]

    channel = os.environ.get("BOLCASH_CHANNEL_ID", "UCHlqv5hF83dJJhh_Xdcqv3Q")
    info = get("channels", part="contentDetails", id=channel)
    playlist = info[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    uploads = get("playlistItems", part="contentDetails", playlistId=playlist, maxResults=20)
    ids = [x["contentDetails"]["videoId"] for x in uploads]
    if not ids:
        return []
    videos = get("videos", part="snippet,statistics", id=",".join(ids))
    results = []
    for video in videos:
        snippet = video["snippet"]
        if snippet["channelId"] != channel:
            raise ValueError("Channel mismatch")
        stats = video["statistics"]
        results.append(dict(title=snippet["title"][:160], published=snippet["publishedAt"],
                            url="https://www.youtube.com/watch?v=" + video["id"],
                            views=int(stats["viewCount"]) if "viewCount" in stats else None,
                            likes=int(stats["likeCount"]) if "likeCount" in stats else None))
    return sorted(results, key=lambda v: v["views"] if v["views"] is not None else -1, reverse=True)


def youtube_feed():
    """Read only the fixed official feed. Refuse XML declarations that define entities."""
    from urllib.request import Request, build_opener
    from xml.etree import ElementTree
    from .competitor_intelligence.live_competitors import FixedURLs

    channel = "UCHlqv5hF83dJJhh_Xdcqv3Q"
    url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + channel
    request = Request(url, headers={"User-Agent": "BolcashWebsiteCheck/1.0"})
    with build_opener(FixedURLs()).open(request, timeout=15) as response:
        raw = response.read(1000001)
    if len(raw) > 1000000 or b"<!DOCTYPE" in raw.upper() or b"\x00" in raw:
        raise ValueError("Invalid feed")
    feed = ElementTree.fromstring(raw.decode("utf8"))
    if feed.findtext("{*}author/{*}uri") != "https://www.youtube.com/channel/" + channel:
        raise ValueError("Unexpected channel")
    results = []
    for entry in feed.findall("{*}entry"):
        key = entry.findtext("{*}videoId", "")
        if entry.findtext("{*}channelId") != channel or not re.fullmatch(r"[\w-]{11}", key, re.ASCII):
            raise ValueError("Unexpected video")
        stats = entry.find(".//{*}statistics")
        views = int(stats.attrib["views"]) if stats is not None and "views" in stats.attrib else None
        results.append(dict(title=entry.findtext("{*}title", "")[:160],
                            published=entry.findtext("{*}published"),
                            url="https://www.youtube.com/watch?v=" + key, views=views, likes=None))
    return sorted(results, key=lambda v: v["views"] if v["views"] is not None else -1, reverse=True)
