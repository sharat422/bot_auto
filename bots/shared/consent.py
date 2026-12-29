import re


def is_stop(message):
    return bool(re.search(
        r'\b(stop|unsubscribe|cancel|opt[ -]?out|do not contact|do not message|no more messages)\b|ఆపండి|వద్దు|बंद|मत भेज',
        message, re.I))


def detect_stops(s, db):
    for b in s.businesses:
        if b.permission == 'withdrawn' or is_stop(b.message):
            db.suppress(b.id)
