"""Shared ranking and deduplication inputs for the two research bots."""


def rank(s, db, *, partner, terms, invite):
    ranked = []
    for b in s.businesses:
        if b.partner != partner or b.stage != 'research' or db.blocked(b.id):
            continue
        fit = any(term in b.kind.lower() for term in terms)
        score = 4 * fit + 2 * bool(b.source) + int(b.reps > 0) + int(b.credit)
        qualified = fit and b.source
        ranked.append(dict(alias=b.id, city=b.city, kind=b.kind, score=score,
                           source=str(b.source or ''),
                           task='Check permitted introduction' if qualified else 'Verify source and business fit',
                           draft=invite if qualified else None))
    return sorted(ranked, key=lambda x: (-x['score'], x['alias']))
