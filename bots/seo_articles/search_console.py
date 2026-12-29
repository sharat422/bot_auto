import os
from datetime import timedelta
from urllib.parse import quote
from ..shared.models import Keyword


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
