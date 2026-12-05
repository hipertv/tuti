"""Contratos da distribuição incremental. As chaves só existem na pasta temporária."""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import overlay as ov
else:
    import overlay as ov


def checksums(root):
    raw = "".join(
        ov.sha(p.read_bytes()) + "  " + p.relative_to(root).as_posix() + "\n"
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != ov.SUMS
    ).encode()
    (root / ov.SUMS).write_bytes(raw)
    return ov.sha(raw)


class OverlayTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base = Path(t.name)
        self.old, self.new, self.out, self.dest, self.key, self.pub = [
            base / n
            for n in (
                "old",
                "new",
                "delta.zip",
                "isolado",
                "privada.pem",
                "publica.pem",
            )
        ]
        self.old.mkdir()
        self.new.mkdir()
        (self.old / "same.md").write_text("versão")
        (self.old / "source.py").write_text("anterior")
        (self.old / "move.txt").write_text("reutilizado")
        (self.old / "unused.md").write_text("histórico")
        (self.new / "same.md").write_text("versão")
        (self.new / "source.py").write_text("raise RuntimeError('não executar')")
        (self.new / "moved.txt").write_text("reutilizado")
        (self.new / "another.txt").write_text("reutilizado")
        pinned = patch.object(ov, "BASE_HASH", checksums(self.old))
        pinned.start()
        self.addCleanup(pinned.stop)
        checksums(self.new)
        self.signing = Ed25519PrivateKey.generate()
        self.key.write_bytes(
            self.signing.private_bytes(
                pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption()
            )
        )
        self.pub.write_bytes(
            self.signing.public_key().public_bytes(
                pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
            )
        )

    def build(self):
        return ov.build(self.old, self.new, self.out, self.key)

    def apply(self):
        return ov.apply(self.old, self.out, self.pub, self.dest)

    def test_reconstruction(self):
        before = ov.tree(self.old, old=True)
        result = self.build()
        self.assertEqual(
            (result["added"], result["changed"], result["removed"], result["blobs"]),
            (2, 1, 2, 1),
        )
        self.assertTrue(self.apply()["isolated"])
        self.assertEqual(ov.tree(self.dest), ov.tree(self.new))
        self.assertEqual(ov.tree(self.old, old=True), before)
        self.assertTrue((self.old / "unused.md").exists())
        self.assertFalse((self.dest / "unused.md").exists())

    def test_empty_destination(self):
        self.build()
        self.dest.mkdir()
        self.apply()
        with self.assertRaises(ov.Invalid):
            self.apply()
        with self.assertRaises(ov.Invalid):
            self.build()

    def test_reject_modified_and_reindexed_base(self):
        self.build()
        (self.old / "same.md").write_text("alterado")
        with self.assertRaises(ov.Invalid):
            self.apply()
        checksums(self.old)
        with self.assertRaises(ov.Invalid):
            self.apply()
        self.assertFalse(self.dest.exists())

    def test_unlisted_local_data(self):
        self.build()
        (self.old / "control.sqlite").write_bytes(b"local")
        with self.assertRaises(ov.Invalid):
            self.apply()
        self.assertFalse(self.dest.exists())

    def test_no_output_inside_input(self):
        self.build()
        self.dest = self.old / "sub"
        with self.assertRaises(ov.Invalid):
            self.apply()
        self.assertFalse(self.dest.exists())

    def test_wrong_key(self):
        self.build()
        self.pub.write_bytes(
            Ed25519PrivateKey.generate()
            .public_key()
            .public_bytes(pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo)
        )
        with self.assertRaises(InvalidSignature):
            self.apply()
        self.assertFalse(self.dest.exists())

    def test_corrupt_content_and_metadata(self):
        self.build()
        with zipfile.ZipFile(io.BytesIO(self.out.read_bytes())) as z:
            items = [(n, z.read(n)) for n in z.namelist()]
        for index in range(len(items)):
            bad = list(items)
            name, data = bad[index]
            bad[index] = (name, data[:-1] + bytes([data[-1] ^ 1]))
            self.out.write_bytes(ov.archive(bad))
            with self.assertRaises((ov.Invalid, InvalidSignature)):
                self.apply()
            self.assertFalse(self.dest.exists())
        self.out.write_bytes(ov.archive(items + [("extra", b"x")]))
        with self.assertRaises(ov.Invalid):
            self.apply()

    def test_refuse_links_or_sensitive_types(self):
        link = self.new / "link.txt"
        link.symlink_to(self.old / "move.txt")
        checksums(self.new)
        with self.assertRaises(ov.Invalid):
            self.build()
        link.unlink()
        (self.new / "control.sqlite").write_bytes(b"local")
        checksums(self.new)
        with self.assertRaises(ov.Invalid):
            self.build()
        self.assertFalse(self.out.exists())

    def test_no_signature_key_in_distribution(self):
        (self.new / "note.txt").write_bytes(self.key.read_bytes())
        checksums(self.new)
        with self.assertRaises(ov.Invalid):
            self.build()
