"""Authenticated local ASGI regression, with independent tenant sessions."""
import unittest,uuid
import test_http

class HTTP(unittest.TestCase):
    setUp=test_http.HTTP.setUp
    client=test_http.HTTP.client
    save=test_http.HTTP.save
    signup=test_http.HTTP.signup
    def post(self,c,action,data=None,csrf=True):
        h={'X-Request-ID':str(uuid.uuid4())}
        if csrf:h['X-CSRF']=c.post('/api/me',json={}).json()['csrf']
        return c.post('/api/'+action,json=data or {},headers=h)
    def test_routes_and_tenant(self):
        a,b=self.signup('primeira'),self.signup('segunda')
        server=self.post(a,'server',dict(name='Local',url='https://painel.example.test',secret='fixture-only'))
        self.assertEqual(server.status_code,200,server.text)
        plan=self.post(a,'clients.plan',dict(name='Plano',server_id=server.json()['id'],price_cents=1000,connections=2,amount=1,unit='months',trial=False,adult=False,active=True));self.assertEqual(plan.status_code,200,plan.text);pid=plan.json()['id']
        price=dict(id=pid,revision=1,price_cents=2000)
        self.assertEqual(self.post(a,'clients.price',price,csrf=False).status_code,403)
        self.assertEqual(self.post(b,'clients.price',price).status_code,400)
        self.assertEqual(self.post(a,'clients.price',price).json()['revision'],2)
        self.assertEqual(self.post(a,'clients.prices').json()['items'][0]['price_cents'],2000)
        for action in ['clients.prices','clients.renewals','business.monthly_renewals','business.monthly_updates']:
            self.assertEqual(self.post(a,action,csrf=False).status_code,403)
            self.assertEqual(self.post(b,action).json()['total'],0)
            self.assertEqual(self.post(a,action,{'company_id':'other'}).status_code,400)
        self.db.execute("UPDATE saas_companies SET suspended=1 WHERE slug='primeira'")
        for action in ['clients.prices','clients.renewals','business.monthly_renewals','business.monthly_updates']:
            self.assertEqual(self.post(a,action).status_code,403)
