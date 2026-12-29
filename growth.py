from urllib.parse import urlencode
from customers import DEMO

HOOKS={
 'A':('Do your route cash and UPI receipts match at closing?',
      'రోజు చివర్లో నగదు, యూపీఐ లెక్కలు సరిపోతున్నాయా?',
      'Separate cash from UPI, then check the combined total against the route sheet.'),
 'B':('₹8,500 billed. ₹6,000 paid. Where do you check the remaining ₹2,500?',
      '₹8,500 బిల్లులో ₹6,000 వచ్చాయి. మిగిలిన ₹2,500 బాకీ ఎక్కడ కనిపిస్తుంది?',
      'Use a sample retailer. Deduct the ₹6,000 UPI receipt once and compare the ₹2,500 due with your existing record.')
}


def marketing(s,db,pick):
    hook,te,example=HOOKS[pick]
    outputs=[]
    for channel in ['youtube','instagram','facebook','group']:
        link='https://www.bolcash.com/?'+urlencode(dict(utm_source=channel,
                utm_campaign=s.campaign,utm_content=pick+'-'+str(s.slot)))+'#waitlist'
        cta='Request a 10-minute Telugu demo via our profile.' if channel in ['youtube','instagram'] else 'Request a demo '+link
        lesson=db.recall('marketing',channel+'|'+pick)
        outputs.append(dict(channel=channel,link=link,placement='Admin permission and manual post' if channel=='group' else 'Review',
                     copy=lesson['body'] if lesson else f'{hook}\n{te}\nDemo example. {example}\n{cta}'))
    return outputs


def video(s,pick):
    hook,te,example=HOOKS[pick]
    return {'opening':hook,'telugu':te,'footage':'cash' if pick=='A' else 'dues',
            'shots':[[0,5,hook],[5,15,example],[15,20,'Bolcash | Request a Telugu demo via the profile link.']],
            'voiceover':te+' ఒక ఉదాహరణతో లెక్క చూద్దాం. తెలుగు డెమో కోసం ప్రొఫైల్‌లోని లింక్ తెరవండి.'}


def seo(s,db,pick):
    ranked=sorted(s.search,key=lambda x:(x.previous-x.clicks,x.impressions-x.clicks),reverse=True)
    ideas=[dict(query=k.query,page=str(k.page),click_change=k.clicks-k.previous,
                ctr=round(k.clicks/k.impressions,4) if k.impressions else None) for k in ranked[:5]]
    keyword=ranked[0].query if ranked else 'Distributor route collections'
    lesson=db.recall('seo',keyword)
    hook,_,ex=HOOKS[pick]
    article=f'# {keyword}\n\n{hook}\n\n## Try a sample route\n\n{ex}\n\n## Verify the result\n\nHave the owner repeat the check independently. Investigate any discrepancy before continuing.\n\n[Request a walkthrough]({DEMO})'
    return dict(opportunities=ideas,draft=lesson['body'] if lesson else article,
                status='Review against actual search intent and current build')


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


def monitoring(s,db):
    issues=[]
    for svc in s.services:
        flags=[]
        if not 200<=svc.status<300:
            flags.append('HTTP '+str(svc.status) if svc.status else 'unreachable')
        if svc.errors:
            flags.append(f'{svc.errors} unexpected errors')
        if svc.crashes:
            flags.append(f'{svc.crashes} crashes')
        if svc.backup_ok is False:
            flags.append('backup failure')
        for flag in flags:
            topic=svc.name+'|'+flag
            issues.append(dict(topic=topic,remedy=db.recall('monitoring',topic),
                               action='Verify impact and inspect redacted logs'))
    return dict(checked=len(s.services),incidents=issues)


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
