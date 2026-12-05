"""Instalação nova e isolada do banco PocketBase. Nenhuma alteração em instâncias existentes."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BINARY_SHA256 = '8e9805c9d92c50a4ff2bce97579d13e2ddfa138cab10cf6f9e8f6db8016ffa30'
HELPER = '0005_z_initial_user.js'
INITIAL = """migrate((app) => {
    const collection = app.findCollectionByNameOrId('users')
    if (app.findRecordsByFilter(collection, "id != ''", "", 1, 0).length !== 0) {
        throw new Error('USERS_NOT_EMPTY')
    }
    const fd = $os.getenv('PB_BOOT_FD')
    const input = JSON.parse(toString($os.readFile('/proc/self/fd/' + fd)))
    const user = new Record(collection)
    user.setEmail(input.email)
    user.setPassword(input.password)
    user.setVerified(false)
    app.save(user)
})
"""


class InstallError(Exception):
    pass


def require(check, message):
    if not check:
        raise InstallError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def binary_path(binary):
    p = Path(binary).resolve(strict=True)
    require(p.is_file() and digest(p) == BINARY_SHA256,
            'É necessário o executável verificado do PocketBase 0.40.6 para Linux amd64.')
    return p


def shape(db):
    tables = [row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'")]
    result = {}
    for table in tables:
        fields = db.execute('SELECT name,type,"notnull",pk FROM pragma_table_info(?)',(table,))
        result[table] = sorted([name,kind,bool(required),bool(primary)] for name,kind,required,primary in fields)
    encoded = json.dumps(result,sort_keys=True,separators=(',',':')).encode()
    return len(tables),sum(map(len,result.values())),hashlib.sha256(encoded).hexdigest()


def verify(directory,manifest):
    for name in ('data.db','auxiliary.db'):
        require((directory/name).is_file(),'Banco esperado ausente.')
        with contextlib.closing(sqlite3.connect((directory/name).as_uri()+'?mode=ro',uri=True)) as db:
            require(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'Integridade não confirmada.')
            require(not db.execute('PRAGMA foreign_key_check').fetchall(),'Referência inconsistente.')
    with contextlib.closing(sqlite3.connect((directory/'data.db').as_uri()+'?mode=ro',uri=True)) as db:
        observed = {r[0] for r in db.execute('SELECT file FROM _migrations')}
        require(set(manifest['migrations']) | {HELPER} <= observed,'Histórico de migração incompleto.')
        tables,fields,signature = shape(db)
        require(signature == manifest['schema'],'Estrutura diferente da auditoria de referência.')
        rows = db.execute('SELECT id,verified FROM users').fetchall()
        require(len(rows)==1 and not rows[0][1],'Identidade inicial inconsistente.')
        rule = '@request.auth.id = "'+rows[0][0]+'"'
        require(db.execute("SELECT listRule,viewRule FROM _collections WHERE name='clients'").fetchone()==(rule,rule),
                'A regra inicial não corresponde à conta provisionada.')
        allowed = {'users':1,'settings':1,'ai_settings':1,'local_ai_agents':4,'billing_templates':4}
        collections = [r[0] for r in db.execute('SELECT name FROM _collections')]
        for name in collections:
            require(re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*',name),'Coleção inesperada.')
            count = db.execute('SELECT count(*) FROM "'+name+'"').fetchone()[0]
            require(count==allowed.get(name,0),'Quantidade de registros inesperada na instalação nova.')
    return dict(pocketbase='0.40.6',migracoes_do_projeto=len(manifest['migrations']),
                migracao_inicial_temporaria=1,tabelas=tables,colunas=fields,colecoes=len(collections),
                esquema_sha256=signature,integridade='ok',contas_iniciais=1,email_verificado=False)


def promote_new(source,destination):
    # Linux renameat2 com RENAME_NOREPLACE. Mesmo um diretório vazio preexistente é recusado.
    libc = ctypes.CDLL(None,use_errno=True)
    fn = libc.renameat2
    fn.argtypes = (ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint)
    fn.restype = ctypes.c_int
    require(fn(-100,os.fsencode(source),-100,os.fsencode(destination),1)==0,
            'Destino já existente ou promoção exclusiva indisponível.')


def install(binary,destination,email,password,migrations=HERE.parent/'migrations',local_lists=False):
    require(os.geteuid()!=0,'Use a conta de serviço sem privilégios.')
    pb = binary_path(binary)
    destination = Path(destination).absolute()
    require(destination.parent.is_dir() and not os.path.lexists(destination),
            'Informe um destino inexistente sob um diretório privado já criado.')
    require(not destination.parent.stat().st_mode & 0o022,'O diretório pai não pode aceitar escrita por terceiros.')
    require(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) and len(email)<=254,'E-mail inválido.')
    require(16<=len(password.encode())<=64 and not password.isspace(),
            'Use uma senha exclusiva entre 16 e 64 bytes em UTF-8.')
    manifest = json.loads((HERE/'manifest.json').read_text())
    migrations = Path(migrations)
    require({f.name for f in migrations.glob('*.js')}==set(manifest['migrations']),
            'Conjunto de migrações diferente da base sanitizada.')
    with tempfile.TemporaryDirectory(prefix='.pb-inicial-',dir=destination.parent) as t:
        tmp = Path(t)
        sources,hooks,data = tmp/'migrations',tmp/'empty-hooks',tmp/'data'
        for d in (sources,hooks,data):
            d.mkdir(mode=0o700)
        for name,expected in manifest['migrations'].items():
            src = migrations/name
            require(not src.is_symlink() and src.is_file(),'Migração inválida.')
            content = src.read_bytes()
            require(hashlib.sha256(content).hexdigest()==expected,'Migração fora da revisão validada.')
            (sources/name).write_bytes(content)
        (sources/HELPER).write_text(INITIAL)
        command = [str(pb),'migrate','up','--dir',str(data),'--migrationsDir',str(sources),
                   '--hooksDir',str(hooks),'--automigrate=false','--hooksWatch=false']
        env = {'HOME':str(tmp),'TMPDIR':str(tmp)}
        # Identidade em memória, sem argumento de linha de comando, log ou arquivo de senha.
        fd = os.memfd_create('initial-account')
        try:
            raw = json.dumps(dict(email=email,password=password)).encode()
            require(os.write(fd,raw)==len(raw),'Falha ao preparar a identidade local.')
            os.lseek(fd,0,os.SEEK_SET)
            result = subprocess.run(command,cwd=tmp,env={**env,'PB_BOOT_FD':str(fd)},pass_fds=(fd,),
                                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,timeout=120)
            require(result.returncode==0,'Falha na migração inicial. Confira versão, identidade e permissões.')
        finally:
            os.close(fd)
        report = verify(data,manifest)
        (sources/HELPER).unlink()
        # Uma segunda execução deve reconhecer todo o histórico sem a migração temporária.
        result = subprocess.run(command,cwd=tmp,env=env,stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=120)
        require(result.returncode==0 and verify(data,manifest)==report,'Reaplicação do histórico inconsistente.')
        if local_lists:
            from read_lists import prepare
            prepare(data,migrations.parent/'hooks')
            report['listas_locais_preparadas'] = ['clients','plans']
        promote_new(data,destination)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary',required=True,type=Path)
    parser.add_argument('--destination',required=True,type=Path)
    parser.add_argument('--local-lists',action='store_true',
                        help='Preparar somente as listagens locais de clientes e planos no banco novo.')
    args = parser.parse_args()
    try:
        require(sys.stdin.isatty(),'Use um terminal local interativo e privado.')
        os.umask(0o077)
        email = getpass.getpass('E-mail do primeiro administrador do aplicativo (oculto): ').strip()
        password = getpass.getpass('Senha exclusiva (16 a 64 bytes): ')
        require(password==getpass.getpass('Confirme a senha: '),'Senhas diferentes.')
        print(json.dumps(install(args.binary,args.destination,email,password,local_lists=args.local_lists),ensure_ascii=False,indent=2))
    except InstallError as e:
        parser.exit(2,str(e)+'\n')
    except Exception:
        parser.exit(2,'Instalação interrompida. Confira o executável, os arquivos e as permissões locais.\n')


if __name__=='__main__':
    main()
