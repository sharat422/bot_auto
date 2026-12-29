import os
from .content import HOOKS


def copywriter(pick,client):
    # Only static marketing prompts leave the machine.
    prompt=('Draft one 20-second Telugu video script, one English caption and a short blog article '
            'for Bolcash inviting an FMCG distributor to a ten-minute walkthrough. '
            'Use only this fictional example. No claims about functionality or pricing. '
            +HOOKS[pick][0]+' '+HOOKS[pick][2])
    r=client.post('https://api.openai.com/v1/responses',
                  headers={'Authorization':'Bearer '+os.environ['OPENAI_API_KEY']},
                  json={'model':os.environ['BOLCASH_MODEL'],'store':False,'input':prompt,'max_output_tokens':1800})
    r.raise_for_status()
    obj=r.json()
    text='\n'.join(x['text'] for item in obj.get('output',[]) for x in item.get('content',[])
                   if x['type']=='output_text')
    if not text or obj.get('status')!='completed':
        raise ValueError('Incomplete draft')
    return text


def discover(client,city):
    """A query against a configured Brave Search subscription. Results require review."""
    if city not in ('Hyderabad','Secunderabad','Vijayawada','Visakhapatnam','Guntur','Warangal','Tirupati'):
        raise ValueError('Unsupported discovery market')
    results={}
    for group,terms in [('leads','FMCG distributors grocery wholesale'),
                        ('partners','billing software dealer Tally consultant')]:
        r=client.get('https://api.search.brave.com/res/v1/web/search',
                     headers={'X-Subscription-Token':os.environ['BRAVE_API_KEY']},
                     params={'q':terms+' '+city+' India','count':10,'country':'IN'})
        r.raise_for_status()
        hits={}
        for hit in r.json().get('web',{}).get('results',[]):
            if hit['url'].startswith('https://'):
                hits[hit['url']]=hit['title']
        results[group]=[{'url':url,'title':title} for url,title in hits.items()]
    return results
