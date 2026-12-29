import unittest
from pathlib import Path
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
import httpx
from pydantic import ValidationError
from fastapi.testclient import TestClient
from bots.shared.models import Snapshot
from bots.shared.store import Store
from bots.engine import run
from bots.learning_manager.bot import learn
from bots.dashboard.web import make_app

SAMPLE=Path('examples/sample.json').read_text(encoding='utf8')


class Suite(unittest.TestCase):
    def setUp(self):
        self.s=Snapshot.model_validate_json(SAMPLE)
        self.db=Store(':memory:')
        self.addCleanup(self.db.db.close)
        self.lead=self.s.businesses[2]

    def go(self):
        return run(self.s,self.db)['bots']

    def test_suite(self):
        a=self.go()
        self.assertEqual(len(a),12)
        self.assertEqual(a['sales'][0]['language'],'te')
        self.assertEqual(a['partners'][0]['alias'],'SEC-02')
        self.assertEqual(a['leads'][0]['alias'],'HYD-01')
        self.assertEqual(a['pilots']['rate'],.5)
        self.assertTrue(a['pilots']['tasks'][0]['urgent'])
        self.assertIn('403',a['operations']['priorities'][0])
        self.assertEqual(a['seo']['opportunities'][0]['click_change'],-4)
        self.assertEqual(a['video']['shots'][-1][1],20)
        self.assertEqual(len(a['marketing']),4)

    def test_stops_persist(self):
        self.lead.message='Please stop'
        self.assertFalse(self.go()['sales'])
        self.lead.message='hi'
        self.assertFalse(self.go()['sales'])

    def test_hold(self):
        self.lead.permission='none'
        self.assertNotIn('draft',self.go()['sales'][0])
        self.lead.permission='demo'
        self.lead.inbound=self.s.as_of-timedelta(hours=24)
        self.assertNotIn('draft',self.go()['sales'][0])

    def test_duplicate(self):
        self.s.businesses.append(self.lead)
        with self.assertRaises(ValidationError):
            Snapshot.model_validate(self.s.model_dump())

    def test_roll_back(self):
        topic=self.go()['support'][0]['topic']
        a=self.db.propose('support',topic,'verified steps','qa')
        self.assertNotIn('lesson',self.go()['support'][0])
        self.db.decide(a,'approved')
        b=self.db.propose('support',topic,'v2 steps','qa')
        self.db.decide(b,'approved')
        self.assertEqual(self.go()['support'][0]['lesson']['id'],b)
        self.db.decide(b,'revoked')
        self.assertEqual(self.go()['support'][0]['lesson']['id'],a)
        self.s.questions[0].role='driver'
        self.assertNotIn('lesson',self.go()['support'][0])

    def test_campaign(self):
        good,bad=self.s.businesses[4:6]
        self.s.businesses=[b.model_copy(update={'id':b.id+str(i)}) for b in (good,bad) for i in range(20)]
        self.assertEqual(learn(self.s,self.db)['preferred'],'A')
        self.s.slot=5
        self.assertEqual(learn(self.s,self.db)['next_draft'],'B')
        self.s.businesses[0].complete=False
        self.assertIsNone(learn(self.s,self.db)['preferred'])

    def test_campaign_small(self):
        self.assertIsNone(self.go()['learning']['preferred'])

    def test_snapshot_privacy(self):
        self.lead.message='private text'
        self.go()
        self.assertNotIn('private text',str(self.db.latest()))

    def test_change(self):
        self.go()
        self.s.competitors[0].observation='new'
        self.assertEqual(self.go()['competitors'][0]['status'],'changed')

    def test_services(self):
        def response(r):
            if r.url.host=='api.openai.com':
                self.assertNotIn('HYD-01',r.content.decode())
                return httpx.Response(200,json={'status':'completed','output':[{'content':[{'type':'output_text','text':'draft'}]}]})
            if r.url.host=='www.googleapis.com':
                return httpx.Response(200,json={'rows':[{'keys':['dues','https://example.org/'],'clicks':2,'impressions':5}]})
            if r.url.host=='api.search.brave.com':
                return httpx.Response(200,json={'web':{'results':[{'url':'https://example.org/','title':'fictional'}]}})
            return httpx.Response(200,json={'status':'ok'})
        with patch.dict('os.environ',OPENAI_API_KEY='fake',BOLCASH_MODEL='fake',BRAVE_API_KEY='fake',
                        GSC_ACCESS_TOKEN='fake',BOLCASH_HEALTH_URL='https://example.org/health'):
            with httpx.Client(transport=httpx.MockTransport(response)) as client:
                x=run(self.s,self.db,client,True,'Hyderabad',True,True)
                self.assertEqual(x['ai_copy'],'draft')
                self.assertEqual(x['bots']['monitoring']['checked'],2)
                self.assertEqual(x['bots']['seo']['opportunities'][0]['query'],'dues')
                self.assertEqual(len(x['research_candidates']['partners']),1)

    def test_console(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp,'example.db')
            with TestClient(make_app(path),base_url='http://localhost') as c:
                self.assertEqual(c.post('/review/1/approved').status_code,403)
                self.assertEqual(c.get('/state').json()['lessons'],[])
                self.assertIn('Daily review',c.get('/').text)

    def test_empty(self):
        self.s.businesses=[]
        self.assertIsNone(self.go()['pilots']['rate'])
