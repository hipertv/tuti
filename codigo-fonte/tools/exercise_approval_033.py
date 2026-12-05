"""Ensaios do CAT original em pseudoterminal privado com OpenSSL e pexpect."""
from pathlib import Path
import os,tempfile,shutil,hashlib,sys,subprocess,pexpect
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as pem
from secrets import token_urlsafe
project=Path(__file__).resolve().parents[1];sys.path.insert(0,str(project/'backend'))
from control import upgrade
cat=project/'docs/CAT-APROVAR-0.3.3.txt'
with tempfile.TemporaryDirectory() as name:
 d=Path(name)
 key=Ed25519PrivateKey.generate()
 pw=token_urlsafe(25)
 priv=d/'release-private.pem';pub=d/'release-public.pem'
 priv.write_bytes(key.private_bytes(pem.Encoding.PEM,pem.PrivateFormat.PKCS8,pem.BestAvailableEncryption(pw.encode())));priv.chmod(0o600)
 pem_bytes=key.public_key().public_bytes(pem.Encoding.PEM,pem.PublicFormat.SubjectPublicKeyInfo);pub.write_bytes(pem_bytes)
 pkg=next((project/'releases').glob('*UPGRADE-0.3.3.zip'));shutil.copy(pkg,d/pkg.name)
 out=d/'Gestor-XUI-aprovados/GESTOR-XUI-APROVADO-0.3.3.zip'
 for mode in ('badpin','cancel','badpass','approve','repeat'):
    env=dict(os.environ,HOME=str(d))
    ch=pexpect.spawn('/bin/bash',[str(cat)],cwd=str(d),env=env,encoding='utf-8',timeout=8,echo=False)
    ch.expect('release-public.pem:');ch.sendline(str(d))
    ch.expect('Central de upgrades:');ch.sendline('0'*64 if mode=='badpin' else hashlib.sha256(pem_bytes).hexdigest())
    if mode!='badpin':
        ch.expect('digite APROVAR:');ch.sendline('' if mode=='cancel' else 'APROVAR')
        if mode!='cancel':
            ch.expect('pass phrase for');ch.sendline(pw if mode!='badpass' else 'errada')
            if mode=='badpass':
                # Versões do OpenSSL podem repetir o prompt.
                for _ in range(3):
                    if ch.expect(['pass phrase for',pexpect.EOF])==1:break
                    ch.sendline('errada')
    ch.expect(pexpect.EOF);ch.close()
    ok=mode in ('approve','repeat')
    assert (ch.exitstatus==0)==ok,(mode,ch.exitstatus)
    assert out.exists()==ok
    if ok:
        meta,files=upgrade._verify(out.read_bytes(),key.public_key())
        with __import__('zipfile').ZipFile(pkg) as a,__import__('zipfile').ZipFile(out) as b:
            assert [n for n in a.namelist() if a.read(n)!=b.read(n)]==['manifest.sig']
    print('OK',mode)
