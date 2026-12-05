"""Projeção local de duas operações de listagem para uma instalação nova."""
import contextlib
import hashlib
import re
import sqlite3

PINNED = {
    'xui_clients.pb.js':'3dfd70eefd0c1d41db5d9531fa603c4fd9e5fbd898a55455998d532fe519ebdf',
    'xui_native_plans.pb.js':'e0ae3819ce60296c230ff8e75e2e34b66a761e09e382e251b17d5acd9056583d',
    'xui_clients_service.js':'b07a1fbd5accb0aa1de7403f32508aa16cb60b5db3fd62fe43d22cdf76edbec5',
    'xui_native_plans.js':'54c03ad7e1dd88716bbbe82811e03a2fb8c6d24eff1bbc3d76c62a8d6138fa79',
}
MARKER = '!SEM_AUTORIZACAO_DE_ORIGEM!'


def prepare(data,sources):
    # Chamado somente antes da promoção do diretório novo pelo instalador.
    with contextlib.closing(sqlite3.connect((data/'data.db').as_uri()+'?mode=ro',uri=True)) as db:
        users = db.execute('SELECT id FROM users LIMIT 2').fetchall()
    if len(users)!=1 or not re.fullmatch('[a-zA-Z0-9]{15}',users[0][0]):
        raise ValueError('Identidade local indisponível.')
    owner = users[0][0]
    src = {}
    for name,expected in PINNED.items():
        path = sources/name
        raw = path.read_bytes()
        if path.is_symlink() or hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError('Revisão de leitura não confirmada.')
        src[name] = raw.decode()
    # Os recortes operam somente sobre os quatro arquivos fixados acima.
    # A lista de ações e a superfície de código gerada excluem escrita e chamadas externas.
    clients = src['xui_clients.pb.js']
    clients = clients[:clients.index('            detail:')]+'        }\n\n'+clients[clients.index('        const action = body.action'):]
    clients = clients[:clients.index('            if (action === "detail")')]+clients[clients.index('        } catch (error) {'):]
    plans = src['xui_native_plans.pb.js']
    start = plans.index("      if (body.action === 'save')")
    end = plans.index('      return e.json(400, {',plans.index("code: 'XUI_PLAN_DEACTIVATED'"))
    plans = plans[:start]+plans[end:]
    def part(s,a,b):
        start = s.index('function '+a+'(')
        return s[start:s.index('function '+b+'(',start)]
    c = src['xui_clients_service.js']
    c = part(c,'fail','validateId')+part(c,'operationalStatus','getClient')+'module.exports = { listClients }\n'
    p = src['xui_native_plans.js']
    p = (part(p,'fail','validId')+part(p,'integerValue','moneyValue')+
         part(p,'requireAdministrator','readRemoteCatalogue')+part(p,'publicPlan','getOwnedPlan')+
         'module.exports = { listPlans }\n')
    out = data/'read_hooks'
    out.mkdir(mode=0o700)
    for name,code in [('xui_clients.pb.js',clients),('xui_native_plans.pb.js',plans),
                      ('xui_clients_service.js',c),('xui_native_plans.js',p)]:
        if code.count(MARKER)!=int(name.endswith('.pb.js')):
            raise ValueError('Vínculo administrativo inconsistente.')
        if any(word in code for word in ('$http','$os','.save(','.delete(','updateContact(','savePlan(','deactivatePlan(')):
            raise ValueError('Operação fora do escopo de leitura.')
        path = out/name
        path.write_text(code.replace(MARKER,owner))
        path.chmod(0o600)
