"""Run the twelve bots against one shared, validated snapshot."""
from datetime import datetime, timezone, timedelta
from .shared import connectors
from .shared.consent import detect_stops
from .technical_monitoring.health import probe
from .seo_articles.search_console import search_console
from .operations_manager.bot import operations
from .lead_generation.bot import leads
from .whatsapp_sales.bot import sales
from .social_media.bot import marketing
from .video_creation.bot import video
from .seo_articles.bot import seo
from .customer_support.bot import support
from .pilot_onboarding.bot import pilots
from .competitor_intelligence.bot import competitors
from .technical_monitoring.bot import monitoring
from .partner_recruitment.bot import partners
from .learning_manager.bot import learn


def run(s,db,client=None,ai=False,discover_city=None,health=False,gsc=False, *, save=True):
    if not s.sample and abs(datetime.now(timezone.utc)-s.as_of)>timedelta(hours=24):
        raise ValueError('Supply a fresh operational snapshot')
    if db.latest().get('sample',s.sample)!=s.sample:
        raise ValueError('Separate demo and operational databases')
    if db.latest() and datetime.fromisoformat(db.latest()['as_of'])>s.as_of:
        raise ValueError('Out-of-order snapshot')
    detect_stops(s,db)
    if health:
        s.services=[x for x in s.services if x.name!='health-probe']+[probe(client)]
    if gsc:
        s.search=search_console(s,client)
    learning=learn(s,db)
    pick=learning['next_draft']
    output=dict(learning=learning,leads=leads(s,db),partners=partners(s,db),
                sales=sales(s,db,pick),pilots=pilots(s,db),support=support(s,db),
                marketing=marketing(s,db,pick),video=video(s,pick),
                seo=seo(s,db,pick),competitors=competitors(s,db),
                monitoring=monitoring(s,db))
    output['operations']=operations(s,output)
    report=dict(sample=s.sample,as_of=s.as_of.isoformat(),mode='review only',bots=output)
    if ai:
        report['ai_copy']=connectors.copywriter(pick,client)
    if discover_city:
        report['research_candidates']=connectors.discover(client,discover_city)
    if save:
        db.remember(report)
    return report
