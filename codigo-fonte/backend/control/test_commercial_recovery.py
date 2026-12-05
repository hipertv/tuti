"""Regression against actual local SQLite records and authorization boundaries."""
import json, time, unittest
from . import clients, business, test_business, test_clients

class PriceAndClientReport(unittest.TestCase):
    setUp=test_clients.Clientes.setUp
    admin=test_clients.Clientes.admin
    company=test_clients.Clientes.company
    op=test_clients.Clientes.op
    business=test_clients.Clientes.business

    def test_price_only_and_scope(self):
        self.op('plan',self.plan_data|dict(name='Teste',trial=True))
        old=clients.get(self.db,'panel_plans',self.a,self.plan)
        i=self.op('save',self.base)['id']; before=clients.get(self.db,'panel_clients',self.a,i)
        data=dict(id=self.plan,revision=1,price_cents=2590)
        request=test_clients.uid()
        r=self.op('price',data,rid=request)
        self.assertEqual(self.op('price',data,rid=request),r)
        self.assertEqual(clients.get(self.db,'panel_plans',self.a,self.plan),old|dict(price_cents=2590,revision=2))
        self.assertEqual(clients.get(self.db,'panel_clients',self.a,i),before)
        self.assertEqual(self.op('prices',{'q':'ALPHA'})['total'],1)
        self.assertEqual(self.op('prices',company=self.b)['total'],0)
        for bad in [dict(data,revision=1),dict(data,revision=2,price_cents=True),dict(data,revision=2,amount=5)]:
            with self.assertRaises(ValueError):self.op('price',bad)
        with self.assertRaises(ValueError):self.op('price',dict(data,revision=2),company=self.b)
        self.assertEqual(self.db.execute("SELECT count(*) FROM panel_journal WHERE operation='clients.price'").fetchone()[0],1)

    def test_client_history_and_legacy(self):
        i=self.op('save',self.base)['id']
        self.db.execute("INSERT INTO panel_journal(company_id,object_id,operation,at,old_expiry,new_expiry,price_cents) VALUES(?,?,?,?,?,?,?)",(self.a,i,'clients.renew',int(time.time()),1,2,50))
        self.assertEqual(self.op('renewals')['legacy_count'],1)
        self.op('renew',dict(id=i,revision=1,plan_id=self.plan,plan_revision=1,confirm=True))
        self.op('save',dict(id=i,revision=2,plan_id=self.plan,plan_revision=1,username='renomeado'))
        result=self.op('renewals',{'q':'LOCAL01','export':True});self.assertEqual((result['total'],result['amount_cents'],result['legacy_count']),(1,1234,0))
        self.assertEqual(result['items'][0]['username'],'local01');self.assertNotIn(self.password,json.dumps(result))
        self.assertEqual(self.op('renewals',company=self.b)['total'],0)
        for bad in [{'company_id':self.b},{'export':'true'},{'date_from':'2030-02-30'},{'period':'bad'}]:
            with self.assertRaises(ValueError):self.op('renewals',bad)
        self.db.execute('UPDATE saas_companies SET suspended=1 WHERE id=?',(self.a,))
        with self.assertRaises(ValueError):self.op('renewals')

    def test_history_anchor_and_readonly(self):
        i=self.op('save',self.base)['id'];now=int(time.time())
        self.db.executemany("INSERT INTO panel_journal(company_id,object_id,operation,at,old_expiry,new_expiry,price_cents) VALUES(?,?,?,?,?,?,?)",[(self.a,i,'clients.renew',now,1,2,100)]*27)
        before=list(self.db.iterdump());a=self.op('renewals');self.assertEqual(list(self.db.iterdump()),before)
        self.db.execute("INSERT INTO panel_journal(company_id,object_id,operation,at,price_cents) VALUES(?,?,?,?,?)",(self.a,i,'clients.renew',now,100))
        b=self.op('renewals',{'page':2,'until_seq':a['until_seq']});self.assertEqual((a['total'],len(a['items']),b['total'],len(b['items'])),(27,25,27,2));self.assertFalse({x['seq'] for x in a['items']}&{x['seq'] for x in b['items']})

class Monthly(unittest.TestCase):
    setUp=test_business.BusinessTest.setUp
    admin=test_business.BusinessTest.admin
    company=test_business.BusinessTest.company
    run_op=test_business.BusinessTest.run_op
    add=test_business.BusinessTest.add
    row=test_business.BusinessTest.row
    def create(self,name,**d):return self.add(name,**(dict(monthly=True,mode='fixed',value_cents=1980,due_date='2037-02-01',reload_mode='add',reload_credits=12)|d))
    def renew(self,i,company=None):
        data=dict(id=i,connections=5);preview=self.run_op('preview',data,company=company);self.run_op('renew',data|dict(lab=True,proof=preview['proof']),company=company)
    def test_monthly_filters_and_ownership(self):
        i=self.create('mensalista01',minimum=3,max_clients=100);j=self.create('mensalista02',value_cents=2500);self.add('normal01');self.create('exterior',company=self.b)
        before=list(self.db.iterdump());r=self.run_op('monthly_updates',dict(base_min=1980,base_max=1980,conn_min=3,clients_max=100));self.assertEqual([x['id'] for x in r['items']],[i]);self.assertEqual(list(self.db.iterdump()),before)
        self.assertEqual(self.run_op('monthly_updates',{'monthly':'no'})['total'],1)
        self.assertEqual(self.run_op('monthly_updates',{'q':'exterior'})['total'],0)
        with self.assertRaises(ValueError):self.run_op('monthly_updates',{'base_min':2,'base_max':1})
        with self.assertRaises(ValueError):self.run_op('monthly_updates',actor=self.b)
    def test_monthly_report_and_snapshot(self):
        i=self.create('mensalista01');self.renew(i);j=self.create('exterior',company=self.b);self.renew(j,self.b)
        self.run_op('reseller',dict(id=i,username='renomeada01'))
        before=list(self.db.iterdump());r=self.run_op('monthly_renewals',{'q':'MENSALISTA01','export':True});self.assertEqual((r['total'],r['amount_cents'],r['legacy_count']),(1,1980,0));self.assertEqual(r['items'][0]['new_balance_hundredths'],2200);self.assertEqual(list(self.db.iterdump()),before)
        self.assertEqual(self.run_op('monthly_renewals',{'q':'renomeada01'})['total'],0)
        self.assertEqual(self.run_op('monthly_renewals',{'reseller_id':j})['total'],0)
        self.assertEqual(self.run_op('monthly_renewals',company=self.b)['items'][0]['username'],'exterior')
        with self.assertRaises(ValueError):self.run_op('monthly_renewals',{'company_id':self.b})
        self.admin('license',id=self.a,op='suspend')
        with self.assertRaises(ValueError):self.run_op('monthly_renewals')
