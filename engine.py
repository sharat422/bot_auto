from datetime import datetime, timezone, timedelta
import customers as crm, growth, connectors
from learning import learn


def run(s,db,client=None,ai=False,discover_city=None,health=False,gsc=False):
    if not s.sample and abs(datetime.now(timezone.utc)-s.as_of)>timedelta(hours=24):
        raise ValueError('Supply a fresh operational snapshot')
    if db.latest().get('sample',s.sample)!=s.sample:
        raise ValueError('Separate demo and operational databases')
    if db.latest() and datetime.fromisoformat(db.latest()['as_of'])>s.as_of:
        raise ValueError('Out-of-order snapshot')
    crm.detect_stops(s,db)
    if health:
        s.services=[x for x in s.services if x.name!='health-probe']+[connectors.probe(client)]
    if gsc:
        s.search=connectors.search_console(s,client)
    learning=learn(s,db)
    pick=learning['next_draft']
    output=dict(learning=learning,leads=crm.prospects(s,db),partners=crm.prospects(s,db,True),
                sales=crm.sales(s,db,pick),pilots=crm.pilots(s,db),support=crm.support(s,db),
                marketing=growth.marketing(s,db,pick),video=growth.video(s,pick),
                seo=growth.seo(s,db,pick),competitors=growth.competitors(s,db),
                monitoring=growth.monitoring(s,db))
    output['operations']=growth.operations(s,output)
    report=dict(sample=s.sample,as_of=s.as_of.isoformat(),mode='review only',bots=output)
    if ai:
        report['ai_copy']=connectors.copywriter(pick,client)
    if discover_city:
        report['research_candidates']=connectors.discover(client,discover_city)
    db.remember(report)
    return report
