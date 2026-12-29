import re


def detect_stops(s,db):
    for b in s.businesses:
        if b.permission=='withdrawn' or re.search(
            r'\b(stop|unsubscribe|cancel|opt out|do not contact|do not message|no more messages)\b|ఆపండి|వద్దు|बंद|मत भेज',
            b.message,re.I):
            db.suppress(b.id)
