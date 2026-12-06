"""Ensaios do contrato v2 com duas empresas fictícias; sem rede externa."""
import json
import secrets
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from control import auth, mount, pb_sync, portal
from .test_identity_031 import state, ORIGIN


class MultiLicense(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = ORIGIN.split('//')[1]
        self.path, key = state(self.root, self.base, secrets.token_urlsafe(24))
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        self.secret = portal.identity_key(self.db)
        self.app = portal.app_for(self.path, key, ORIGIN, self.root)
        self.ids = {}
        for slug in ('primeira', 'segunda'):
            cid = self.db.execute('SELECT id FROM saas_companies WHERE slug=?', (slug,)).fetchone()[0]
            principal = auth.digest('users01\n' + slug)
            _, _, binding = portal.identity_owner(self.db, cid, self.secret)
            self.db.execute('INSERT INTO portal_pb_links VALUES(?,?,?,?,NULL)',
                            (cid, principal, binding, auth.now()))
            self.db.execute("UPDATE pb_outbox SET state='synced' WHERE company_id=?", (cid,))
            self.ids[slug] = cid

    def fields(self, slug):
        cid = self.ids[slug]
        row = self.db.execute('''SELECT c.id,q.revision,q.attempts,c.slug,c.data,c.plan_id,c.generation,
                       c.expires_at,c.trial,c.suspended,u.username
                FROM saas_companies c JOIN portal_users u ON u.company_id=c.id
                JOIN pb_outbox q ON q.company_id=c.id WHERE c.id=?''', (cid,)).fetchone()
        current = pb_sync._payload(row)
        v = json.loads(current)
        _, contact, _ = portal.identity_owner(self.db, cid, self.secret)
        return [auth.now(), secrets.token_hex(32), cid, auth.digest('users01\n'+slug), contact,
                v['revision'], auth.digest(current), v['generation'], v['expires'],
                v['plan'], v['trial'], v['subject']]

    def packet(self, fields, prefix='gx036.check\n'):
        payload = json.dumps(fields, separators=(',', ':'))
        return {'payload': payload, 'mac': portal.mac(self.secret, prefix+payload)}

    def decision(self, fields):
        return portal._pb_license_decision_v2(self.path, self.base, self.packet(fields))

    def deny(self, fields):
        with self.assertRaises(auth.Denied):
            self.decision(fields)

    def test_two_companies_without_pin(self):
        self.assertFalse(self.path.with_name('gx-license-company').exists())
        for slug in self.ids:
            p = self.packet(self.fields(slug))
            self.assertEqual(portal._pb_license_decision_v2(self.path, self.base, p),
                             {'receipt': portal.mac(self.secret, 'gx036.allow\n'+p['mac'])})

    def test_cross_company_and_modified_contact(self):
        a, b = self.fields('primeira'), self.fields('segunda')
        for index in (2, 3, 4, 11):
            v = a.copy(); v[index] = b[index]; self.deny(v)

    def test_stale_replica_and_revocation(self):
        a = self.fields('primeira')
        v = a.copy(); v[5] += 1; self.deny(v)
        v = a.copy(); v[0] -= 60; self.deny(v)
        self.db.execute("UPDATE pb_outbox SET state='pending' WHERE company_id=?", (a[2],))
        self.deny(a)
        self.db.execute("UPDATE pb_outbox SET state='synced' WHERE company_id=?", (a[2],))
        self.db.execute('DELETE FROM portal_pb_links WHERE company_id=?', (a[2],))
        self.deny(a)
        self.assertIn('receipt', self.decision(self.fields('segunda')))

    def test_suspension_and_password_rotation(self):
        a = self.fields('primeira')
        self.db.execute('UPDATE saas_companies SET suspended=1 WHERE id=?', (a[2],))
        self.db.execute("UPDATE pb_outbox SET state='synced' WHERE company_id=?", (a[2],))
        self.deny(self.fields('primeira'))
        b = self.fields('segunda')
        self.db.execute('UPDATE portal_users SET pw=? WHERE company_id=?', ('rotated', b[2]))
        self.deny(b)

    def test_expiry_and_bad_signature(self):
        a = self.fields('primeira')
        self.db.execute('UPDATE saas_companies SET expires_at=? WHERE id=?', (auth.now()-1, a[2]))
        self.db.execute("UPDATE pb_outbox SET state='synced' WHERE company_id=?", (a[2],))
        self.deny(self.fields('primeira'))
        b = self.packet(self.fields('segunda'))
        b['mac'] = '0'*64
        with self.assertRaises(auth.Denied):
            portal._pb_license_decision_v2(self.path, self.base, b)
        malformed = self.packet([1, 2, 3])
        with self.assertRaises(auth.Denied):
            portal._pb_license_decision_v2(self.path, self.base, malformed)

    def test_legacy_contract_remains_independent(self):
        a = self.fields('primeira')
        pin = self.path.with_name('gx-license-company')
        pin.write_text(a[2]+'\n')
        pin.chmod(0o600)
        old = self.packet(a, 'gx032.check\n')
        self.assertEqual(portal._pb_license_decision(self.path, self.base, old),
                         {'receipt': portal.mac(self.secret, 'gx032.allow\n'+old['mac'])})
        with self.assertRaises(auth.Denied):
            portal._pb_license_decision(self.path, self.base, self.packet(a))
        with self.assertRaises(auth.Denied):
            portal._pb_license_decision(self.path, self.base, self.packet(self.fields('segunda'), 'gx032.check\n'))
        self.assertIn('receipt', self.decision(self.fields('segunda')))

    def test_protocol_and_private_route(self):
        fields = self.fields('primeira')
        packet = self.packet(fields)
        with self.assertRaises(auth.Denied):
            portal._pb_license_decision_v2(self.path, self.base, self.packet(fields, 'gx032.check\n'))
        with TestClient(self.app, base_url='http://127.0.0.1:19372', client=('127.0.0.1', 10000)) as c:
            r = c.post('/internal/gx-license-v2', json=packet)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {'receipt': portal.mac(self.secret, 'gx036.allow\n'+packet['mac'])})
            for headers in ({'Origin': ORIGIN}, {'X-Forwarded-For':'127.0.0.1'}, {'Host': self.base}):
                self.assertEqual(c.post('/internal/gx-license-v2', json=packet, headers=headers).status_code, 403)
            self.assertEqual(c.post('/internal/gx-license-v2?x=1', json=packet).status_code, 403)
        for prefix in (b'/gestor-saas', b'/gestor-saas/empresa/primeira', b'/gestor-admin'):
            with self.assertRaises(mount.Invalid):
                mount.route(prefix+b'/internal/gx-license-v2', 'POST')
