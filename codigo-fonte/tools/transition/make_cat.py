"""Gera um comando CAT autocontido que confere o ZIP antes de executar o assistente."""

from pathlib import Path
from hashlib import sha256
import argparse, io, zipfile

TEMPLATE = r"""sudo /usr/bin/python3.12 -I -B -c "$(cat <<'GESTOR_032_PY'
import hashlib,io,os,pathlib,stat,subprocess,sys,tempfile,zipfile
P=pathlib.Path
os.umask(0o077)
def check(ok,msg):
    if not ok: raise SystemExit(msg)
check(os.geteuid()==0 and sys.version_info[:2]==(3,12),"Use sudo e Python 3.12.")
p=P(sys.argv[1])
check(p.is_file() and not p.is_symlink(),"Execute na pasta do ZIP de transição original.")
with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
    check(stat.S_ISREG(os.fstat(f.fileno()).st_mode),"Arquivo inválido.")
    data=f.read(67108865)
check(hashlib.sha256(data).hexdigest()=="ZIP_DIGEST","SHA-256 do ZIP divergente. Nada aplicado.")
base=P("/var/backups/gestor-xui")
for d in (P("/var"),base.parent,base):
    if d!=P("/var"): d.mkdir(mode=0o700,exist_ok=True)
    st=d.lstat()
    check(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,"Confira o diretório de backup e suas permissões.")
check(stat.S_IMODE(base.stat().st_mode)==0o700,"A pasta /var/backups/gestor-xui deve ser privada, modo 0700.")
work=P(tempfile.mkdtemp(prefix="transicao-032-",dir=base))
with zipfile.ZipFile(io.BytesIO(data)) as z:
    for item in z.infolist():
        path=P(item.filename)
        check(path.parts[:1]==("Transicao",) and ".." not in path.parts and stat.S_ISREG(item.external_attr>>16),"Entrada inválida.")
        dest=work/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("xb") as f: f.write(z.read(item))
root=work/"Transicao"
manifest="MANIFEST_DIGEST"
check(hashlib.sha256((root/"SHA256SUMS").read_bytes()).hexdigest()==manifest,"Manifesto divergente.")
print("Instalador conferido em",root,flush=True)
result=subprocess.run(["/usr/bin/python3.12","-I","-B",str(root/"tools/transition/assist.py"),"--manifest-sha256",manifest],cwd=root,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","HOME":"/root","TERM":"xterm"})
sys.exit(result.returncode)
GESTOR_032_PY
)" "$PWD/GESTOR-XUI-TRANSICAO-0.3.2.zip"
"""


def render(package, *, check_only=False):
    return render_bytes(package.read_bytes(), check_only=check_only)


def render_bytes(raw, *, check_only=False):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = z.read("Transicao/SHA256SUMS")
    template = TEMPLATE
    if check_only:
        marker = '"--manifest-sha256",manifest]'
        if template.count(marker) != 1:
            raise ValueError("Não foi possível fixar o modo de conferência.")
        template = template.replace(marker, '"--manifest-sha256",manifest,"--check-only"]')
    return template.replace("ZIP_DIGEST", sha256(raw).hexdigest()).replace(
        "MANIFEST_DIGEST", sha256(manifest).hexdigest()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    print(render(args.package, check_only=args.check_only), end="")
