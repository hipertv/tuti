"""Comparação local optativa. Lê apenas revisões previamente conferidas e usa dados de teste."""

import argparse
import base64
import json
import re
import sqlite3
import subprocess
from datetime import date
from hashlib import sha256
from itertools import product
from pathlib import Path

from .arvore import Arvore, Linha, Revenda, uso
from .calculos import Plano, mensalidade, preco_saas, proximo_vencimento, recarga

HASHES = {
    "monthly.php": "adf17259181cafd63335349e60fa17b806fe13c6d2fc92fe57a9ebcc4c9f3aa9",
    "ws_upgrade.php": "de6daa561973b540ffbd5c4231937a87e8023db971d3d27e968328662dba9895",
    "xuiResellerBusiness.ts": "a3f229ccc5b6364456469af6838552e38667855b3ad149dd4c939e007fbadc8d",
}


def ler(path, hashes=HASHES):
    dados = path.read_bytes()
    if sha256(dados).hexdigest() != hashes[path.name]:
        raise ValueError(
            "Revisão diferente. Fazer nova leitura técnica antes de executar trechos."
        )
    return dados.decode("utf8")


def trecho(texto, inicio, fim):
    return "\n".join(texto.splitlines()[inicio - 1 : fim])


def comparar(a, b, nome):
    if a != b:
        raise AssertionError(f"Divergência em {nome}")


def validar_consulta(php, deslocamento=0):
    # Apenas a consulta de leitura da revisão fixada. Base temporária com dois escopos.
    consulta = trecho(php, 143 + deslocamento, 156 + deslocamento).split('"')[1]
    especial = int(re.search(r":tenant_id = (\d+)", consulta).group(1))
    normal = especial + 1
    banco = sqlite3.connect(":memory:")
    try:
        banco.executescript("""
          CREATE TABLE resellers(id, master_reseller_id, tenant_id);
          CREATE TABLE clients(tenant_id, reseller_id, connections, is_test, status, expires_at);
        """)
        arvore = Arvore(
            "a",
            [Revenda("a", "r", None), Revenda("a", "f", "r"), Revenda("a", "v", None)],
        )
        agora = 1704067200  # 2024-01-01 00:00 UTC
        linhas = [
            Linha("a", "1", "r", 2, False, True, agora),
            Linha("a", "2", "f", 5, False, False, agora + 86399),
            Linha("a", "3", "f", 4, False, True, agora + 86399),
            Linha("a", "4", "v", 23, False, True, agora + 10),
            Linha("a", "5", "f", 20, True, True, agora + 10),
        ]
        for t in [normal, especial]:
            banco.executemany(
                "INSERT INTO resellers VALUES(?,?,?)",
                [(r.id, r.superior, t) for r in arvore.itens.values()],
            )
            for r in linhas:
                data = {"2": "01/01/2024", "3": "2024-01-01"}.get(
                    r.id, str(r.vence_epoch)
                )
                banco.execute(
                    "INSERT INTO clients VALUES(?,?,?,?,?,?)",
                    (
                        t,
                        r.revenda,
                        r.conexoes,
                        r.teste,
                        "active" if r.ativa else "blocked",
                        data,
                    ),
                )
        for t, politica in [(normal, "estado"), (especial, "validade")]:
            esperado = banco.execute(
                consulta,
                dict(root="r", tenant_id=t, epoch=agora, now="2024-01-01 00:00:00"),
            ).fetchone()[0]
            comparar(
                uso(
                    arvore,
                    "r",
                    linhas,
                    completo=True,
                    criterio=politica,
                    agora_epoch=agora,
                )[0],
                esperado,
                "soma de conexões",
            )
    finally:
        banco.close()


NODE = r"""
import {loadNodeRuntime} from '@php-wasm/node'
import {PHP} from '@php-wasm/universal'
import {stripTypeScriptTypes} from 'node:module'
import {readFileSync} from 'node:fs'
const input=JSON.parse(readFileSync(0,'utf8'))
const ts=await import('data:text/javascript;base64,'+Buffer.from(stripTypeScriptTypes(input.ts)).toString('base64'))
const php=new PHP(await loadNodeRuntime('8.3',{emscriptenOptions:{processId:1}}))
try {
  const r=await php.run({code:input.php})
  if(r.errors || r.exitCode) throw Error('Falha no interpretador da referência')
  const ref=JSON.parse(r.text)
  const mensal=input.cases.mensal.map(([tipo,conexoes,min,max,extra])=>{
    const porPlano=tipo.startsWith('plan_')
    let dados={enabled:true,type:porPlano?'plan':tipo,valueCents:351,extraCents:extra,planId:porPlano?'p':null,
      dueDate:'2028-01-01',dueTime:'23:30',recurrenceDays:30,reloadCredits:0,reloadMode:'difference',minConnectionsCharge:2,maxClients:0}
    let plano=porPlano?{id:'p',ownerId:'r',name:'P',status:'active',type:tipo.slice(5),valueCents:207,minConnections:min,maxConnections:max}:undefined
    let total=ts.calculateMonthlyBilling(dados,{complete:true,connections:conexoes,activeClients:0},'r',plano)
    return [total.quantity,total.unitCents,total.totalCents]
  })
  const recarga=input.cases.recarga.map(args=>ts.calculateCreditReload(...args).newHundredths)
  const datas=input.cases.datas.map(([data,dias])=>ts.nextMonthlyDueDate(data,dias,ref.hoje))
  console.log(JSON.stringify({ref,ts:{mensal,recarga,datas},node:process.version}))
} finally { php.exit() }
"""


def validar_superadmin(vetores, esperado):
    # Exercita o preço realmente devolvido pelo catálogo, usando banco em memória.
    from control.saas import plan

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        db.execute("CREATE TABLE saas_plans(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        obtidos = []
        for preco, percentual in vetores:
            dados = dict(
                amount_cents=preco, discount_percent=percentual, discount_active=True
            )
            db.execute(
                "INSERT OR REPLACE INTO saas_plans VALUES(?,?)",
                ("p", json.dumps(dados)),
            )
            obtidos.append(plan(db, "p")["final_cents"])
        comparar(obtidos, esperado, "preço final do catálogo Superadmin")
    finally:
        db.close()


def executar(webstream, gestor, npm, etapa212=False):
    hashes = dict(HASHES)
    recibo = ""
    if etapa212:
        from . import referencia_212

        hashes.update(
            {
                "monthly.php": referencia_212.MONTHLY,
                "ws_credit_receipt.php": referencia_212.RECEIPT,
            }
        )
        recibo = referencia_212.trecho_recibo(webstream)
        webstream = webstream / "webstream-reference"
    m = ler(webstream / "includes/monthly.php", hashes)
    mensal = trecho(m, 238, 270) if etapa212 else trecho(m, 190, 222)
    carga = trecho(m, 280, 282) if etapa212 else trecho(m, 230, 232)
    u = ler(webstream / "includes/ws_upgrade.php")
    ts = ler(gestor / "frontend/src/lib/xuiResellerBusiness.ts")
    validar_consulta(m, 16 if etapa212 else 0)
    casos = dict(
        mensal=[
            (t, c, lo, hi, e)
            for t, c, (lo, hi), e in product(
                ["fixed", "connection", "plan_fixed", "plan_connection"],
                [0, 1, 2, 5, 19, 50000],
                [(0, 0), (2, 0), (3, 7), (2, 2)],
                [0, 127],
            )
        ],
        recarga=list(
            product(
                [0, 1, 99, 100, 999, 1000, 1001, 2500123],
                [0, 1, 10, 1000, 50000],
                ["add", "difference"],
            )
        ),
        datas=list(
            product(["2000-01-01", "2036-02-28", "2039-12-31"], [1, 30, 365, 3650])
        ),
        descontos=list(product([100, 101, 199, 251, 99999, 100000000], range(51))),
    )
    # Apenas entradas sintéticas e funções puras conferidas. Leituras das tabelas são substituídas
    # por argumentos explícitos. Nenhum include, hook, bootstrap ou script do pacote é iniciado.
    codigo = (
        """<?php
    date_default_timezone_set('UTC');
    function panelMonthlyTreeConnectionCount($id){return $GLOBALS['c'];}
    function panelMonthlyActiveClientCount($id){return 0;}
    function panelMonthlyPlan($id){return $GLOBALS['p'];}
    function wsUpgradeDiscountForPlan($id){return $GLOBALS['desconto'];}
    """
        + mensal
        + "\n"
        + trecho(u, 40, 44)
        + """
    $casos=json_decode(base64_decode('"""
        + base64.b64encode(json.dumps(casos).encode()).decode()
        + """'),true);
    $out=['php'=>PHP_VERSION,'hoje'=>date('Y-m-d')];
    foreach ($casos['mensal'] as [$tipo,$c,$lo,$hi,$extra]){
      $p=['status'=>'active','name'=>'P','plan_type'=>substr($tipo,5),'value'=>2.07,'min_connections'=>$lo,'max_connections'=>$hi];
      $r=['id'=>1,'monthly_type'=>str_starts_with($tipo,'plan_')?'plan':$tipo,'monthly_value'=>3.51,'monthly_extra'=>$extra/100,
          'min_connections_charge'=>2,'monthly_plan_id'=>1];
      $v=panelMonthlyBilling($r);
      $out['mensal'][]=[$v['quantity'],round($v['unit']*100),round($v['amount']*100)];
    }
    foreach ($casos['recarga'] as [$saldo,$carga,$modo]){
      $r=['id'=>1,'credits'=>$saldo/100,'reload_credits'=>$carga,'reload_mode'=>$modo];
      """
        + carga
        + """
      $out['recarga'][]=round($newCredits*100);
    }
    foreach ($casos['datas'] as [$d,$n]){
      $out['datas'][]=panelMonthlyNextDueDate(['monthly_due_date'=>$d,'recurrence_days'=>$n]);
    }
    foreach ($casos['descontos'] as [$valor,$desconto]){
      $out['descontos'][]=wsUpgradePlanPrice(['id'=>1,'amount_cents'=>$valor]);
    }
    """
        + recibo
        + """
    echo json_encode($out,JSON_THROW_ON_ERROR);
    """
    )
    processo = subprocess.run(
        ["node", "--input-type=module", "-e", NODE],
        cwd=npm,
        input=json.dumps(dict(php=codigo, ts=ts, cases=casos)),
        text=True,
        capture_output=True,
        timeout=90,
    )
    if processo.returncode:
        raise RuntimeError(
            "Falha na comparação. Confira Node 24 e dependências PHP WASM."
        )
    resultado = json.loads(processo.stdout)
    ref = resultado["ref"]
    hoje = date.fromisoformat(ref["hoje"])
    mensal = []
    for tipo, c, lo, hi, extra in casos["mensal"]:
        p = (
            Plano("a", "r", "p", tipo[5:], 207, lo, hi)
            if tipo.startswith("plan_")
            else None
        )
        v = mensalidade(
            empresa="a",
            titular="r",
            habilitada=True,
            completo=True,
            conexoes=c,
            modalidade="plan" if p else tipo,
            centavos=351,
            adicional=extra,
            minimo=2,
            plano_id="p" if p else None,
            plano=p,
        )
        mensal.append([v.quantidade, v.unitario_centavos, v.total_centavos])
    python = dict(
        mensal=mensal,
        recarga=[recarga(*x) for x in casos["recarga"]],
        datas=[
            proximo_vencimento(hoje, date.fromisoformat(d), n).isoformat()
            for d, n in casos["datas"]
        ],
        descontos=[preco_saas(*x) for x in casos["descontos"]],
    )
    for nome, valores in python.items():
        comparar(valores, ref[nome], nome + " PHP")
        if nome != "descontos":
            comparar(valores, resultado["ts"][nome], nome + " TypeScript")
    validar_superadmin(casos["descontos"], ref["descontos"])
    detalhes = referencia_212.validar_portal(casos, ref, comparar) if etapa212 else {}
    return {
        **detalhes,
        "resultado": "coincidência nos vetores avaliados",
        "php_wasm": ref["php"],
        "node": resultado["node"],
        "sha256": hashes,
        "php_python_typescript": {
            k: len(casos[k]) for k in ("mensal", "recarga", "datas")
        },
        "php_python_superadmin_descontos": len(casos["descontos"]),
        "sqlite_python_soma_conexoes": 2,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--etapa212",
        action="store_true",
        help="Primeiro diretório contém webstream-reference e webstream-current.",
    )
    for nome in ["webstream", "gestor", "npm"]:
        parser.add_argument(nome, type=Path)
    print(
        json.dumps(executar(**vars(parser.parse_args())), ensure_ascii=False, indent=2)
    )
