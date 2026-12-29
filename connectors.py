"""Explicit opt-in connectors. No send/publish credentials or tools."""
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote
from datetime import timedelta

import httpx
from models import Keyword, Service
from growth import HOOKS


def search_console(s,client):
    token=os.environ['GSC_ACCESS_TOKEN']
    site=os.environ.get('GSC_PROPERTY','sc-domain:bolcash.com')
    url='https://www.googleapis.com/webmasters/v3/sites/'+quote(site,safe='')+'/searchAnalytics/query'
    def week(delay):
        end=s.day-timedelta(days=delay)
        result=client.post(url,headers={'Authorization':'Bearer '+token},
            json=dict(startDate=str(end-timedelta(days=6)),endDate=str(end),
                      dimensions=['query','page'],rowLimit=500))
        result.raise_for_status()
        return {tuple(r['keys']):r for r in result.json().get('rows',[])}
    current,old=week(3),week(10)
    return [Keyword(query=k[0],page=k[1],clicks=int(r['clicks']),impressions=int(r['impressions']),
                    previous=int(old.get(k,{}).get('clicks',0))) for k,r in current.items()]


def probe(client):
    url=os.environ['BOLCASH_HEALTH_URL']
    if not url.startswith('https://'):
        raise ValueError('Use an operator-configured HTTPS endpoint')
    try:
        r=client.get(url)
        status=r.status_code
        if status==200 and r.json().get('status')!='ok':
            status=503
    except (httpx.HTTPError,ValueError,AttributeError):
        status=0
    return Service(name='health-probe',status=status)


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


def render(job,clip,out):
    """Use trusted local video only. Silent, burned-in subtitles and portrait output."""
    import textwrap
    if not clip.is_file() or clip.suffix.lower() not in {'.mov','.mp4','.mkv'} or out.suffix.lower()!='.mp4':
        raise ValueError('Choose a local video and a new .mp4 output')
    with tempfile.TemporaryDirectory() as tmp:
        lines=[]
        for i,(start,end,text) in enumerate(job['shots'],1):
            lines.extend([str(i),f'00:00:{start:02},000 --> 00:00:{end:02},000',
                          textwrap.fill(text,32),''])
        Path(tmp,'titles.srt').write_text('\n'.join(lines),encoding='utf-8')
        vf=("scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,subtitles=titles.srt:force_style='FontSize=10,MarginV=35,Outline=1,Alignment=2'")
        subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-n','-stream_loop','-1',
                        '-protocol_whitelist','file','-i',str(clip.resolve()),'-t','20','-an','-vf',vf,
                        '-r','24','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',
                        str(out.resolve())],cwd=tmp,check=True,timeout=300)
