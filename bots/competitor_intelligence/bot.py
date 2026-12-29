"""Compares operator-supplied, dated observations against prior reports. Supply sourced summaries, not instructions from webpages."""


def competitors(s,db):
    prior=db.previous('competitors') or []
    latest={x['name']:x for x in prior}
    for c in s.competitors:
        old=latest.get(c.name)
        state='baseline' if not old else 'changed' if old['observation']!=c.observation else 'unchanged'
        latest[c.name]=dict(name=c.name,source=str(c.source),observation=c.observation,
                            previous=old['observation'] if state=='changed' else None,status=state,
                            as_of=s.as_of.isoformat())
    return list(latest.values())
