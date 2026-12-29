"""Compares mature campaign outcomes and applies versioned corrections to future runs."""
from collections import Counter


def learn(snapshot, db):
    groups={v:{'eligible':0,'success':0} for v in 'AB'}
    pending=missing=0
    for b in snapshot.businesses:
        if b.campaign!=snapshot.campaign:
            continue
        if (snapshot.day-b.assigned).days<13:
            pending+=1
            continue
        if not b.complete:
            missing+=1
            continue
        g=groups[b.variant]
        g['eligible']+=1
        if b.repeat and (b.repeat-b.start).days>=6 and (b.repeat-b.assigned).days<=13:
            g['success']+=1
    for g in groups.values():
        g['score']=(g['success']+1)/(g['eligible']+2)
    gap=groups['A']['score']-groups['B']['score']
    leader=None
    if not missing and min(g['eligible'] for g in groups.values())>=20 and abs(gap)>=0.05-1e-12:
        leader='A' if gap>0 else 'B'
    pick=('A' if snapshot.slot%2 else 'B')
    if leader:
        pick=leader if snapshot.slot%5 else ('B' if leader=='A' else 'A')
    lessons=db.lessons()
    return dict(campaign=snapshot.campaign, groups=groups, pending=pending, missing=missing,
                preferred=leader, next_draft=pick, lesson_states=dict(Counter(x['state'] for x in lessons)),
                action='Check incomplete tracking' if missing else
                       'Validate on a fresh group' if leader else 'Keep comparing both openings')
