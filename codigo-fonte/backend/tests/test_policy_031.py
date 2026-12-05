import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from control import installed, upgrade


class ExternalPolicy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "notification-hosts.txt").write_text("")
        self.path = self.root / "external-services.json"

    def environment(self, mode="off", chat=False, live=False):
        self.path.write_text(
            json.dumps(dict(checkout=mode, text_chat=chat, approve_live=live))
        )
        return installed.environment(self.root)

    def test_off_by_default_even_with_inherited_settings(self):
        with patch.dict(
            os.environ,
            GESTOR_MP_MODE="live",
            GESTOR_AI_ENABLED="YES",
            GESTOR_MP_APPROVED="YES",
        ):
            for env in [installed.environment(self.root), self.environment()]:
                self.assertFalse(
                    set(env)
                    & {"GESTOR_MP_MODE", "GESTOR_AI_ENABLED", "GESTOR_MP_APPROVED"}
                )

    def test_independent_approvals_without_external_call(self):
        env = self.environment("sandbox", True)
        self.assertEqual(env["GESTOR_MP_MODE"], "sandbox")
        self.assertEqual(env["GESTOR_AI_ENABLED"], "YES")
        self.assertNotIn("GESTOR_MP_APPROVED", env)
        self.assertEqual(
            self.environment("live", False, True)["GESTOR_MP_APPROVED"], "YES"
        )

    def test_refuse_inconsistent_or_mutable_policy(self):
        for params in [
            ("live", False, False),
            ("off", False, True),
            ("sandbox", 1, False),
            ("other", False, False),
        ]:
            with self.assertRaises(upgrade.UpgradeError):
                self.environment(*params)
        self.path.write_text(
            '{"text_chat":true,"text_chat":false,"checkout":"off","approve_live":false}'
        )
        with self.assertRaises(upgrade.UpgradeError):
            installed.environment(self.root)
        self.path.chmod(0o660)
        with self.assertRaises(upgrade.UpgradeError):
            self.environment()
        self.path.unlink()
        self.path.symlink_to(self.root / "notification-hosts.txt")
        with self.assertRaises(upgrade.UpgradeError):
            installed.environment(self.root)
