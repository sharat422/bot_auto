"""Creates four draft placements including an admin-only group suggestion and tagged links."""
from urllib.parse import urlencode
from ..shared.content import HOOKS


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
