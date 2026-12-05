"""Apoio exclusivo do comparador. Nenhuma dependência do PHP no serviço comercial."""

import hashlib
import secrets
import sqlite3
import uuid
from datetime import datetime
from unittest.mock import patch

MONTHLY = "46963ac890cf22b846d3651c109203164d5915f4edf74bc565d33f8867d8d7a4"
RECEIPT = "b6e2e304ce4c45f0e0eae8dfe2f3dc789fed8e711432cdd2a6c1965cae88af4f"


def trecho_recibo(raiz):
    raw = (raiz / "webstream-current/includes/ws_credit_receipt.php").read_bytes()
    if hashlib.sha256(raw).hexdigest() != RECEIPT:
        raise ValueError("Revisão do recibo diferente da conferida.")
    # A única função desse arquivo conferido depende apenas de PDO e do escopo injetado.
    funcao = raw.decode().split("function wsCreditOnce", 1)[1]
    return (
        "function wsCreditOnce"
        + funcao
        + """
    function whiteLabelCurrentTenantId(){return 1;}
    $pdo=new PDO('sqlite::memory:');
    $pdo->exec('CREATE TABLE teste(saldo INTEGER)');
    $pdo->exec('INSERT INTO teste VALUES(0)');
    $local=function() use ($pdo) {
      $pdo->exec('UPDATE teste SET saldo=saldo+1');
      return ['id'=>1];
    };
    $resultados=[];
    foreach([1,1,2] as $valor){
      try{
        $res=wsCreditOnce($pdo,['account_type'=>'super_admin','account_id'=>0],
                          'transfer',str_repeat('a',32),[$valor],$local);
        $resultado=$res['new']?'aplicado':'repetido';
      }catch(InvalidArgumentException $e){$resultado='conflito';}
      $resultados[]=[$resultado,(int)$pdo->query('SELECT saldo FROM teste')->fetchColumn()];
    }
    $out['recibo']=$resultados;
    """
    )


def validar_portal(casos, ref, comparar):
    from control import business, portal, saas

    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        saas.init(db)
        portal.init(db)
        key = secrets.token_bytes(32)

        def admin(action, **data):
            return saas.dispatch(
                db, key, "admin", "saas." + action, data, str(uuid.uuid4())
            )["id"]

        plano = admin("plan", name="Teste", amount_cents=100, duration_days=30)
        c = admin("company", name="Teste", email="teste@example.org", plan_id=plano)
        db.execute(
            "INSERT INTO portal_users(company_id,username) VALUES(?,?)", (c, "titular")
        )

        def op(action, rid=None, **d):
            return business.dispatch(
                db, c, 1, "titular", "business." + action, d, rid or str(uuid.uuid4())
            )

        op("settings", min_create_hundredths=0, min_transfer_hundredths=1)
        i = op("reseller", username="teste01", monthly=True, due_date="2030-01-01")[
            "id"
        ]
        resultados = []
        request = str(uuid.uuid4())
        for qty in [1, 1, 2]:
            before = db.execute("SELECT count(*) FROM business_lab_ledger").fetchone()[
                0
            ]
            try:
                op("credit", rid=request, to_id=i, amount_hundredths=qty, lab=True)
                n = db.execute("SELECT count(*) FROM business_lab_ledger").fetchone()[0]
                status = "aplicado" if n > before else "repetido"
            except ValueError:
                status = "conflito"
            saldo = db.execute(
                "SELECT balance FROM business_resellers WHERE company_id=? AND id=?",
                (c, i),
            ).fetchone()[0]
            resultados.append([status, saldo])
        comparar(resultados, ref["recibo"], "recibo transacional")
        for (tipo, conexoes, lo, hi, extra), esperado in zip(
            casos["mensal"], ref["mensal"], strict=True
        ):
            p = None
            if tipo.startswith("plan_"):
                p = op(
                    "plan",
                    name="Plano",
                    mode=tipo[5:],
                    value_cents=207,
                    minimum=lo,
                    maximum=hi,
                )["id"]
            op(
                "reseller",
                id=i,
                mode="plan" if p else tipo,
                plan_id=p or "",
                value_cents=351,
                extra_cents=extra,
                minimum=2,
            )
            v = op("preview", id=i, connections=conexoes)
            comparar(
                [v["quantity"], v["unit_cents"], v["total_cents"]],
                esperado,
                "prévia persistente",
            )
        for n, ((saldo, carga, modo), esperado) in enumerate(
            zip(casos["recarga"], ref["recarga"], strict=True)
        ):
            r = op(
                "reseller",
                username=f"conta{n:03}",
                monthly=True,
                mode="fixed",
                value_cents=200,
                due_date="2030-01-01",
                initial_hundredths=saldo,
                reload_credits=carga,
                reload_mode=modo,
            )["id"]
            v = op("preview", id=r, connections=0)
            op("renew", id=r, connections=0, lab=True, proof=v["proof"])
            row = db.execute(
                "SELECT balance FROM business_resellers WHERE company_id=? AND id=?",
                (c, r),
            ).fetchone()
            comparar(row[0], esperado, "saldo persistido após homologação")
        # Mesmo dia civil de referência no PHP (UTC) e no portal (São Paulo).
        instante = int(
            datetime.fromisoformat(ref["hoje"] + "T12:00:00-03:00").timestamp()
        )
        with patch.object(business, "_now", return_value=instante):
            for (anterior, dias), esperado in zip(
                casos["datas"], ref["datas"], strict=True
            ):
                op("reseller", id=i, due_date=anterior, recurrence_days=dias)
                comparar(
                    op("preview", id=i, connections=0)["new_due_date"],
                    esperado,
                    "vencimento no portal",
                )
    finally:
        db.close()
    return dict(
        revisao="Complemento 212",
        recibos_php_portal=len(resultados),
        mesmos_vetores_conferidos_tambem_no_portal=["mensal", "recarga", "datas"],
    )
