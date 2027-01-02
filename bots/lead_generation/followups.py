"""Evidence for the Zoho review. Raw messages, text and thread IDs stay in memory."""
from collections import defaultdict
from datetime import date, timedelta
from html import unescape
import re

from . import mailbox, qualified as q

# Read only the author's new text. Quoted invitations are not customer interest.
QUOTE = re.compile(r"(?im)^\s*(?:>+|on .{1,400}wrote:|-{2,}\s*(?:original|forwarded) message|from:\s|sent from my )")
DECLINE = re.compile(
    r"\b(?:no[, ]+thank(?:s| you)|no[, ]+please|no need|not (?:now|needed|required|for us|a fit|interested|looking)"
    r"|(?:will|must|have to) pass|(?:we |i )?decline|don['’]?t need|do not need|please remove"
    r"|not currently interested|no longer interested|not .{1,24} interested|leave us alone)\b"
    r"|^no[.! ]*$|ఆసక్తి లేదు|नहीं चाहिए", re.I)
NEGATIVE = re.compile(r"\b(?:no|not|never|cannot|can['’]?t|don['’]?t|unable|uninterested|wrong person)\b", re.I)
SIGNALS = (
    ("Demo requested", re.compile(r"\b(?:(?:schedule|book|arrange|request|want|need|like|see|share|send|give|show|have|available for|interested in)\b.{0,30}\b(?:demo(?:nstration)?|walk[ -]?through|call)|(?:demo|walkthrough) (?:please|tomorrow|today)|show me|show us|can we see it)\b|^demo[?!. ]*$|డెమో కావాలి", re.I)),
    ("Pricing inquiry", re.compile(r"\b(?:how much|(?:your|send|share|provide|what|the)\b.{0,30}\b(?:price|pricing|cost|quotation|rates?))\b|^(?:price|pricing|cost|quotation)\b|ధర ఎంత", re.I)),
    ("Pilot interest", re.compile(r"\b(?:interested|try it|sign up|start a trial|try a pilot|send (?:me |us )?(?:more )?(?:info|details))\b|ఆసక్తి ఉంది|इच्छुक", re.I)),
)


def classify(event, message):
    if event["kind"] not in {"reply", "hold"}:
        return
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None or body.get_content_type() not in {"text/plain","text/html"}:
        return
    text = body.get_content()
    if body.get_content_type() == "text/html":
        text = re.split(r'<blockquote\b|<(?:div|section)[^>]*(?:gmail_quote|yahoo_quoted|zmail_extra|divRplyFwdMsg)',text,flags=re.I)[0]
        text = unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(?:br|div|p)\b[^>]*>", "\n",text,flags=re.I)))
    text = " ".join(QUOTE.split(text,1)[0].split())
    if DECLINE.search(text) or DECLINE.search(event["subject"]):
        event["kind"] = "stop"
    elif event["kind"] == "reply" and text and not NEGATIVE.search(text):
        for label, pattern in SIGNALS:
            if pattern.search(text):
                event["signal"] = label
                break


def annotate(state, events, owner):
    """Authorize only an intact, single-recipient introduction and our own follow-ups."""
    sent = defaultdict(list)
    answers = defaultdict(list)
    for event in sorted(events, key=lambda e: e["stamp"]):
        if event["kind"] == "sent":
            for address in event["recipients"]:
                sent[q.fingerprint(address)].append(event)
        elif event["kind"] == "reply" and event.get("parent"):
            answers[event["parent"]].append(event)

    # Triage legitimate replies even if earlier manual emails disqualify a
    # company from automation. A suggestion never changes the CRM stage to Won.
    for messages in sent.values():
        for msg in messages:
            if msg["sender"] != {owner} or len(msg["recipients"]) != 1 or not msg["thread"]:
                continue
            recipient = next(iter(msg["recipients"]))
            for reply in answers[msg["thread"]]:
                if (reply["sender"] != msg["recipients"] or reply["stamp"] < msg["stamp"]
                        or not reply.get("signal")):
                    continue
                for host,row in state["records"].items():
                    if (row.get("reply") and (row.get("recipient")==q.fingerprint(recipient)
                            or mailbox.belongs(recipient,host)) and reply["stamp"] >= row.get("interest_at",0)):
                        row.update(interest=reply["signal"],interest_at=reply["stamp"])

    for row in state["records"].values():
        row.pop("sequence", None)
        messages = sent.get(row.get("recipient"), [])
        if not messages or not row.get("campaign"):
            continue
        original = messages[0]
        if (original["subject"] != mailbox.SUBJECT or original["day"] != row["sent"]
                or messages[-1]["day"] != row["last"] or not original["thread"]
                or len({m["thread"] for m in messages}) != len(messages)):
            continue
        sequence = []
        for index, msg in enumerate(messages[:3]):
            if (msg["sender"] != {owner} or msg["recipients"] != original["recipients"]
                    or len(msg["recipients"]) != 1 or not msg["thread"]):
                break
            step = (0,3,7)[index]
            if step:
                saved = row.get("reservations",{}).get(str(step),{})
                variant = saved.get("variant")
                if (variant not in q.SUBJECTS[step] or saved.get("to") != row["recipient"]
                        or msg["subject"] != q.SUBJECTS[step][variant]
                        or msg["day"] < saved["date"]
                        or date.fromisoformat(msg["day"]) < q.next_date(sequence)):
                    break
                # A reservation by itself is never a send. Collapse rescans by step.
                sample = row.setdefault("samples",{}).setdefault(str(step),dict(
                    variant=variant, day=msg["day"], positive=False))
                if sample["variant"] != variant or sample["day"] != msg["day"]:
                    break
            sequence.append(msg["day"])
            for reply in answers[msg["thread"]]:
                if (reply["sender"] != msg["recipients"] or reply["stamp"] < msg["stamp"]
                        or not reply.get("signal") or not row.get("reply")):
                    continue
                if step and date.fromisoformat(reply["day"]) < date.fromisoformat(msg["day"])+timedelta(days=7):
                    sample["positive"] = True
        if len(sequence) == len(messages) == row.get("count"):
            row["sequence"] = sequence
