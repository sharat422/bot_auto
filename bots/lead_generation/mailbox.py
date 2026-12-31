"""Reduce Gmail messages to local events. Never persist message bodies or headers."""
from base64 import urlsafe_b64decode
from datetime import datetime
from email.utils import getaddresses
from html import unescape
import re

from . import qualified as q
from ..shared.consent import is_stop

SUBJECT = "Track retailer dues and collections with Bolcash"
STOP = re.compile(r"\b(?:remove me|remove (?:my|this) (?:email|address)|no thanks|not interested|"
                  r"(?:do not|don['’]?t|never) (?:e-?mail|write|call|reach out|contact|send)|"
                  r"no (?:more|further) (?:emails?|contact)|take me off)\b", re.I)
BOUNCE = re.compile(r"mailer-daemon|postmaster@|mail delivery (?:failed|subsystem)|"
                    r"undeliver(?:able|ed)|delivery status notification|delivery failure", re.I)
FAILED = re.compile(r"(?:final-recipient|original-recipient|x-failed-recipients):\s*(?:rfc822;\s*)?<?"
                    r"([\w.+-]+@[\w.-]+\.[a-z]+)", re.I)


def addresses(headers, fields):
    return {a.lower() for _, a in getaddresses([headers[k] for k in fields if headers.get(k)])
            if q.EMAIL.fullmatch(a)}


def content(part):
    """Read inline text only. Never follow links or download attachments."""
    kind = part.get("mimeType", "")
    if part.get("filename") and kind != "message/delivery-status":
        return
    if kind in {"text/plain", "text/html", "message/delivery-status"}:
        raw = part.get("body", {}).get("data", "")
        text = urlsafe_b64decode(raw+"===").decode("utf-8", "replace")
        if kind == "text/html":
            text = unescape(re.sub("<[^>]+>", " ", re.split(r"<blockquote\b", text, flags=re.I)[0]))
        yield text
    for child in part.get("parts", []):
        yield from content(child)


def parse_message(msg):
    part = msg["payload"]
    headers = {}
    for item in part.get("headers", []):
        key = item["name"].lower()
        headers[key] = (headers.get(key, "")+", "+item["value"]).strip(", ")
    sender = addresses(headers, ("from",))
    recipients = addresses(headers, ("to","cc","bcc"))
    day = datetime.fromtimestamp(int(msg["internalDate"])/1000).date().isoformat()
    labels = set(msg.get("labelIds", []))
    subject = headers.get("subject", "")
    kind = "draft" if "DRAFT" in labels else "sent" if "SENT" in labels else "inbound"
    event = dict(day=day, sender=sender, recipients=recipients, kind=kind, subject=subject,
                 thread=msg["threadId"])
    if kind != "inbound":
        return event
    text = "\n".join(content(part))
    if (BOUNCE.search(" ".join(sender)+" "+subject) or "x-failed-recipients" in headers
            or part.get("mimeType") == "multipart/report"):
        failed = set(FAILED.findall(text.lower()))
        failed.update(addresses(headers, ("x-failed-recipients",)))
        event.update(kind="bounce", failed=failed or {a+"@"+b for a,b in q.EMAIL.findall(text.lower())})
    else:
        plain = re.split(r"(?im)^On .{1,300}wrote:|^>+|^-+Original Message", text)[0]
        excerpt = " ".join((subject+" "+plain).split())
        auto = headers.get("auto-submitted", "no").lower() != "no" or re.search(
            r"auto(?:matic)?[ -]?reply|out of office|vacation reply", subject, re.I)
        event["kind"] = ("stop" if is_stop(excerpt) or STOP.search(excerpt)
                         else "hold" if auto or not plain.strip() or "SPAM" in labels else "reply")
    return event


def targets(book):
    return {q.website(p[1]) for p in q.PICKS} | set(book)


def belongs(address, host):
    local, domain = address.split("@")
    brand = host.split(".")[0]
    return q.related(domain,host) or (
        domain in {"gmail.com","outlook.com","yahoo.com"} and len(brand) >= 5 and
        re.fullmatch(re.escape(brand)+r"\d{0,4}", local.replace(".","")) is not None)


def collect(api, book):
    """Bounded, paginated scan. Use the original subject keyword to find prior leads."""
    seen = set()
    events = []
    def read(query):
        for mid in api.ids(query):
            if mid in seen:
                continue
            if len(seen) >= 1000:
                raise q.Problem("Mailbox scan exceeded 1,000 matching messages. Drafting paused.")
            seen.add(mid)
            events.append(parse_message(api.message(mid)))

    hosts = targets(book)
    known = {r["contact"].lower() for r in q.active(book).values() if q.EMAIL.fullmatch(r.get("contact",""))}
    read('in:anywhere subject:"'+SUBJECT+'"')
    # Check alternate subjects for known businesses, without a general inbox crawl.
    domains = sorted(hosts)
    for start in range(0,len(domains),10):
        read("in:anywhere {"+" ".join(f"from:@{h} to:@{h}" for h in domains[start:start+10])+"}")
    for event in events:
        if event["kind"] in {"sent","draft"}:
            if event["subject"] == SUBJECT:
                known.update(event["recipients"])
            known.update(a for a in event["recipients"] if any(belongs(a,h) for h in hosts))
    # Also catch changed subjects, existing drafts and delivery reports.
    terms = sorted(known)
    for start in range(0, len(terms), 8):
        read('in:anywhere {'+' '.join(f'from:{a} to:{a} "{a}"' for a in terms[start:start+8])+'}')
    return events


def reduce_events(book, events, previous, owner):
    """Rebuild from the mailbox, retaining earlier contact and suppression evidence."""
    hosts = targets(book)
    records = {h:dict(v) for h,v in previous.get("records",{}).items()}
    # The lock on an ambiguous create survives missing drafts and delayed indexing.
    blocked = set(previous.get("blocked",[]))
    contacts, threads, sent = {}, {}, {}

    def bind(a,h):
        contacts.setdefault(a,set()).add(h)

    def rec(h):
        return records.setdefault(h,{})

    for host,r in book.items():
        email = r.get("contact","").lower()
        if q.EMAIL.fullmatch(email):
            bind(email,host)
        if r["status"] == "Do not contact":
            rec(host)["stop"] = r["checked"]
    for entry in records.values():
        entry.pop("draft",None)
        entry.pop("confirmed",None)
    for ev in sorted(events, key=lambda e:e["day"]):
        if ev["kind"] not in {"sent","draft"}:
            continue
        for addr in ev["recipients"]-{owner}:
            domain = q.normalized_domain(addr.split("@")[1])
            if (ev["subject"] == SUBJECT and domain and
                    domain not in {"gmail.com","googlemail.com","yahoo.com","outlook.com","hotmail.com"}
                    and not any(belongs(addr,h) for h in hosts)):
                bind(addr,domain)
            for host in hosts:
                if belongs(addr,host):
                    bind(addr,host)
            for host in contacts.get(addr,()):
                r = rec(host)
                if ev["kind"]=="draft":
                    r["draft"] = ev["day"]
                    continue
                if ev["thread"]:
                    threads.setdefault(ev["thread"],set()).add(host)
                sent[host] = sent.get(host,0)+1
                r["sent"] = min(r.get("sent",ev["day"]),ev["day"])
                r["last"] = max(r.get("last",ev["day"]),ev["day"])
                r["count"] = max(r.get("count",0),sent[host])
                if r["count"]==1:
                    r["confirmed"] = True
                    r["recipient"] = q.fingerprint(addr)
                    r["campaign"] = ev["subject"] == SUBJECT and len(ev["recipients"]) == 1
    for ev in events:
        kind = ev["kind"]
        if kind in {"sent","draft"}:
            continue
        addrs = ev["failed"] if kind=="bounce" else ev["sender"]
        linked = set(threads.get(ev["thread"], ()))
        for addr in addrs-{owner}:
            linked.update(contacts.get(addr,()))
            linked.update(h for h in hosts if belongs(addr,h))
        for host in linked:
            r = rec(host)
            status = kind
            if kind=="reply" and (not r.get("sent") or ev["day"]<r["sent"]
                                  or host not in threads.get(ev["thread"],set())):
                status = "hold"
            r[status] = max(r.get(status,ev["day"]),ev["day"])
            if kind in {"stop","bounce"}:
                blocked.update(q.fingerprint(a) for a in addrs if a!=owner)
                blocked.update(q.fingerprint(a) for a,hh in contacts.items() if host in hh)
    for addr, domains in contacts.items():
        if q.fingerprint(addr) in blocked:
            for host in domains:
                rec(host).setdefault("hold",datetime.now().date().isoformat())
    records = {h:r for h,r in records.items() if r}
    return dict(account=q.fingerprint(owner), records=records, blocked=sorted(blocked),
                updated=datetime.now().astimezone().isoformat(timespec="seconds"))
