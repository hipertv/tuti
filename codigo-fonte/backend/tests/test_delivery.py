"""Compatibilidade das distribuições e fronteira de operação do Superadmin."""

import hashlib, json, os, tempfile, unittest, uuid, zipfile
from pathlib import Path
from unittest.mock import patch
from control import publication, worker, web, lab


class Delivery(unittest.TestCase):
    def test_public_actions_require_privileged_dispatch(self):
        self.assertIn("upgrade.public_status", web.READ)
        for op in (
            "public_approve",
            "public_preview",
            "public_publish",
            "public_rollback",
        ):
            self.assertIn("upgrade." + op, web.WRITE)

    def test_approval_receipt(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(
                publication, "import_approval", return_value={"approved": True}
            ) as apply,
        ):
            h = dict(
                action="public_approve", actor="owner", id=str(uuid.uuid4()), sha=""
            )
            ledger = Path(temp) / "jobs.sqlite"
            raw = json.dumps(dict(request={}, signature="")).encode()
            for _ in range(2):
                self.assertTrue(worker.run(None, ledger, h, raw)["approved"])
            self.assertIn("error", worker.run(None, ledger, h, b"{}"))
            self.assertEqual(apply.call_count, 1)

    def test_lab_does_not_inherit_external_configuration(self):
        with patch.dict(
            os.environ,
            {
                "GESTOR_NOTIFY_HOSTS": "example.test",
                "GESTOR_MP_MODE": "live",
                "GESTOR_PUBLIC_DIR": "unused",
                "GESTOR_AI_ENABLED": "YES",
            },
        ):
            env = lab.environment("http://localhost:19372")
            self.assertEqual(
                [k for k in env if k.startswith("GESTOR_")], ["GESTOR_PORTAL_ORIGIN"]
            )

    def test_web_packages_match_builds(self):
        root = Path(__file__).resolve().parents[2]
        for v in ("0.2.2", "0.3.0", "0.3.1", "0.3.2", "0.3.3"):
            with zipfile.ZipFile(
                root / "releases" / ("GESTOR-XUI-UPGRADE-" + v + ".zip")
            ) as z:
                if v == "0.2.2":
                    self.assertEqual(
                        hashlib.sha256(Path(z.filename).read_bytes()).hexdigest(),
                        "c81287f3eaa122fd4366912412bdbd9c901b759c6e3bee7ea2c36d74fe3329e3",
                    )
                    continue
                if v == "0.3.0":
                    self.assertEqual(hashlib.sha256(Path(z.filename).read_bytes()).hexdigest(), "6e88a5457e610a2b496339584e9fe07b73d825490187dbbaa51ec9e02415cda9")
                    continue
                if v == "0.3.1":
                    self.assertEqual(hashlib.sha256(Path(z.filename).read_bytes()).hexdigest(), "ff34fcb92d6f6af92aaaa7eca076c1be97ca1b2bd7e6a1531145ca1633f5793d")
                    continue
                if v == "0.3.2":
                    self.assertEqual(hashlib.sha256(Path(z.filename).read_bytes()).hexdigest(), "5b6468e6f31ba814880714f654e81dd9570419bcc07f66c766c9be83f326c0d8")
                for site, folder in [("gestor", "dist"), ("portal", "portal/dist")]:
                    base = root / "frontend" / folder
                    for rel in [
                        "index.html",
                        *(
                            f.relative_to(base).as_posix()
                            for f in (base / "assets").rglob("*")
                            if f.is_file()
                        ),
                    ]:
                        self.assertEqual(
                            hashlib.sha256(
                                z.read("public/" + site + "/" + rel)
                            ).digest(),
                            hashlib.sha256((base / rel).read_bytes()).digest(),
                            rel,
                        )
                js = z.read("public/app.js")
                self.assertIn(b"function publicationPanel(", js)
                if v == "0.3.3":
                    self.assertEqual(
                        js, (root / "frontend/superadmin/app.js").read_bytes()
                    )
