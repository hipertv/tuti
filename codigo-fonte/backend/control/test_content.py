"""Casos sintéticos de contrato. Nenhum provedor é consultado."""
import base64
import io
import json
import secrets
import sqlite3
import unittest
import uuid
from unittest.mock import patch, Mock

from PIL import Image
from . import content as c, saas


def match(status='FT', home=1, away=2):
    return dict(league=dict(id=7,season=2026),
                fixture=dict(status=dict(short=status),date='2026-08-03T01:00:00+00:00'),
                teams=dict(home=dict(name='Teste A'),away=dict(name='Teste B')),
                goals=dict(home=home,away=away))


def logo():
    buf=io.BytesIO()
    Image.new('RGB',(140,70),'#FF00FF').save(buf,format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


class Conteudo(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(self.db.close)
        saas.init(self.db)
        self.key=secrets.token_bytes(32)
        self.secret=secrets.token_hex(24)
        p=self.write('plan',name='Plano de teste',amount_cents=101,duration_days=30)
        self.a,self.b=[self.write('company',name=s,email=s+'@example.org',slug=s,plan_id=p)
                       for s in ('aaa','bbb')]
        self.config=dict(leagues='7, 9',season='2026',timezone='America/Sao_Paulo',limit='40')
        self.configure(self.a)
        self.query=dict(company_id=self.a,generation=1,kind='jogos',league=7,day='2026-08-02')
        self.art=dict(company_id=self.a,generation=1,kind='ufc',authorized=True,title='Teste de composição',
                      subtitle='Validação local',lines='Texto autorizado | Somente teste',palette='verde')
        blocked=patch.object(c.http.client,'HTTPSConnection',side_effect=AssertionError('Rede proibida'))
        blocked.start()
        self.addCleanup(blocked.stop)

    def write(self,action,**data):
        return saas.dispatch(self.db,self.key,'admin','saas.'+action,data,str(uuid.uuid4()))['id']

    def configure(self,company,**kw):
        self.write('integration',company_id=company,provider='api_football',enabled=True,
                   config=self.config|kw,secret=self.secret)

    def run_action(self,action,d):
        return c.dispatch(self.db,self.key,'admin','content.'+action,d,str(uuid.uuid4()))

    def test_query_cache_and_timezone(self):
        with patch.object(c,'transport',return_value={'response':[match()]}) as call:
            r=self.run_action('fetch',self.query)
            self.assertFalse(r['cached'])
            self.assertEqual(r['items'][0]['detail'],'22h00   ·   FT')
            self.assertTrue(self.run_action('fetch',self.query)['cached'])
            call.assert_called_once_with('fixtures',dict(league=7,season=2026,date='2026-08-02',
                                                        timezone='America/Sao_Paulo'),self.secret)
            self.assertNotIn(self.secret,json.dumps(r))
            self.configure(self.b)
            self.assertFalse(self.run_action('fetch',self.query|dict(company_id=self.b))['cached'])
            self.assertEqual(call.call_count,2)
            self.secret=secrets.token_hex(24)
            self.configure(self.a)
            self.assertFalse(self.run_action('fetch',self.query)['cached'])
            self.assertEqual(call.call_count,3)

    def test_no_global_fallback_and_license(self):
        self.configure('')
        for override in [dict(company_id=self.b),dict(company_id=''),dict(generation=2),dict(league=8),
                         dict(day='2026-02-30'),dict(kind='ufc')]:
            self.assertRaises(c.ContentError,self.run_action,'fetch',self.query|override)
        self.write('license',id=self.a,op='suspend')
        self.assertRaises(c.ContentError,self.run_action,'render',self.art|dict(generation=2))

    def test_revoked_during_fetch(self):
        def received(*args):
            self.write('license',id=self.a,op='suspend')
            return {'response':[match()]}
        with patch.object(c,'transport',side_effect=received):
            self.assertRaises(c.ContentError,self.run_action,'fetch',self.query)

    def test_scores(self):
        response=[match('NS',None,None),match('FT',0,0),match('SUSP'),match('FT',None,None)]
        with patch.object(c,'transport',return_value=dict(response=response)):
            items=self.run_action('fetch',self.query|dict(kind='placar'))['items']
            self.assertEqual(len(items),1)
            self.assertIn('0 × 0',items[0]['detail'])

    def test_standings_and_limit(self):
        self.configure(self.a,limit='1')
        row=dict(rank=1,team=dict(name='Teste'),points=3,all=dict(played=2),goalsDiff=-1,group='Grupo')
        obj=dict(league=dict(id=7,season=2026,standings=[[row,row]]))
        q={k:v for k,v in self.query.items() if k!='day'}
        with patch.object(c,'transport',return_value=dict(response=[obj])) as call:
            r=self.run_action('fetch',q|dict(kind='tabela'))
            self.assertTrue(r['truncated'])
            self.assertIn('saldo -1',r['items'][0]['detail'])
            call.assert_called_once_with('standings',dict(league=7,season=2026),self.secret)

    def test_unconfirmed(self):
        wrong=match()
        wrong['league']['season']=2025
        for payload in [dict(response=[]),dict(response=[wrong]),dict(response=[{}]),
                        dict(errors={'quota':'limite'},response=[match()])]:
            with patch.object(c,'transport',return_value=payload):
                self.assertRaises(c.ContentError,self.run_action,'fetch',self.query)

    def test_provider_failure_sanitized(self):
        connection=Mock()
        connection.getresponse.side_effect=OSError(self.secret)
        with patch.object(c.http.client,'HTTPSConnection',return_value=connection):
            with self.assertRaises(c.ContentError) as err:
                self.run_action('fetch',self.query)
            self.assertNotIn(self.secret,str(err.exception))
            connection.close.assert_called_once()

    def test_logo_pages_audit(self):
        images=self.run_action('render',self.art|dict(kind='filmes_series',logo=logo(),
                         lines='\n'.join(f'Item {i} | Edição de teste' for i in range(9))))['images']
        self.assertEqual(len(images),2)
        for png in images:
            with Image.open(io.BytesIO(base64.b64decode(png))) as im:
                self.assertEqual((im.format,im.size),('PNG',(1080,1350)))
                self.assertEqual(im.getpixel((980,72)),(255,0,255))
        row=self.db.execute("SELECT id,reason FROM saas_events WHERE action='content.render'").fetchone()
        self.assertEqual(tuple(row),(self.a,'filmes_series'))

    def test_reject_art(self):
        for bad in [dict(authorized=False),dict(lines=''),dict(lines='x\n'*41),dict(logo='invalido'),
                    dict(palette='outra'),dict(company_id=''),dict(generation=False),
                    dict(logo=base64.b64encode(b'<svg/>').decode()),dict(url='https://example.org')]:
            self.assertRaises(c.ContentError,self.run_action,'render',self.art|bad)
