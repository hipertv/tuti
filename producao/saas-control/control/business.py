"""Operações comerciais do titular. O razão e as renovações ficam em homologação local."""

import hashlib
import hmac
import json
import re
import sqlite3
import unicodedata
from datetime import date, datetime

from comercial.arvore import Arvore, Revenda
from comercial.calculos import (
    MAX,
    Plano,
    inteiro,
    mensalidade,
    proximo_vencimento,
    recarga,
)

from . import saas
from .saas import _bool, _choice, _fields, _json, _now, _one, _rows, _s, _uid

ACTIONS = frozenset(
    "business." + a
    for a in (
        "read",
        "permissions_preview",
        "permissions",
        "settings",
        "reseller",
        "block",
        "plan",
        "credit",
        "preview",
        "renew",
    )
)
ROLES = {
    "admin": "Admin",
    "atendimento-cliente": "Atendimento à Cliente",
    "dono-servidor": "Dono de Servidor",
    "revenda": "Revenda",
    "revenda-master": "Revenda Master",
    "revenda-ultra": "Revenda Ultra",
}
PERMISSIONS = {
    "credits.sell": "Conceder créditos do próprio saldo",
    "credits.transfer": "Transferir créditos no ramo",
    "credits.infinite": "Créditos ilimitados em homologação",
}
DEFAULTS = dict(min_create_hundredths=1000, min_transfer_hundredths=1000)
RESELLER = dict(
    username="",
    name="",
    email="",
    whatsapp="",
    telegram="",
    parent_id="",
    role="revenda",
    permissions=[],
    server_ids=[],
    monthly=False,
    mode="connection",
    plan_id="",
    value_cents=0,
    extra_cents=0,
    due_date="",
    due_time="23:30",
    recurrence_days=30,
    reload_credits=0,
    reload_mode="difference",
    minimum=0,
    max_clients=0,
    inactivity_days=0,
)
PLAN = dict(
    name="",
    mode="connection",
    value_cents=0,
    minimum=0,
    maximum=0,
    active=True,
    sort_order=0,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS business_schema(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO business_schema VALUES(1);
CREATE TABLE IF NOT EXISTS business_settings(
 company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS business_plans(
 company_id TEXT REFERENCES saas_companies(id),id TEXT NOT NULL,data TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(company_id,id));
CREATE TABLE IF NOT EXISTS business_resellers(
 company_id TEXT REFERENCES saas_companies(id),id TEXT NOT NULL,parent TEXT,plan TEXT,
 normalized TEXT NOT NULL,data TEXT NOT NULL,blocked INTEGER NOT NULL DEFAULT 0 CHECK(blocked IN (0,1)),
 balance INTEGER NOT NULL DEFAULT 0 CHECK(balance BETWEEN 0 AND 9007199254740991),
 created_at INTEGER NOT NULL,updated_at INTEGER NOT NULL,revision INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(company_id,id),UNIQUE(company_id,normalized),
 FOREIGN KEY(company_id,parent) REFERENCES business_resellers(company_id,id),
 FOREIGN KEY(company_id,plan) REFERENCES business_plans(company_id,id));
CREATE TABLE IF NOT EXISTS business_receipts(
 company_id TEXT NOT NULL,rid TEXT NOT NULL,digest TEXT NOT NULL,result TEXT NOT NULL,
 PRIMARY KEY(company_id,rid));
CREATE TABLE IF NOT EXISTS business_lab_ledger(
 seq INTEGER PRIMARY KEY,company_id TEXT NOT NULL,rid TEXT NOT NULL,at INTEGER NOT NULL,
 origin TEXT,target TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),debit INTEGER NOT NULL,
 origin_after INTEGER,target_after INTEGER NOT NULL,kind TEXT NOT NULL,reference TEXT NOT NULL,
 CHECK(debit=0 OR debit=amount),UNIQUE(company_id,rid),
 FOREIGN KEY(company_id,origin) REFERENCES business_resellers(company_id,id),
 FOREIGN KEY(company_id,target) REFERENCES business_resellers(company_id,id));
CREATE UNIQUE INDEX IF NOT EXISTS business_lab_reference ON business_lab_ledger(
 company_id,COALESCE(origin,''),target,reference) WHERE reference<>'' AND kind IN ('grant','transfer');
CREATE TABLE IF NOT EXISTS business_lab_renewals(
 seq INTEGER PRIMARY KEY,company_id TEXT NOT NULL,id TEXT NOT NULL,cycle TEXT NOT NULL,
 at INTEGER NOT NULL,rid TEXT NOT NULL,data TEXT NOT NULL,UNIQUE(company_id,id,cycle),UNIQUE(company_id,rid),
 FOREIGN KEY(company_id,id) REFERENCES business_resellers(company_id,id));
CREATE TABLE IF NOT EXISTS business_events(
 seq INTEGER PRIMARY KEY,company_id TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,
 id TEXT NOT NULL,at INTEGER NOT NULL,rid TEXT NOT NULL,UNIQUE(company_id,rid));
CREATE INDEX IF NOT EXISTS business_events_scope ON business_events(company_id,seq);
CREATE INDEX IF NOT EXISTS business_lab_history ON business_lab_ledger(company_id,seq);
CREATE INDEX IF NOT EXISTS business_lab_cycles ON business_lab_renewals(company_id,seq);
"""


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def init(db):
    check(not db.in_transaction, "Inicialize fora de transação.")
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        check(
            list(r[0] for r in db.execute("SELECT version FROM business_schema"))
            == [1],
            "Versão comercial incompatível.",
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _day(v):
    try:
        d = date.fromisoformat(v)
        check(d.isoformat() == v, "Data inválida.")
        return d
    except (TypeError, ValueError):
        raise ValueError("Use uma data válida no formato AAAA-MM-DD.") from None


def _list(v):
    check(type(v) is list, "Seleção inválida.")
    values = [_s(i) for i in v]
    check(len(set(values)) == len(values), "Remova os itens repetidos.")
    return sorted(values)


def _servers(db, c):
    return [
        dict(x)
        for x in _rows(
            db,
            "SELECT id,name FROM portal_servers WHERE company_id=? ORDER BY name",
            (c,),
        )
    ]


def _settings(db, c):
    row = db.execute(
        "SELECT data FROM business_settings WHERE company_id=?", (c,)
    ).fetchone()
    return dict(DEFAULTS) if not row else json.loads(row[0])


def _plans(db, c):
    return {
        r["id"]: dict(json.loads(r["data"]), id=r["id"], revision=r["revision"])
        for r in _rows(db, "SELECT * FROM business_plans WHERE company_id=?", (c,))
    }


def _tree(db, c):
    rows = {}
    for r in _rows(
        db,
        "SELECT * FROM business_resellers WHERE company_id=? ORDER BY normalized",
        (c,),
    ):
        rows[r["id"]] = dict(
            json.loads(r["data"]),
            id=r["id"],
            parent_id=r["parent"] or "",
            plan_id=r["plan"] or "",
            blocked=bool(r["blocked"]),
            balance_hundredths=r["balance"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
            revision=r["revision"],
            remote_status="unlinked",
        )
    try:
        tree = Arvore(
            c,
            [
                Revenda(
                    c,
                    i,
                    r["parent_id"] or None,
                    r["blocked"],
                    frozenset(r["permissions"]),
                    frozenset(r["server_ids"]),
                )
                for i, r in rows.items()
            ],
        )
    except ValueError:
        raise ValueError(
            "Confira ciclos, superior e servidores concedidos na árvore."
        ) from None
    servers = {r["id"] for r in _servers(db, c)}
    ordered = {}
    for i in tree.bloqueios:
        r = rows[i]
        p = ordered.get(r["parent_id"])
        check(set(r["server_ids"]) <= servers, "Servidor indisponível nesta empresa.")
        check(
            set(r["permissions"]) <= set(p["permissions"] if p else PERMISSIONS),
            "As permissões devem estar concedidas ao superior.",
        )
        r.update(depth=p["depth"] + 1 if p else 1, effective_blocked=tree.bloqueios[i])
        ordered[i] = r
    return tree, ordered


def resellers(db, company_id):
    """Use dentro da transação do titular, depois de conferir licença e sessão."""
    return list(_tree(db, company_id)[1].values())


def _get(rows, i):
    check(type(i) is str and i in rows, "Registro indisponível nesta empresa.")
    return rows[i]


def _client_counts(db, c, rows, exclude=None):
    direct = {i: 0 for i in rows}
    if saas._table(db, "panel_clients"):
        for rid, sid, n in db.execute(
            """SELECT reseller_id,server_id,count(*) FROM panel_clients
               WHERE company_id=? AND reseller_id<>'' AND (? IS NULL OR id<>?)
               GROUP BY reseller_id,server_id""",
            (c, exclude, exclude),
        ):
            r = _get(rows, rid)
            check(
                sid in r["server_ids"],
                "Há clientes vinculados a um servidor fora das concessões.",
            )
            direct[rid] += n
    for i, r in reversed(list(rows.items())):
        if r["parent_id"]:
            direct[r["parent_id"]] += direct[i]
    return direct


def validate_assignment(db, company_id, reseller_id, server_id, exclude_client_id=None):
    """A conta ociosa ainda ocupa cadastro. Zero desabilita o teto local de clientes."""
    check(db.in_transaction, "Valide o vínculo dentro da transação de cadastro.")
    check(
        server_id in {s["id"] for s in _servers(db, company_id)},
        "Servidor indisponível nesta empresa.",
    )
    if reseller_id == "":
        return
    rows = _tree(db, company_id)[1]
    r = _get(rows, reseller_id)
    check(
        not r["effective_blocked"] and server_id in r["server_ids"],
        "Revenda bloqueada ou sem acesso ao servidor.",
    )
    counts = _client_counts(db, company_id, rows, exclude_client_id)
    while True:
        check(
            not r["max_clients"] or counts[r["id"]] < r["max_clients"],
            "Limite de clientes do ramo atingido.",
        )
        if not r["parent_id"]:
            return
        r = rows[r["parent_id"]]


def _read(db, c, d):
    _fields(
        d,
        (
            "q",
            "status",
            "role",
            "monthly",
            "parent_id",
            "due_from",
            "due_to",
            "mode",
            "created_from",
            "created_to",
        ),
    )
    q = _s(d.get("q", ""), 160, False).casefold()
    status = _choice(d.get("status", ""), ("", "active", "blocked"))
    role = _choice(d.get("role", ""), ("", *ROLES))
    mode = _choice(d.get("mode", ""), ("", "connection", "fixed", "plan"))
    if "monthly" in d:
        _bool(d["monthly"])
    ranges = {
        k: _day(d[k]).isoformat()
        for k in ("due_from", "due_to", "created_from", "created_to")
        if d.get(k)
    }

    def matches(r):
        if q and not any(
            q in r[k].casefold()
            for k in ("username", "name", "email", "whatsapp", "telegram")
        ):
            return False
        if (role and r["role"] != role) or (mode and r["mode"] != mode):
            return False
        if status and r["effective_blocked"] != (status == "blocked"):
            return False
        if any(k in d and d[k] != r[k] for k in ("monthly", "parent_id")):
            return False
        for prefix, day in (
            ("due", r["due_date"]),
            (
                "created",
                datetime.fromtimestamp(r["created_at"], saas.SP).date().isoformat(),
            ),
        ):
            lo, hi = ranges.get(prefix + "_from", ""), ranges.get(prefix + "_to", "")
            if (lo or hi) and (not day or day < lo or (hi and day > hi)):
                return False
        return True

    ledger = [
        dict(r)
        for r in _rows(
            db,
            """SELECT at,coalesce(origin,'') AS from_id,target AS to_id,
        amount AS amount_hundredths,debit AS debit_hundredths,origin_after AS origin_balance_hundredths,
        target_after AS target_balance_hundredths,reference,kind,rid FROM business_lab_ledger
        WHERE company_id=? ORDER BY seq DESC""",
            (c,),
        )
    ]
    renewals = [
        dict(json.loads(r["data"]), id=r["id"], at=r["at"], rid=r["rid"])
        for r in _rows(
            db,
            "SELECT * FROM business_lab_renewals WHERE company_id=? ORDER BY seq DESC",
            (c,),
        )
    ]
    events = [
        dict(r)
        for r in _rows(
            db,
            "SELECT at,action,id,actor,rid FROM business_events WHERE company_id=? ORDER BY seq DESC",
            (c,),
        )
    ]
    return dict(
        resellers=[r for r in resellers(db, c) if matches(r)],
        plans=sorted(
            _plans(db, c).values(), key=lambda p: (p["sort_order"], p["name"])
        ),
        settings=_settings(db, c),
        servers=_servers(db, c),
        ledger=ledger,
        renewals=renewals,
        events=events,
        roles=ROLES,
        permissions=PERMISSIONS,
        lab=True,
    )


def _revision(d, old):
    if "revision" in d:
        check(
            old and inteiro(d["revision"], 1) == old["revision"],
            "Cadastro alterado. Atualize a página.",
        )


def _save_plan(db, c, d):
    _fields(d, (*PLAN, "id", "revision"))
    i = _s(d.get("id", ""), 160, False)
    old = _get(_plans(db, c), i) if i else {}
    _revision(d, old)
    v = {k: d.get(k, old.get(k, default)) for k, default in PLAN.items()}
    v["name"] = _s(v["name"], 120)
    _choice(v["mode"], ("connection", "fixed"))
    _bool(v["active"])
    for k in ("minimum", "maximum", "value_cents"):
        inteiro(v[k])
    inteiro(v["sort_order"], -1000000, 1000000)
    check(
        not v["maximum"] or v["maximum"] >= v["minimum"],
        "O máximo deve alcançar o mínimo.",
    )
    i = i or _uid()
    db.execute(
        """INSERT INTO business_plans(company_id,id,data) VALUES(?,?,?)
        ON CONFLICT(company_id,id) DO UPDATE SET data=excluded.data,revision=revision+1""",
        (c, i, _json(v)),
    )
    return i


def _valid_reseller(db, c, v):
    name = unicodedata.normalize("NFC", _s(v["username"], 128))
    check(
        6 <= len(name) <= 64
        and all(ch in "._-" or unicodedata.category(ch)[0] in "LN" for ch in name),
        "Use de 6 a 64 letras, números, pontos, traços ou sublinhados no usuário.",
    )
    v["username"] = name
    for k in ("name", "whatsapp", "telegram", "parent_id", "plan_id"):
        v[k] = _s(v[k], 160, False)
    v["email"] = saas._email(v["email"]) if v["email"] else ""
    _choice(v["role"], ROLES)
    v["permissions"] = _list(v["permissions"])
    v["server_ids"] = _list(v["server_ids"])
    _bool(v["monthly"])
    _choice(v["mode"], ("fixed", "connection", "plan"))
    _choice(v["reload_mode"], ("add", "difference"))
    for k in (
        "value_cents",
        "extra_cents",
        "minimum",
        "max_clients",
        "inactivity_days",
    ):
        inteiro(v[k])
    inteiro(v["reload_credits"], 0, MAX // 100)
    inteiro(v["recurrence_days"], 1, 3650)
    if v["monthly"] or v["due_date"]:
        _day(v["due_date"])
    check(type(v["due_date"]) is str, "Data inválida.")
    check(
        type(v["due_time"]) is str
        and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", v["due_time"]),
        "Use o horário no formato HH:MM.",
    )
    if v["monthly"] and v["mode"] == "plan":
        check(
            _get(_plans(db, c), v["plan_id"])["active"],
            "Escolha um plano mensalista ativo desta empresa.",
        )
    else:
        v["plan_id"] = ""
    check(
        "credits.infinite" not in v["permissions"] or not v["reload_credits"],
        "Uma revenda ilimitada dispensa recarga mensal.",
    )
    return name.casefold()


def _movement(
    db,
    c,
    rid,
    origin,
    target,
    amount,
    debit,
    origin_after,
    target_after,
    kind,
    reference,
):
    db.execute(
        """INSERT INTO business_lab_ledger(company_id,rid,at,origin,target,amount,debit,
        origin_after,target_after,kind,reference) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            c,
            rid,
            _now(),
            origin or None,
            target,
            amount,
            debit,
            origin_after,
            target_after,
            kind,
            reference,
        ),
    )


def _save_reseller(db, c, d, rid):
    _fields(d, (*RESELLER, "id", "revision", "initial_hundredths"))
    i = _s(d.get("id", ""), 160, False)
    rows = _tree(db, c)[1]
    old = _get(rows, i) if i else {}
    _revision(d, old)
    v = {k: d.get(k, old.get(k, default)) for k, default in RESELLER.items()}
    normalized = _valid_reseller(db, c, v)
    parent = v["parent_id"]
    if parent and parent != old.get("parent_id"):
        check(
            not _get(rows, parent)["effective_blocked"],
            "O superior selecionado está bloqueado.",
        )
    now = _now()
    if old:
        check(not d.get("initial_hundredths"), "Altere o saldo somente pelo razão.")
        check(
            not old["balance_hundredths"] or "credits.infinite" not in v["permissions"],
            "O saldo existente precisa ser conciliado antes da mudança para ilimitado.",
        )
        db.execute(
            """UPDATE business_resellers SET parent=?,plan=?,normalized=?,data=?,updated_at=?,revision=revision+1
            WHERE company_id=? AND id=?""",
            (parent or None, v["plan_id"] or None, normalized, _json(v), now, c, i),
        )
    else:
        i = _uid()
        initial = inteiro(d.get("initial_hundredths", 0))
        if "credits.infinite" in v["permissions"]:
            check(
                not initial, "O saldo inicial de uma revenda ilimitada deve ser zero."
            )
        else:
            check(
                initial >= _settings(db, c)["min_create_hundredths"],
                "Saldo inicial abaixo do mínimo configurado.",
            )
        db.execute(
            """INSERT INTO business_resellers(company_id,id,parent,plan,normalized,data,balance,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                c,
                i,
                parent or None,
                v["plan_id"] or None,
                normalized,
                _json(v),
                initial,
                now,
                now,
            ),
        )
        if initial:
            _movement(db, c, rid, "", i, initial, 0, None, initial, "initial", "")
    after = _tree(db, c)[1]
    for k, n in _client_counts(db, c, after).items():
        check(
            not after[k]["max_clients"] or n <= after[k]["max_clients"],
            "A alteração excederia o limite de clientes do ramo.",
        )
    return i


def _credit(db, c, d, rid):
    _fields(d, ("from_id", "to_id", "amount_hundredths", "reference", "lab"))
    check(d.get("lab") is True, "Confirme o lançamento exclusivo de homologação.")
    tree, rows = _tree(db, c)
    src = _s(d.get("from_id", ""), 160, False)
    dst = _s(d["to_id"])
    target = _get(rows, dst)
    check(
        not target["effective_blocked"]
        and "credits.infinite" not in target["permissions"],
        "Destino bloqueado ou ilimitado.",
    )
    qty = inteiro(
        d["amount_hundredths"], max(1, _settings(db, c)["min_transfer_hundredths"])
    )
    ref = _s(d.get("reference", ""), 180, False)
    debit, after = 0, None
    if src:
        tree.autorizar(src, dst, set(PERMISSIONS))
        source = rows[src]
        debit = 0 if "credits.infinite" in source["permissions"] else qty
        after = source["balance_hundredths"] - debit
        check(after >= 0, "Saldo de homologação insuficiente.")
        db.execute(
            "UPDATE business_resellers SET balance=?,updated_at=?,revision=revision+1 WHERE company_id=? AND id=?",
            (after, _now(), c, src),
        )
    total = inteiro(target["balance_hundredths"] + qty)
    db.execute(
        "UPDATE business_resellers SET balance=?,updated_at=?,revision=revision+1 WHERE company_id=? AND id=?",
        (total, _now(), c, dst),
    )
    _movement(
        db,
        c,
        rid,
        src,
        dst,
        qty,
        debit,
        after,
        total,
        "transfer" if src else "grant",
        ref,
    )
    return dst


def _local_usage(db, c, tree, i, now):
    check(
        saas._table(db, "panel_clients"), "A base local de clientes está indisponível."
    )
    branch = set(tree.ramo(i))
    qty = 0
    for owner, connections, trial, suspended, expiry in db.execute(
        "SELECT reseller_id,connections,trial,suspended,expires_at FROM panel_clients WHERE company_id=?",
        (c,),
    ):
        if owner not in branch or trial or suspended or tree.bloqueios[owner]:
            continue
        check(
            type(expiry) is int and trial == 0 and suspended == 0,
            "Há clientes com dados locais incompletos.",
        )
        if expiry > now:
            qty = inteiro(qty + inteiro(connections))
    return qty


def _preview(db, c, d):
    i = _s(d["id"])
    tree, rows = _tree(db, c)
    r = _get(rows, i)
    check(
        r["monthly"] and not r["effective_blocked"],
        "A revenda deve ser mensalista e estar liberada.",
    )
    source = _choice(d.get("source", "manual"), ("manual", "local"))
    now = _now()
    if source == "local":
        check("connections" not in d, "Na soma local, omita as conexões digitadas.")
        connections = _local_usage(db, c, tree, i, now)
    else:
        connections = inteiro(d["connections"])
    p = None
    revision = None
    if r["mode"] == "plan":
        raw = _get(_plans(db, c), r["plan_id"])
        revision = raw["revision"]
        p = Plano(
            c,
            c,
            raw["id"],
            raw["mode"],
            raw["value_cents"],
            raw["minimum"],
            raw["maximum"],
            raw["active"],
        )
    bill = mensalidade(
        empresa=c,
        titular=c,
        habilitada=True,
        completo=True,
        conexoes=connections,
        modalidade=r["mode"],
        centavos=r["value_cents"],
        adicional=r["extra_cents"],
        minimo=r["minimum"],
        plano_id=r["plan_id"],
        plano=p,
    )
    due = proximo_vencimento(
        datetime.fromtimestamp(now, saas.SP).date(),
        _day(r["due_date"]),
        r["recurrence_days"],
    )
    balance = recarga(r["balance_hundredths"], r["reload_credits"], r["reload_mode"])
    out = dict(
        quantity=bill.quantidade,
        unit_cents=bill.unitario_centavos,
        extra_cents=bill.adicional_centavos,
        total_cents=bill.total_centavos,
        old_due_date=r["due_date"],
        new_due_date=due.isoformat(),
        old_balance_hundredths=r["balance_hundredths"],
        new_balance_hundredths=balance,
        source=source,
        connections=connections,
        lab=True,
        mode=r["mode"],
        plan_id=r["plan_id"],
        due_time=r["due_time"],
        reload_mode=r["reload_mode"],
        reload_credits=r["reload_credits"],
    )
    out["proof"] = hashlib.sha256(
        _json([c, i, r["revision"], revision, out]).encode()
    ).hexdigest()
    return out


def _renew(db, c, d, rid):
    _fields(d, ("id", "source", "connections", "proof", "lab"))
    check(d.get("lab") is True, "Confirme a renovação exclusiva de homologação.")
    result = _preview(db, c, d)
    check(
        hmac.compare_digest(result["proof"], _s(d["proof"])),
        "A prévia mudou. Confira o ciclo antes de confirmar.",
    )
    i = _s(d["id"])
    r = _one(
        db, "SELECT data FROM business_resellers WHERE company_id=? AND id=?", (c, i)
    )
    new_data = dict(json.loads(r["data"]), due_date=result["new_due_date"])
    balance = result["new_balance_hundredths"]
    db.execute(
        "UPDATE business_resellers SET data=?,balance=?,updated_at=?,revision=revision+1 WHERE company_id=? AND id=?",
        (_json(new_data), balance, _now(), c, i),
    )
    db.execute(
        "INSERT INTO business_lab_renewals(company_id,id,cycle,at,rid,data) VALUES(?,?,?,?,?,?)",
        (c, i, result["old_due_date"], _now(), rid, _json(result)),
    )
    amount = balance - result["old_balance_hundredths"]
    if amount:
        _movement(
            db,
            c,
            rid,
            "",
            i,
            amount,
            0,
            None,
            balance,
            "reload",
            result["old_due_date"],
        )
    return i


def _permissions(db, c, d, apply):
    fields = {"id", "revision", "permissions", "server_ids"}
    if apply:
        fields.add("proof")
    check(set(d) == fields, "Confira os campos de permissão.")
    tree, rows = _tree(db, c)
    i = _s(d["id"])
    old = _get(rows, i)
    _revision(d, old)
    parent = rows.get(old["parent_id"])
    limits = parent or dict(
        permissions=list(PERMISSIONS), server_ids=[s["id"] for s in _servers(db, c)]
    )
    keys = ("permissions", "server_ids")
    wanted = {k: _list(d[k]) for k in keys}
    check(
        all(set(wanted[k]) <= set(limits[k]) for k in keys),
        "O superior precisa ter as permissões e os servidores escolhidos.",
    )
    if "credits.infinite" in wanted["permissions"]:
        check(
            not old["balance_hundredths"] and not old["reload_credits"],
            "Confira saldo e recarga mensal antes de conceder créditos ilimitados.",
        )
    changes = []
    revisions = []
    for j in tree.ramo(i):
        r = rows[j]
        revisions.append([j, r["parent_id"], r["revision"], r["effective_blocked"]])
        before = {k: sorted(r[k]) for k in keys}
        after = (
            wanted
            if j == i
            else {k: sorted(set(r[k]) & set(rows[r["parent_id"]][k])) for k in keys}
        )
        if after != before:
            changes.append(
                dict(id=j, username=r["username"], before=before, after=after)
            )
            r.update(after)
    # Impede retirada de um servidor ainda vinculado, inclusive nas subrevendas.
    _client_counts(db, c, rows)
    proof = hashlib.sha256(
        _json([c, i, wanted, revisions, changes]).encode()
    ).hexdigest()
    if apply:
        check(changes, "Nenhuma alteração selecionada.")
        check(
            hmac.compare_digest(_s(d["proof"]), proof),
            "A hierarquia ou as permissões mudaram. Confira a prévia novamente.",
        )
        now = _now()
        for item in changes:
            j = item["id"]
            raw = json.loads(
                db.execute(
                    "SELECT data FROM business_resellers WHERE company_id=? AND id=?",
                    (c, j),
                ).fetchone()[0]
            )
            raw.update(item["after"])
            updated = db.execute(
                """UPDATE business_resellers SET data=?,updated_at=?,revision=revision+1
                WHERE company_id=? AND id=? AND revision=?""",
                (_json(raw), now, c, j, rows[j]["revision"]),
            )
            check(updated.rowcount == 1, "Atualize a prévia.")
        _tree(db, c)
    return dict(id=i, proof=proof, changes=changes)


def _write(db, c, action, d, rid):
    if action == "business.settings":
        _fields(d, DEFAULTS)
        v = {k: inteiro(x) for k, x in (_settings(db, c) | d).items()}
        db.execute(
            """INSERT INTO business_settings VALUES(?,?) ON CONFLICT(company_id)
            DO UPDATE SET data=excluded.data""",
            (c, _json(v)),
        )
        return c
    if action == "business.plan":
        return _save_plan(db, c, d)
    if action == "business.reseller":
        return _save_reseller(db, c, d, rid)
    if action == "business.block":
        _fields(d, ("id", "blocked", "revision"))
        i = _s(d["id"])
        _revision(d, _get(_tree(db, c)[1], i))
        db.execute(
            "UPDATE business_resellers SET blocked=?,updated_at=?,revision=revision+1 WHERE company_id=? AND id=?",
            (_bool(d["blocked"]), _now(), c, i),
        )
        return i
    if action == "business.credit":
        return _credit(db, c, d, rid)
    if action == "business.renew":
        return _renew(db, c, d, rid)
    raise ValueError("Operação comercial indisponível.")


def dispatch(db, company_id, generation, username, action, data, rid, session_check=None):
    """Identidade e geração devem vir da sessão verificada no portal. Não aceitar esses campos no corpo."""
    check(not db.in_transaction, "Inicie a operação fora de transação.")
    check(
        type(action) is str and action in ACTIONS and type(data) is dict,
        "Operação inválida.",
    )
    read = action in (
        "business.read",
        "business.preview",
        "business.permissions_preview",
    )
    try:
        db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
        c = _s(company_id)
        actor = _s(username)
        check(
            type(generation) is int
            and saas.license_state(db, c, generation)["allowed"],
            "Licença ou sessão indisponível.",
        )
        check(
            db.execute(
                "SELECT 1 FROM portal_users WHERE company_id=? AND username=?",
                (c, actor),
            ).fetchone(),
            "Acesso restrito ao titular desta empresa.",
        )
        if action == "business.read":
            result = _read(db, c, data)
        elif action == "business.permissions_preview":
            result = _permissions(db, c, data, False)
        elif action == "business.preview":
            _fields(data, ("id", "source", "connections"))
            result = _preview(db, c, data)
        else:
            request = _s(rid)
            digest = hashlib.sha256(_json([actor, action, data]).encode()).hexdigest()
            old = db.execute(
                "SELECT digest,result FROM business_receipts WHERE company_id=? AND rid=?",
                (c, request),
            ).fetchone()
            if old:
                check(
                    hmac.compare_digest(old[0], digest),
                    "Identificador já utilizado em outra operação.",
                )
                result = json.loads(old[1])
            else:
                if action == "business.permissions":
                    result = _permissions(db, c, data, True)
                    i = result["id"]
                else:
                    i = _write(db, c, action, data, request)
                    result = {"id": i}
                db.execute(
                    "INSERT INTO business_receipts VALUES(?,?,?,?)",
                    (c, request, digest, _json(result)),
                )
                db.execute(
                    "INSERT INTO business_events(company_id,actor,action,id,at,rid) VALUES(?,?,?,?,?,?)",
                    (c, actor, action, i, _now(), request),
                )
                saas._event(db, "empresa/" + c, action, i)
        if session_check is not None:
            session_check()
        else:
            check(saas.license_state(db, c, generation)["allowed"], "Licença indisponível.")
        db.commit()
        return result
    except BaseException as exc:
        db.rollback()
        if isinstance(exc, sqlite3.IntegrityError):
            raise ValueError(
                "Verifique vínculo, nome de usuário, referência ou ciclo já registrado."
            ) from None
        if isinstance(exc, PermissionError):
            raise ValueError(
                "A origem não pode transferir créditos para este destino."
            ) from None
        if isinstance(exc, (KeyError, TypeError, OverflowError, UnicodeError)):
            raise ValueError("Confira os campos da operação comercial.") from None
        raise
