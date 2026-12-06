"""Paridade local de configuracoes, sem chamadas externas ao XUI."""
import unittest
import uuid
from . import test_http
from control import portal


class ServerSettings(unittest.TestCase):
    setUp = test_http.HTTP.setUp
    client = test_http.HTTP.client
    save = test_http.HTTP.save
    signup = test_http.HTTP.signup

    def me(self, client):
        result = client.post('/api/me', json={})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def post(self, client, action, data, rid=None):
        return client.post('/api/' + action, json=data, headers={
            'X-CSRF': self.me(client)['csrf'],
            'X-Request-ID': rid or str(uuid.uuid4()),
        })

    def add(self, client, name='Servidor'):
        r = self.post(client, 'server', dict(name=name, url='https://xui.example.test', secret='secret-test-only'))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()['id']

    def payload(self, client, ident, **changes):
        settings = dict(self.me(client)['server_settings'][ident])
        rev = settings.pop('revision')
        return dict(id=ident, revision=rev, settings=settings | changes)

    def test_legacy_defaults_and_persistence(self):
        a = self.signup('primeira')
        i = self.add(a)
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='portal_server_settings'").fetchone())
        me = self.me(a)
        self.assertEqual(set(me['servers'][0]), {'id', 'name', 'url', 'revision'})
        self.assertEqual(me['server_settings'][i]['timezone'], 'America/Sao_Paulo')
        orig = self.db.execute('SELECT * FROM portal_servers WHERE id=?', (i,)).fetchone()
        d = self.payload(a, i, primary_dns='HTTPS://MEDIA.EXAMPLE.TEST/', alternate_dns='dns2.example.test\nhttp://dns2.example.test/\nhttps://dns3.example.test:8443', display_order=7, timezone='UTC', trial_template='Modelo privado\n{username}', template_language='pt-BR')
        rid = str(uuid.uuid4())
        first = self.post(a, 'server.settings', d, rid)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.post(a, 'server.settings', d, rid).json(), first.json())
        got = self.me(a)['server_settings'][i]
        self.assertEqual(got['primary_dns'], 'https://media.example.test')
        self.assertEqual(got['alternate_dns'], 'http://dns2.example.test\nhttps://dns3.example.test:8443')
        self.assertEqual(got['timezone'], 'UTC')
        self.assertEqual(got['display_order'], 7)
        self.assertEqual(got['trial_template'], 'Modelo privado\n{username}')
        self.assertNotEqual(got['revision'], d['revision'])
        self.assertEqual(self.post(a, 'server.settings', d).status_code, 409)
        self.assertEqual(self.db.execute('SELECT * FROM portal_servers WHERE id=?', (i,)).fetchone(), orig)
        box, revision = self.db.execute('SELECT box,revision FROM portal_server_settings WHERE server_id=?', (i,)).fetchone()
        self.assertEqual(revision, 1)
        self.assertNotIn(b'Modelo privado', box)
        self.assertNotIn('secret-test-only', str(self.me(a)))

    def test_isolation_csrf_and_license(self):
        a, b = self.signup('primeira'), self.signup('segunda')
        i, j = self.add(a), self.add(b)
        d = self.payload(a, i, primary_dns='https://media.example.test')
        self.assertEqual(self.post(b, 'server.settings', d).status_code, 404)
        self.assertNotIn(i, self.me(b)['server_settings'])
        self.assertEqual(self.me(b)['server_settings'][j]['primary_dns'], '')
        self.assertEqual(a.post('/api/server.settings', json=d, headers={'X-Request-ID': str(uuid.uuid4())}).status_code, 403)
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='portal_server_settings'").fetchone())
        company = self.db.execute('SELECT company_id FROM portal_servers WHERE id=?', (i,)).fetchone()[0]
        csrf = self.me(a)['csrf']
        self.save('license', dict(id=company, op='suspend'))
        result = a.post('/api/server.settings', json=d, headers={'X-CSRF': csrf, 'X-Request-ID': str(uuid.uuid4())})
        self.assertIn(result.status_code, (401, 403))
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='portal_server_settings'").fetchone())

    def test_reject_invalid_and_stale_base_revision(self):
        a = self.signup('primeira')
        i = self.add(a)
        for bad in (
            dict(primary_dns='https://user:pw@dns.example.test'),
            dict(primary_dns='https://dns.example.test/path'),
            dict(primary_dns='https://dns.example.test:65536'),
            dict(primary_dns='file:///etc/passwd'),
            dict(timezone='../../etc/passwd'),
            dict(timezone='Invalid/Zone'),
            dict(display_order=-1), dict(display_order=True),
            dict(template_language='bad language'),
            dict(alternate_dns='\n'.join(f'dns{x}.example.test' for x in range(31))),
            dict(default_password='unexpected'),
        ):
            with self.subTest(bad=list(bad)):
                self.assertEqual(self.post(a, 'server.settings', self.payload(a, i, **bad)).status_code, 400)
        self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='portal_server_settings'").fetchone())
        stale = self.payload(a, i, display_order=5)
        row = self.me(a)['servers'][0]
        self.assertEqual(self.post(a, 'server.edit', dict(row, name='Renomeado')).status_code, 200)
        self.assertEqual(self.post(a, 'server.settings', stale).status_code, 409)

    def test_order_and_old_edit_contract(self):
        a = self.signup('primeira')
        i, j = self.add(a, 'A'), self.add(a, 'B')
        self.assertEqual(self.post(a, 'server.settings', self.payload(a, i, display_order=10)).status_code, 200)
        self.assertEqual([r['id'] for r in self.me(a)['servers']], [j, i])
        row = self.me(a)['servers'][1]
        self.assertEqual(self.post(a, 'server.edit', dict(row, name='C')).status_code, 200)
        self.assertEqual(self.me(a)['server_settings'][i]['display_order'], 10)

    def test_requires_transaction(self):
        with self.assertRaises(RuntimeError):
            portal.save_server_settings(self.db, self.key, 'x', {})
