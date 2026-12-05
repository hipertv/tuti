import io
import json
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import distribute as d
else:
    import distribute as d


class Distribution(unittest.TestCase):
    def test_cumulative(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = Path(tmp) / "SHA256SUMS"
            prev.write_bytes(
                b"a" * 64
                + b"  frontend/src/main.tsx\n"
                + b"b" * 64
                + b"  frontend/dist/assets/old.js\n"
            )
            with self.assertRaises(d.ov.Invalid):
                d.previous_check({}, prev, [])
            d.previous_check({"frontend/src/main.tsx": b""}, prev, [])
            d.previous_check({}, prev, ["frontend/src/main.tsx"])

    def test_reproducible(self):
        files = {"README.md": b"a", "docs/manual.md": b"b"}
        raw = d.archive(files)
        self.assertEqual(raw, d.archive(dict(reversed(list(files.items())))))
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertEqual(len(z.namelist()), 3)

    def test_private(self):
        for name, data in [
            ("docs/a.db", b""),
            ("docs/example.json", b"SQLite format 3\0"),
            ("backend/local.env", b""),
            ("docs/x.md", b"-----BEGIN " + b"PRIVATE KEY-----"),
        ]:
            with self.assertRaises(d.ov.Invalid):
                d.safe(name, data)

    def test_web_must_match(self):
        files = {
            "frontend/portal/dist/index.html": b"portal",
            "frontend/superadmin/app.js": b"app",
        }
        web = {"portal/index.html": b"portal", "app.js": b"app"}
        d.verify_frontend(files, web)
        with self.assertRaises(d.ov.Invalid):
            d.verify_frontend(files, {**web, "app.js": b"outra"})

    def test_history_format(self):
        previous = (d.ROOT / "releases/historico-022.json").read_bytes()
        self.assertEqual(len(d.history_keys(previous)), 4)
        first = next(iter(json.loads(previous).items()))
        pair = json.dumps(first[0]) + ":" + json.dumps(first[1])
        for malformed in [
            b"[]",
            b"{}",
            b'{"abc":4}',
            b" " * 262145,
            ("{" + pair + "," + pair + "}").encode(),
            json.dumps({first[0].upper(): first[1]}).encode(),
            json.dumps({first[0]: ""}).encode(),
        ]:
            with self.assertRaises(d.ov.Invalid):
                d.history_keys(malformed)

    def test_immutable_recovery_references(self):
        for name in [
            "releases/historico-022.json",
            "releases/assinatura-022.pem",
            "releases/base-021.sha256",
            "docs/RELATORIO-0.2.2.pdf",
            "releases/GESTOR-XUI-UPGRADE-0.2.2.zip",
        ]:
            prior = (d.ov.sha(b"old") + "  " + name + "\n").encode()
            d.previous_check({name: b"old"}, prior, [])
            with self.assertRaises(d.ov.Invalid):
                d.previous_check({name: b"new"}, prior, [])
            with self.assertRaises(d.ov.Invalid):
                d.previous_check({}, prior, [name])

    def test_previous_transition_verified_independently(self):
        paths = [
            d.transition_name("0.3.0"),
            "releases/historico-030.json",
            "releases/assinatura-030.pem",
            "releases/GESTOR-XUI-UPGRADE-0.3.0.zip",
        ]
        files = {n: (d.ROOT / n).read_bytes() for n in paths}
        d.check_transition(files, "0.3.0", historical=True)
        files[paths[1]] += b"\n"
        with self.assertRaises(d.ov.Invalid):
            d.check_transition(files, "0.3.0", historical=True)

    def test_base_032_and_history_including_031_transition(self):
        root = d.ROOT / "releases"
        previous, digest = d.BASES["0.3.2"]
        self.assertEqual(previous, "0.3.1")
        manifest = (root / "base-031.sha256").read_bytes()
        self.assertEqual(d.ov.sha(manifest), digest)
        files = {
            name: (d.ROOT / name).read_bytes()
            for name in d.ov.parse(manifest)
            if name.startswith("releases/")
        }
        history = (root / "historico-032.json").read_bytes()
        self.assertEqual(len(d.history_keys(history)), 7)
        d.verify_history(
            files, "releases/GESTOR-XUI-UPGRADE-0.3.2.zip", history, previous
        )
        d.check_transition(files, previous, historical=True)
        files["releases/base-030.sha256"] += b"\n"
        with self.assertRaises(d.ov.Invalid):
            d.check_transition(files, previous, historical=True)

    def test_cat_matches_the_exact_installer_and_command(self):
        path = d.ROOT / d.transition_name("0.3.1")
        raw = path.read_bytes()
        cat = d.make_cat.render(path).encode()
        name = "docs/CAT-INSTALAR-0.3.2.txt"
        d.verify_cat({name: cat}, "0.3.2", raw)
        for files, signature in (
            ({}, raw),
            ({name: cat + b"\n"}, raw),
            ({name: cat}, raw + b"\n"),
        ):
            with self.assertRaises(d.ov.Invalid):
                d.verify_cat(files, "0.3.2", signature)

    def test_base_031_and_upgrade_history(self):
        root = d.ROOT / "releases"
        previous, digest = d.BASES["0.3.1"]
        self.assertEqual(previous, "0.3.0")
        manifest = (root / "base-030.sha256").read_bytes()
        self.assertEqual(d.ov.sha(manifest), digest)
        files = {
            n: (d.ROOT / n).read_bytes()
            for n in d.ov.parse(manifest)
            if n.endswith(".zip")
        }
        history = (root / "historico-031.json").read_bytes()
        self.assertEqual(len(d.history_keys(history)), 6)
        d.verify_history(
            files, "releases/GESTOR-XUI-UPGRADE-0.3.1.zip", history, previous
        )


class SixFiles(unittest.TestCase):
    """Exercita montagem real em pasta descartável com a web 0.2.2 e a chave efêmera do teste.

    O PDF anterior serve exclusivamente à conferência de identidade binária das cópias.
    O teste não depende de a distribuição final já estar assinada ou de um navegador.
    """

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.home = Path(tmp.name).resolve()
        cls.root = cls.home / "projeto"
        cls.root.mkdir()
        cls.previous = cls.root / "releases/base-022.sha256"
        cls.key = cls.root / "releases/assinatura-030.pem"
        cls.history = cls.root / "releases/historico-030.json"
        cls.package = cls.root / "releases/GESTOR-XUI-UPGRADE-0.3.0.zip"
        cls.report = cls.root / "docs/RELATORIO-0.3.0.pdf"
        manifest = d.ov.parse((d.ROOT / "releases/base-022.sha256").read_bytes())
        cls.removed = []
        for name in [
            *manifest,
            "releases/base-022.sha256",
            "releases/historico-030.json",
        ]:
            if name.startswith(
                ("frontend/dist/", "frontend/portal/dist/", "frontend/superadmin/")
            ):
                continue
            if not (d.ROOT / name).is_file():
                cls.removed.append(name)
                continue
            dest = cls.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(d.ROOT / name, dest)
        for rel in (
            "tools/transition/install.py",
            "tools/transition/verify_local.py",
            "tools/transition_backup.py",
        ):
            (cls.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(d.ROOT / rel, cls.root / rel)
        for name in d.upgrade.runtime_files(d.ROOT / "backend/control"):
            rel = "backend/control/" + Path(name).name
            shutil.copyfile(d.ROOT / rel, cls.root / rel)
        old = (cls.root / "releases/GESTOR-XUI-UPGRADE-0.2.2.zip").read_bytes()
        pub = (cls.root / "releases/assinatura-022.pem").read_bytes()
        _, web = d.upgrade._verify(old, d.public_key(pub), historical=True)
        converted = {}
        cls.website = cls.home / "web"
        for path, b in web.items():
            if path.startswith("portal/"):
                rel = "frontend/portal/dist/" + path[7:]
            elif path.startswith("gestor/"):
                rel = "frontend/dist/" + path[7:]
            else:
                rel = "frontend/superadmin/" + path
            converted[rel] = b
            for dest in (cls.root / rel, cls.website / path):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b)
        d.verify_package(converted, "0.2.2", old, pub)
        shutil.copyfile(cls.root / "docs/RELATORIO-0.2.2.pdf", cls.report)
        key = Ed25519PrivateKey.generate()
        cls.key.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        cls.package.write_bytes(
            d.upgrade.pack(
                cls.website,
                key,
                "0.3.0",
                "0.2.2",
                "Ensaio isolado de distribuição.",
                backend=cls.root / "backend/control",
            )
        )
        cls.web_only = d.upgrade.pack(
            cls.website, key, "0.3.0", "0.2.2", "Ensaio sem módulos."
        )
        # Fixture temporária para provar a assinatura, a composição e a cópia
        # do sexto arquivo, sem depender da assinatura privada de uma publicação.
        cls.transition = cls.root / d.transition_name("0.3.0")
        content = {
            path: (cls.root / path).read_bytes()
            for path in (
                "releases/assinatura-030.pem",
                "releases/historico-030.json",
                "releases/GESTOR-XUI-UPGRADE-0.3.0.zip",
                "tools/transition/install.py",
                "tools/transition/verify_local.py",
                "tools/transition_backup.py",
            )
        }
        content.update(
            {
                "docs/030-Transicao.md": b"ensaio",
                "docs/030-Backup.md": b"ensaio",
                "LEIA-ME.md": b"ensaio",
                "requirements.lock": b"ensaio",
            }
        )
        raw = "".join(
            d.ov.sha(b) + "  " + path + "\n" for path, b in sorted(content.items())
        ).encode()
        content.update({"SHA256SUMS": raw, "SHA256SUMS.sig": key.sign(raw)})
        with zipfile.ZipFile(cls.transition, "x") as z:
            for path, b in content.items():
                z.writestr("Transicao/" + path, b)
        pins = patch.dict(
            d.TRANSITIONS, {"0.3.0": d.ov.sha(cls.transition.read_bytes())}
        )
        pins.start()
        cls.addClassCleanup(pins.stop)
        override = patch.object(d, "ROOT", cls.root)
        override.start()
        cls.addClassCleanup(override.stop)

    def build(self, name, *, verify_only=False):
        out = self.home / name
        log = io.StringIO()
        with redirect_stdout(log):
            d.build(
                "0.3.0",
                self.key,
                out,
                self.previous,
                self.removed,
                verify_only=verify_only,
            )
        expect = {d.ov.sha(p.read_bytes()) + "  " + p.name for p in out.iterdir()}
        self.assertEqual(set(log.getvalue().splitlines()), expect)
        self.assertEqual(len(expect), 6)
        return out

    def test_exact_six_and_determinism(self):
        a = self.build("primeira")
        b = self.build("segunda")
        self.build("primeira", verify_only=True)
        with self.assertRaises(d.ov.Invalid):
            self.build("primeira")
        for f in a.iterdir():
            self.assertEqual(f.read_bytes(), (b / f.name).read_bytes())
        with zipfile.ZipFile(a / "GESTOR-XUI-COMPLETO-0.3.0.zip") as z:
            index = d.ov.parse(z.read("Gestor-XUI/SHA256SUMS"))
            self.assertEqual(len(index) + 1, len(z.infolist()))
            for p in [
                self.key,
                self.history,
                self.package,
                self.report,
                self.transition,
            ]:
                name = p.relative_to(self.root).as_posix()
                self.assertEqual(
                    z.read("Gestor-XUI/" + name), (a / p.name).read_bytes()
                )
                self.assertEqual(index[name], d.ov.sha(p.read_bytes()))

            extracted = self.home / "extraido"
            z.extractall(extracted)
        with patch.object(d, "ROOT", extracted / "Gestor-XUI"):
            self.build("primeira", verify_only=True)

    def test_unlisted_zip(self):
        extra = self.root / "releases/extra.zip"
        try:
            shutil.copyfile(self.package, extra)
            with self.assertRaisesRegex(d.ov.Invalid, "lista de ZIPs"):
                self.build("recusada")
            self.assertFalse((self.home / "recusada").exists())
        finally:
            extra.unlink()

    def test_changed_output_and_extra_file(self):
        out = self.build("alterada")
        extra = out / "extra.txt"
        extra.write_bytes(b"")
        with self.assertRaises(d.ov.Invalid):
            self.build("alterada", verify_only=True)
        extra.unlink()
        (out / self.report.name).write_bytes(b"")
        with self.assertRaises(d.ov.Invalid):
            self.build("alterada", verify_only=True)

    def reject(self, path, changed, errors=d.ov.Invalid):
        old = path.read_bytes()
        try:
            path.write_bytes(changed)
            with self.assertRaises(errors):
                self.build("recusada")
            self.assertFalse((self.home / "recusada").exists())
        finally:
            path.write_bytes(old)

    def test_transition_required_and_pinned(self):
        self.reject(self.transition, self.transition.read_bytes() + b"\n")
        other = self.home / "sem-transicao.zip"
        self.transition.rename(other)
        try:
            with self.assertRaisesRegex(d.ov.Invalid, "transição obrigatória"):
                self.build("recusada")
        finally:
            other.rename(self.transition)
        self.reject(self.root / "tools/transition/install.py", b"divergente")
        files = d.sources(self.root)
        zpath = d.transition_name("0.3.0")
        tampered = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(files[zpath])) as original,
            zipfile.ZipFile(tampered, "w") as z,
        ):
            for name in original.namelist():
                z.writestr(
                    name, bytes(64) if name.endswith(".sig") else original.read(name)
                )
        files[zpath] = tampered.getvalue()
        with (
            patch.dict(d.TRANSITIONS, {"0.3.0": d.ov.sha(files[zpath])}),
            self.assertRaisesRegex(d.ov.Invalid, "Assinatura do instalador"),
        ):
            d.check_transition(files, "0.3.0")

    def test_bad_input(self):
        self.reject(self.previous, self.previous.read_bytes() + b"\n")
        self.reject(self.report, b"")
        self.reject(
            self.key,
            (self.root / "releases/assinatura-022.pem").read_bytes(),
            d.upgrade.UpgradeError,
        )
        self.reject(self.package, self.web_only)
        path = self.root / "backend/control/portal.py"
        self.reject(path, path.read_bytes() + b"\n")
        self.reject(self.root / "frontend/superadmin/app.js", b"changed")

    def test_history_must_be_complete_and_exact(self):
        entries = json.loads(self.history.read_bytes())
        self.assertEqual(len(entries), 5)
        digest = next(iter(entries))
        missing = entries.copy()
        missing.pop(digest)
        self.reject(self.history, json.dumps(missing).encode())
        extra = {**entries, d.ov.sha(self.package.read_bytes()): self.key.read_text()}
        self.reject(self.history, json.dumps(extra).encode())
        entries[digest] = self.key.read_text()
        self.reject(self.history, json.dumps(entries).encode(), d.upgrade.UpgradeError)
