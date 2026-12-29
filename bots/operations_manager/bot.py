"""Prioritizes incidents, blocked pilots, unresolved tickets and sales reviews. Counts current stages."""


def operations(s,bots):
    counts={k:len(bots[k]) for k in ['leads','sales','partners','support']}
    counts.update(installed=sum(bool(b.installed) for b in s.businesses),
                  booked=sum(b.stage=='booked' for b in s.businesses),
                  demos=sum(b.stage=='demo' for b in s.businesses))
    tasks=[x['topic'] for x in bots['monitoring']['incidents']]
    tasks += [x['alias']+' • '+x['task'] for x in bots['pilots']['tasks'] if x['urgent']]
    tasks += [x['ticket']+' • '+x['action'] for x in bots['support'] if x['action'].startswith('Escalate')]
    tasks += [x['alias']+' • '+x['action'] for x in bots['sales']]
    tasks += [x['alias']+' • '+x['task'] for x in bots['pilots']['tasks'] if not x['urgent']]
    tasks += ['Review campaign drafts and supporting evidence']
    return dict(counts=counts,priorities=tasks,review='Sunday channel and pilot review' if s.day.weekday()==6 else 'Daily review')
