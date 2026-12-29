"""Tracks first use, blockers, due reviews and independent repeat checks. Includes stopped pilots in mature cohorts."""
from collections import Counter


def pilots(s,db):
    starts=eligible=repeat=0
    queue=[]
    by_source=Counter()
    for b in s.businesses:
        if not b.start:
            continue
        starts+=1
        age=(s.day-b.start).days+1
        ok=bool(b.repeat and (b.repeat-b.start).days>=6)
        eligible+=age>=7
        repeat+=ok
        if ok:
            by_source[b.campaign or 'unattributed']+=1
        if b.stage=='closed' or db.blocked(b.id):
            continue
        if b.blocker:
            task='Escalate onboarding blocker. Pause sales.'
        elif b.followup and b.followup>s.day:
            continue
        elif ok:
            task='Review continuation decision'
        elif age>=7:
            task='Verify independent repeat check'
        elif not b.first:
            task='Check setup friction' if age>=2 else 'Guide one sample retailer balance'
        elif age>=4:
            task='Ask owner to locate outstanding balance independently'
        else:
            task='Review first-use feedback'
        queue.append(dict(alias=b.id,day=age,task=task,permission=b.permission=='pilot',
                          urgent=bool(b.blocker)))
    return dict(starts=starts,eligible=eligible,repeats=repeat,rate=repeat/eligible if eligible else None,
                by_campaign=dict(by_source),tasks=sorted(queue,key=lambda x:not x['urgent']))
