"""Ensaios locais. Cada teste usa chave efêmera, diretório temporário e bancos independentes."""
import concurrent.futures
import contextlib
import hashlib
import io
import threading
import multiprocessing
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from control import upgrade as up


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _exit_during_promotion(root,key,db,data):
    worker = up.Updater(root,key,db_path=db,health=lambda _:os._exit(73))
    worker.install(data,sha(data))


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        self.src = self.base/'src'
        self.src.mkdir()
        (self.src/'index.html').write_text('<html><head></head><body><script src="app.js"></script></body></html>')
        (self.src/'app.js').write_text('"use strict";')
        self.key = Ed25519PrivateKey.generate()
        self.pub = self.base/'public.pem'
        self.priv = self.base/'private.pem'
        self.pub.write_bytes(self.key.public_key().public_bytes(pem.Encoding.PEM,pem.PublicFormat.SubjectPublicKeyInfo))
        self.priv.write_bytes(self.key.private_bytes(pem.Encoding.PEM,pem.PrivateFormat.PKCS8,pem.NoEncryption()))
        self.db = self.base/'control.sqlite'
        self.live = sqlite3.connect(self.db,isolation_level=None)
        self.addCleanup(self.live.close)
        self.live.execute('PRAGMA journal_mode=WAL')
        self.live.execute('CREATE TABLE sequence(id INTEGER)')
        self.live.execute('INSERT INTO sequence VALUES(1)')
        self.u = up.Updater(self.base/'worker',self.pub,db_path=self.db)
        self.one = self.package('0.1.0')
        self.two = self.package('0.1.1','0.1.0',[up.INDEX])

    def package(self,v,minimum='0.0.0',migrations=()):
        return up.pack(self.src,self.priv,v,minimum,'Ensaio local',migrations)

    def install(self,data):
        return self.u.install(data,sha(data))

    def index(self):
        with contextlib.closing(sqlite3.connect(self.u.catalog)) as db:
            return db.execute("SELECT count(*) FROM sqlite_master WHERE type='index' AND name=?",(up.INDEX,)).fetchone()[0]

    def test_install_preview_and_reverse_once(self):
        self.assertEqual(self.package('0.1.0'),self.one)
        self.assertEqual(self.u.preview(self.one)['files'],['app.js','index.html'])
        self.assertFalse(self.u.current.exists())
        self.install(self.one)
        state = self.install(self.two)
        self.assertEqual((state['version'],state['previous'],self.index()),('0.1.1','0.1.0',1))
        self.assertEqual(len(state['backups']),2)
        self.assertTrue((self.u.releases/sha(self.one)/'app.js').is_file())
        self.live.execute('INSERT INTO sequence VALUES(2)')
        self.assertEqual(self.u.rollback()['version'],'0.1.0')
        self.assertEqual(self.index(),0)
        self.assertEqual(self.live.execute('SELECT sum(id) FROM sequence').fetchone()[0],3)
        with self.assertRaises(up.UpgradeError):
            self.u.rollback()

    def test_version_and_confirmation(self):
        with self.assertRaises(up.UpgradeError):
            self.install(self.two)
        with self.assertRaises(up.UpgradeError):
            self.u.install(self.one,sha(self.two))
        self.install(self.one)
        for data in [self.one,self.package('0.0.1')]:
            with self.assertRaises(up.UpgradeError):
                self.install(data)
        self.assertEqual(self.u.status()['version'],'0.1.0')

    def test_only_exact_signed_format(self):
        with zipfile.ZipFile(io.BytesIO(self.one)) as z:
            raw,sig = z.read('manifest.json'),z.read('manifest.sig')
            files = {n[7:]:z.read(n) for n in z.namelist()[2:]}
        wrong = Ed25519PrivateKey.generate().sign(raw)
        cases = [self.one+b'x',self.one[:-2],up._zip(raw,wrong,files),
                 up._zip(raw,sig,dict(files,extra=b'x')),
                 up._zip(raw,sig,{**files,'app.js':b'different'})]
        for data in cases:
            with self.assertRaises(up.UpgradeError):
                self.u.preview(data)
        self.assertFalse(self.u.current.exists())

    def test_static_scope_and_migration_allowlist(self):
        with self.assertRaises(up.UpgradeError):
            self.package('1.0.0',migrations=['unavailable'])
        for name in ['setup.py','settings.env','nested.zip']:
            p = self.src/name
            p.write_bytes(b'not part of frontend')
            with self.assertRaises(up.UpgradeError):
                self.package('1.0.0')
            p.unlink()
        (self.src/'app.js').unlink()
        with self.assertRaises(up.UpgradeError):
            self.package('1.0.0')
        (self.src/'app.js').symlink_to(self.src/'index.html')
        with self.assertRaises(up.UpgradeError):
            self.package('1.0.0')

    def test_key_cannot_be_inside_worker_storage(self):
        local = self.u.root/'key.pem'
        local.write_bytes(self.pub.read_bytes())
        with self.assertRaises(up.UpgradeError):
            up.Updater(self.u.root,local)

    def test_failed_health_reverts_code_and_schema(self):
        self.install(self.one)
        self.u.health = lambda d:d.name==sha(self.one)
        with self.assertRaises(up.UpgradeError):
            self.install(self.two)
        self.assertEqual(self.index(),0)
        self.assertEqual(self.u.current.resolve().name,sha(self.one))
        self.assertFalse(self.u.status()['pending'])

    def test_failed_recovery_blocks_until_confirmed(self):
        self.install(self.one)
        self.u.health = lambda _:False
        with self.assertRaises(up.UpgradeError):
            self.install(self.two)
        self.assertTrue(self.u.status()['pending'])
        with self.assertRaises(up.UpgradeError):
            self.u.preview(self.two)
        self.u.health = lambda _:True
        self.assertFalse(self.u.recover()['pending'])

    def test_interruption_after_switch(self):
        self.install(self.one)
        self.u.health = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.install(self.two)
        self.assertTrue(self.u.status()['pending'])
        self.assertEqual(self.u.current.resolve().name,sha(self.two))
        fresh = up.Updater(self.u.root,self.pub,db_path=self.db)
        self.assertEqual(fresh.recover()['version'],'0.1.0')
        self.assertEqual(self.u.current.resolve().name,sha(self.one))
        self.assertEqual(self.index(),0)

    def test_process_exit_recovers_journal(self):
        self.install(self.one)
        proc = multiprocessing.get_context('spawn').Process(
            target=_exit_during_promotion,args=(self.u.root,self.pub,self.db,self.two))
        proc.start()
        proc.join(15)
        if proc.is_alive():
            proc.terminate()
            proc.join()
        self.assertEqual(proc.exitcode,73)
        fresh = up.Updater(self.u.root,self.pub,db_path=self.db)
        self.assertTrue(fresh.status()['pending'])
        self.assertEqual(fresh.recover()['version'],'0.1.0')
        self.assertEqual(fresh.current.resolve().name,sha(self.one))
        self.assertEqual(self.index(),0)

    def test_no_space_or_missing_db_prevents_switch(self):
        with mock.patch.object(up.shutil,'disk_usage',return_value=mock.Mock(free=0)):
            with self.assertRaises(up.UpgradeError):
                self.install(self.one)
        self.u.db = self.base/'missing.sqlite'
        with self.assertRaises(up.UpgradeError):
            self.install(self.one)
        self.assertFalse(self.u.current.exists())

    def test_concurrent_requests_install_once(self):
        def attempt(_):
            try:
                self.install(self.one)
                return True
            except up.UpgradeError:
                return False
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt,range(2))),1)
        self.assertEqual(len(self.u.status()['backups']),1)

    def test_local_http_checks_version_and_exact_assets(self):
        active = self.u.current
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_GET(self):
                if self.headers['Host']!='admin.invalid':
                    self.send_error(403)
                    return
                prefix = '/releases/'+active.resolve().name+'/'
                if self.path=='/health':
                    body = b'{"ok":true}'
                elif self.path=='/':
                    body = (active/'index.html').read_text().replace('<head>',f'<head><base href="{prefix}">').encode()
                elif self.path==prefix+'app.js':
                    body = b'divergente' if self.server.bad else (active/'app.js').read_bytes()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            server.bad = False
            thread = threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.02},daemon=True)
            thread.start()
            try:
                self.u.health = up.health_http('https://admin.invalid',server.server_port)
                self.install(self.one)
                self.assertTrue(self.u.health(active.resolve()))
                server.bad = True
                self.assertFalse(self.u.health(active.resolve()))
            finally:
                server.shutdown()
                thread.join()

    def test_restore_wal_copy_isolated_and_detect_damage(self):
        self.install(self.one)
        self.install(self.two)
        with contextlib.closing(sqlite3.connect(self.u.root/'jobs.sqlite')) as jobs:
            jobs.execute('CREATE TABLE jobs(id INTEGER)')
        name = self.u.backup()['backups'][0]
        self.live.execute('INSERT INTO sequence VALUES(2)')
        dst = self.base/'isolated'
        self.assertEqual(self.u.restore_copy(name,dst)['version'],'0.1.1')
        self.assertTrue((dst/'jobs.sqlite').is_file())
        with contextlib.closing(sqlite3.connect(dst/'control.sqlite')) as db:
            self.assertEqual(db.execute('SELECT * FROM sequence').fetchall(),[(1,)])
        self.assertEqual(self.live.execute('SELECT count(*) FROM sequence').fetchone()[0],2)
        restored = up.Updater(dst,self.pub,db_path=dst/'control.sqlite')
        self.assertEqual(restored.rollback()['version'],'0.1.0')
        with self.assertRaises(up.UpgradeError):
            self.u.restore_copy(name,dst)
        (self.u.snapshots/name/'control.sqlite').write_bytes(b'changed')
        with self.assertRaises(up.UpgradeError):
            self.u.restore_copy(name,self.base/'bad')
        self.assertFalse((self.base/'bad').exists())


if __name__ == '__main__':
    unittest.main()
