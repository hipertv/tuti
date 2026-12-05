"""Carteira comercial do titular. Não despacha operações nem infere estado remoto."""

import calendar
import datetime as dt
import hmac
import json
import re
import secrets
import sqlite3
import string
import time
import uuid

from . import auth, saas, xui_renewal_dates

ACTIONS = {
    "clients.read",
    "clients.plan",
    "clients.save",
    "clients.suspend",
    "clients.renew",
    "clients.renew_preview",
    "clients.prices",
    "clients.price",
    "clients.renewals",
    "clients.suggest",
    "clients.rules",
}
DEFAULTS = {"format": "mixed", "length": 12, "blocked": []}


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS panel_plans(company_id TEXT NOT NULL REFERENCES saas_companies(id),id TEXT NOT NULL,name TEXT NOT NULL,server_id TEXT NOT NULL,price_cents INTEGER NOT NULL,connections INTEGER NOT NULL,amount INTEGER NOT NULL,unit TEXT NOT NULL,trial INTEGER NOT NULL,adult INTEGER NOT NULL,active INTEGER NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(company_id,id),UNIQUE(company_id,server_id,name));
    CREATE TABLE IF NOT EXISTS panel_clients(company_id TEXT NOT NULL REFERENCES saas_companies(id),id TEXT NOT NULL,reseller_id TEXT NOT NULL,plan_id TEXT NOT NULL,server_id TEXT NOT NULL,username TEXT COLLATE NOCASE NOT NULL,name TEXT NOT NULL,email TEXT NOT NULL,whatsapp TEXT NOT NULL,telegram TEXT NOT NULL,notes TEXT NOT NULL,expires_at INTEGER NOT NULL,created_at INTEGER NOT NULL,suspended INTEGER NOT NULL,trial INTEGER NOT NULL,connections INTEGER NOT NULL,price_cents INTEGER NOT NULL,box BLOB NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(company_id,id),UNIQUE(company_id,server_id,username),FOREIGN KEY(company_id,plan_id) REFERENCES panel_plans(company_id,id));
    CREATE INDEX IF NOT EXISTS panel_expiry ON panel_clients(company_id,expires_at);
    CREATE INDEX IF NOT EXISTS panel_page ON panel_clients(company_id,created_at DESC,id);
    CREATE INDEX IF NOT EXISTS panel_owner ON panel_clients(company_id,reseller_id);
    CREATE TABLE IF NOT EXISTS panel_rules(company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS panel_journal(seq INTEGER PRIMARY KEY,company_id TEXT NOT NULL,object_id TEXT NOT NULL,operation TEXT NOT NULL,at INTEGER NOT NULL,old_expiry INTEGER,new_expiry INTEGER,price_cents INTEGER);
    CREATE INDEX IF NOT EXISTS panel_events ON panel_journal(company_id,seq DESC);
    """)


def check(ok, msg="Confira os dados da carteira."):
    if not ok:
        raise ValueError(msg)


def integer(v, lo, hi):
    check(type(v) == int and lo <= v <= hi)
    return v


def flag(v):
    check(type(v) == bool)
    return int(v)


def get(db, t, cid, ident):
    assert t in ("panel_plans", "panel_clients")
    r = db.execute(
        "SELECT * FROM " + t + " WHERE company_id=? AND id=?", (cid, ident)
    ).fetchone()
    check(r, "Registro indisponível para esta empresa.")
    return dict(r)


def guard(old, d):
    if old:
        check(
            type(d.get("revision")) is int and old["revision"] == d.get("revision"),
            "Registro alterado. Atualize a lista antes de salvar.",
        )


def advance(base, plan):
    instant = dt.datetime.fromtimestamp(base, saas.SP)
    n = plan["amount"]
    if plan["unit"] in ("months", "years"):
        if plan["unit"] == "years":
            n *= 12
        years, m = divmod(instant.month - 1 + n, 12)
        y = instant.year + years
        result = instant.replace(
            year=y, month=m + 1, day=min(instant.day, calendar.monthrange(y, m + 1)[1])
        )
    else:
        result = instant + dt.timedelta(**{plan["unit"]: n})
    return integer(int(result.timestamp()), 1, 4102444799)


def rules(db, cid):
    row = db.execute(
        "SELECT data FROM panel_rules WHERE company_id=?", (cid,)
    ).fetchone()
    return json.loads(row[0]) if row else dict(DEFAULTS)


def settings(d):
    saas._fields(d, ("format", "length", "blocked"))
    check(d["format"] in ("letters", "numbers", "mixed"))
    integer(d["length"], 4, 128)
    check(type(d["blocked"]) == list and len(d["blocked"]) <= 80)
    return dict(d, blocked=sorted(set(saas._s(x, 48).lower() for x in d["blocked"])))


def server(db, cid, ident):
    check(
        db.execute(
            "SELECT 1 FROM portal_servers WHERE company_id=? AND id=?", (cid, ident)
        ).fetchone(),
        "Selecione um servidor da empresa.",
    )


def suggest(db, cid, d):
    saas._fields(d, ("format", "length", "server_id"))
    server(db, cid, d["server_id"])
    cfg = settings(
        dict(format=d["format"], length=d["length"], blocked=rules(db, cid)["blocked"])
    )
    chars = {
        "numbers": string.digits,
        "letters": string.ascii_letters,
        "mixed": string.ascii_letters + string.digits,
    }[cfg["format"]]
    for _ in range(256):
        u = "".join(secrets.choice(chars) for i in range(cfg["length"]))
        if cfg["format"] == "mixed" and (u.isdigit() or u.isalpha()):
            continue
        if any(x in u.lower() for x in cfg["blocked"]):
            continue
        if not db.execute(
            "SELECT 1 FROM panel_clients WHERE company_id=? AND server_id=? AND username=?",
            (cid, d["server_id"], u),
        ).fetchone():
            return {"username": u}
    raise ValueError("Formato ou sequências impedem gerar um nome livre.")


def blocked_set(db, cid):
    from . import business

    return {r["id"] for r in business.resellers(db, cid) if r["effective_blocked"]}


# O conjunto de bloqueios pertence somente à empresa da consulta corrente.
STATUS_SQL = """CASE WHEN suspended=1 OR panel_blocked(reseller_id) THEN 'suspended'
 WHEN expires_at<=:now THEN 'expired' WHEN trial=1 THEN 'trial' ELSE 'active' END"""


def metrics(db, cid):
    now = int(time.time())
    today = dt.datetime.fromtimestamp(now, saas.SP).date()
    days = {(today - dt.timedelta(days=i)).isoformat(): 0 for i in reversed(range(30))}
    m = dict(
        total=0,
        active=0,
        expired=0,
        suspended=0,
        trial=0,
        due_7d=0,
        new_30d=0,
        connections=0,
    )
    blocked = blocked_set(db, cid)
    db.create_function("panel_blocked", 1, blocked.__contains__, deterministic=True)
    params = dict(cid=cid, now=now, soon=now + 604800)
    for status, n, connections, soon in db.execute(
        f"""SELECT {STATUS_SQL} AS state,count(*),sum(connections),sum(expires_at<=:soon)
            FROM panel_clients WHERE company_id=:cid GROUP BY state""",
        params,
    ):
        m[status] = n
        m["total"] += n
        if status in ("active", "trial"):
            m["connections"] += connections
            m["due_7d"] += soon
    # Filtrar antes de converter para o dia civil local. O fuso vem da base IANA.
    midnight = dt.datetime.combine(today - dt.timedelta(days=29), dt.time(), saas.SP)
    db.create_function(
        "panel_day",
        1,
        lambda t: dt.datetime.fromtimestamp(t, saas.SP).date().isoformat(),
        deterministic=True,
    )
    for day, n in db.execute(
        """SELECT panel_day(created_at),count(*) FROM panel_clients
        WHERE company_id=? AND created_at>=? AND created_at<=? GROUP BY 1""",
        (cid, int(midnight.timestamp()), now),
    ):
        days[day] = n
        m["new_30d"] += n
    return dict(m, by_day=[dict(day=k, count=v) for k, v in days.items()])


def _branches(tree, root, scope):
    """Cada responsável pertence ao primeiro filho do ramo, exceto a origem."""
    check(scope in ("direct", "branch", "descendants"), "Confira o alcance do ramo.")
    check(
        type(root) is str and (not root or root in tree),
        "Responsável indisponível nesta empresa.",
    )
    group = {root: root}
    # business.resellers entrega cada superior antes dos seus filhos.
    if scope != "direct":
        for ident, row in tree.items():
            parent = row["parent_id"]
            if parent in group:
                group[ident] = ident if parent == root else group[parent]
    if scope == "descendants":
        del group[root]
    return group


def _branch_report(db, clause, params, tree, root, scope, group):
    def label(i):
        return tree[i]["username"] if i else "Titular"

    buckets = {
        i: dict(
            id=i,
            label=label(i),
            own=i == root,
            count=0,
            active=0,
            trial=0,
            expired=0,
            suspended=0,
            connections=0,
            price=0,
            due_7d=0,
        )
        for i in dict.fromkeys(group.values())
    }
    # Somente agregados deixam a transação. Nenhuma página de clientes é necessária.
    query = (
        f"""SELECT reseller_id,{STATUS_SQL} AS state,count(*),sum(connections),
                sum(price_cents),sum(expires_at<=:soon)"""
        + clause
        + " GROUP BY reseller_id,state"
    )
    for rid, state, count, connections, price, soon in db.execute(
        query, dict(params, soon=params["now"] + 604800)
    ):
        bucket = buckets[group[rid]]
        bucket["count"] += count
        bucket[state] += count
        bucket["price"] += price
        if state in ("active", "trial"):
            bucket["connections"] += connections
            bucket["due_7d"] += soon
    return dict(
        checked=params["now"],
        plans=[
            dict(row)
            for row in db.execute(
                "SELECT id,name,server_id,revision FROM panel_plans WHERE company_id=:cid ORDER BY name",
                params,
            )
        ],
        root=root,
        label=label(root),
        scope=scope,
        parent=tree[root]["parent_id"] if root else None,
        branches=sorted(
            buckets.values(),
            key=lambda b: (-b["count"], b["label"].casefold(), b["id"]),
        ),
    )


def _client_history(db, cid, d):
    saas._fields(d, ("journal_for", "page", "until_seq"))
    ident = d["journal_for"]
    check(
        type(ident) is str
        and db.execute(
            "SELECT 1 FROM panel_clients WHERE company_id=? AND id=?", (cid, ident)
        ).fetchone(),
        "Cadastro indisponível nesta empresa.",
    )
    page = integer(d.get("page", 1), 1, 10000000)
    limit = integer(d.get("until_seq", 2**53 - 1), 0, 2**53 - 1)
    clause = " FROM panel_journal WHERE company_id=? AND object_id=? AND seq<=?"
    total, anchor = db.execute(
        "SELECT count(*),coalesce(max(seq),0)" + clause, (cid, ident, limit)
    ).fetchone()
    items = [
        dict(r)
        for r in db.execute(
            "SELECT object_id,operation,at,old_expiry,new_expiry,price_cents"
            + clause
            + " ORDER BY seq DESC LIMIT 25 OFFSET ?",
            (cid, ident, anchor, (page - 1) * 25),
        )
    ]
    return dict(history=items, page=page, total=total, until_seq=anchor)


def listing(db, cid, d):
    if "journal_for" in d:
        return _client_history(db, cid, d)
    saas._fields(
        d,
        (
            "q",
            "status",
            "server_id",
            "plan_id",
            "reseller_id",
            "scope",
            "branch_report",
            "expires_from",
            "expires_to",
            "created_from",
            "created_to",
            "connections",
            "page",
            "trial",
        ),
    )
    q = saas._s(d.get("q", ""), 128, False).casefold()
    page = integer(d.get("page", 1), 1, 10000000)
    now = int(time.time())
    if type(d.get("trial")) is bool:
        d = dict(d, trial=int(d["trial"]))
    from . import business

    tree = {r["id"]: r for r in business.resellers(db, cid)}
    blocked = {i for i, r in tree.items() if r["effective_blocked"]}
    db.create_function("panel_blocked", 1, blocked.__contains__, deterministic=True)
    where = ["company_id=:cid"]
    params = dict(cid=cid, now=now, offset=(page - 1) * 25)
    report = d.get("branch_report", False)
    check(type(report) is bool)
    scope = d.get("scope", "direct" if "reseller_id" in d else "branch")
    root = d.get("reseller_id", "")
    if report or "scope" in d or "reseller_id" in d:
        group = _branches(tree, root, scope)
        if scope == "direct":
            where.append("reseller_id=:root")
            params["root"] = root
        else:
            db.create_function(
                "panel_in_branch", 1, group.__contains__, deterministic=True
            )
            where.append("panel_in_branch(reseller_id)")
    if q:
        db.create_function("panel_fold", 1, str.casefold, deterministic=True)
        where.append(
            "("
            + " OR ".join(
                f"instr(panel_fold({k}),:q)>0"
                for k in ("name", "username", "email", "whatsapp")
            )
            + ")"
        )
        params["q"] = q
    if d.get("status"):
        check(d["status"] in ("active", "trial", "expired", "suspended"))
        where.append("(" + STATUS_SQL + ")=:status")
        params["status"] = d["status"]
    for k in ("server_id", "plan_id", "connections", "trial"):
        if k not in d or d[k] in (None, ""):
            continue
        value = d[k]
        if k in ("connections", "trial"):
            check(
                type(value) in (int, str)
                and str(value).isascii()
                and str(value).isdigit()
            )
            value = integer(int(value), 0, 1 if k == "trial" else 100000)
        else:
            check(type(value) is str)
        where.append(k + "=:" + k)
        params[k] = value
    for k in ("created", "expires"):
        for suffix, op in (("_from", ">="), ("_to", "<=")):
            field = k + suffix
            if field in d:
                where.append(k + "_at" + op + ":" + field)
                params[field] = integer(d[field], -62135596800, 253402300799)
        if k + "_from" in params and k + "_to" in params:
            check(
                params[k + "_from"] <= params[k + "_to"],
                "Confira o intervalo de datas.",
            )
    clause = " FROM panel_clients WHERE " + " AND ".join(where)
    if report:
        check("page" not in d, "O resumo de ramos reúne todas as páginas.")
        return _branch_report(db, clause, params, tree, root, scope, group)
    total = db.execute("SELECT count(*)" + clause, params).fetchone()[0]
    columns = "id,reseller_id,plan_id,server_id,username,name,email,whatsapp,telegram,notes,expires_at,created_at,suspended,trial,connections,price_cents,revision"
    items = [
        dict(r, inherited=r["reseller_id"] in blocked, remote="unlinked")
        for r in db.execute(
            "SELECT "
            + columns
            + ","
            + STATUS_SQL
            + " AS status"
            + clause
            + " ORDER BY created_at DESC,id LIMIT 25 OFFSET :offset",
            params,
        )
    ]
    plans = [
        dict(x)
        for x in db.execute(
            "SELECT * FROM panel_plans WHERE company_id=? ORDER BY name", (cid,)
        )
    ]
    history = [
        dict(x)
        for x in db.execute(
            "SELECT object_id,operation,at,old_expiry,new_expiry,price_cents FROM panel_journal WHERE company_id=? ORDER BY seq DESC LIMIT 100",
            (cid,),
        )
    ]
    return dict(
        items=items,
        total=total,
        page=page,
        plans=plans,
        rules=rules(db, cid),
        history=history,
    )


def list_prices(db,cid,d):
    saas._fields(d,("q","server_id","page"))
    q=saas._s(d.get("q",""),128,False).casefold();sid=saas._s(d.get("server_id",""),128,False)
    page=integer(d.get("page",1),1,1000000)
    db.create_function("price_fold",1,lambda x:(x or "").casefold(),deterministic=True)
    params=dict(cid=cid,q=q,sid=sid)
    clause=" FROM panel_plans p LEFT JOIN portal_servers s ON s.company_id=p.company_id AND s.id=p.server_id WHERE p.company_id=:cid AND p.trial=0"
    if sid: clause+=" AND p.server_id=:sid"
    if q: clause+=" AND (instr(price_fold(p.name),:q)>0 OR instr(price_fold(s.name),:q)>0)"
    total=db.execute("SELECT count(*)"+clause,params).fetchone()[0];page=min(page,max(1,(total+24)//25));params["offset"]=(page-1)*25
    return dict(items=[dict(r) for r in db.execute("SELECT p.id,p.name,p.server_id,p.price_cents,p.connections,p.amount,p.unit,p.active,p.revision,s.name AS server_name"+clause+" ORDER BY p.name COLLATE NOCASE,p.id LIMIT 25 OFFSET :offset",params)],total=total,page=page)


def save_price(db,cid,d):
    saas._fields(d,("id","revision","price_cents"))
    ident=saas._s(d["id"],128);old=get(db,"panel_plans",cid,ident);guard(old,d)
    check(not old["trial"],"Plano de teste não possui preço comercial editável.");server(db,cid,old["server_id"])
    price=integer(d["price_cents"],0,9999999999)
    check(db.execute("UPDATE panel_plans SET price_cents=?,revision=revision+1 WHERE company_id=? AND id=? AND revision=? AND trial=0",(price,cid,ident,old["revision"])).rowcount==1,"Registro alterado.")
    return ident


RENEWAL_CONTEXT_SQL="""CREATE TABLE IF NOT EXISTS panel_renewal_context(seq INTEGER PRIMARY KEY REFERENCES panel_journal(seq),company_id TEXT NOT NULL,username TEXT NOT NULL,reseller_id TEXT NOT NULL,reseller_name TEXT NOT NULL,server_name TEXT NOT NULL,plan_id TEXT NOT NULL,plan_name TEXT NOT NULL)"""


def _renewal_context(db,cid,seq,client):
    db.execute(RENEWAL_CONTEXT_SQL)
    plan=get(db,"panel_plans",cid,client["plan_id"])
    srv=db.execute("SELECT name FROM portal_servers WHERE company_id=? AND id=?",(cid,client["server_id"])).fetchone()
    reseller=db.execute("SELECT data FROM business_resellers WHERE company_id=? AND id=?",(cid,client["reseller_id"])).fetchone()
    label=json.loads(reseller[0])["username"] if reseller else ("Titular" if not client["reseller_id"] else "Revenda não identificada")
    db.execute("INSERT INTO panel_renewal_context VALUES(?,?,?,?,?,?,?,?)",(seq,cid,client["username"],client["reseller_id"],label,srv[0] if srv else "",plan["id"],plan["name"]))


def renewal_report(db,cid,d):
    saas._fields(d,("q","period","date_from","date_to","reseller_id","plan_id","page","until_seq","export"))
    q=saas._s(d.get("q",""),160,False).casefold();period=saas._choice(d.get("period","30"),("7","30","90","365","all"))
    page=integer(d.get("page",1),1,1000000);anchor=integer(d.get("until_seq",2**53-1),0,2**53-1);export=saas._bool(d.get("export",False))
    reseller=saas._s(d.get("reseller_id",""),160,False);plan=saas._s(d.get("plan_id",""),160,False)
    now=int(time.time());today=dt.datetime.fromtimestamp(now,saas.SP).date()
    def ts(v):return int(dt.datetime.combine(v,dt.time.min,saas.SP).timestamp())
    dates={}
    for k in ("date_from","date_to"):
        if k in d and d[k]!="":
            v=d[k];check(type(v) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",v));dates[k]=dt.date.fromisoformat(v);check(1900<=dates[k].year<=2100)
    start,end=dates.get("date_from"),dates.get("date_to");check(start is None or end is None or start<=end,"Intervalo de datas invertido.")
    if not dates and period!="all":start=today-dt.timedelta(days=int(period)-1)
    db.create_function("report_fold",1,lambda x:(x or "").casefold(),deterministic=True)
    db.create_function("report_day",1,lambda x:dt.datetime.fromtimestamp(x,saas.SP).date().isoformat(),deterministic=True)
    db.create_function("panel_blocked",1,blocked_set(db,cid).__contains__,deterministic=True)
    anchor=db.execute("SELECT coalesce(max(seq),0) FROM panel_journal WHERE company_id=? AND operation='clients.renew' AND seq<=? AND at<=?",(cid,anchor,now)).fetchone()[0]
    snapshot="panel_renewal_context" if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='panel_renewal_context'").fetchone() else "(SELECT NULL seq,NULL company_id,NULL username,NULL reseller_id,NULL reseller_name,NULL server_name,NULL plan_id,NULL plan_name WHERE 0)"
    base=f"""WITH history AS (SELECT j.seq,j.object_id,j.at,j.old_expiry,j.new_expiry,j.price_cents,coalesce(s.username,c.username,'') AS username,coalesce(s.reseller_id,c.reseller_id) AS reseller_id,coalesce(s.reseller_name,CASE WHEN c.reseller_id='' THEN 'Titular' ELSE json_extract(r.data,'$.username') END,'') AS reseller_name,coalesce(s.server_name,v.name,'') AS server_name,coalesce(s.plan_id,c.plan_id,'') AS plan_id,coalesce(s.plan_name,p.name,'') AS plan_name,CASE WHEN s.seq IS NULL THEN 'current' ELSE 'snapshot' END AS context FROM panel_journal j LEFT JOIN {snapshot} s ON s.seq=j.seq AND s.company_id=j.company_id LEFT JOIN panel_clients c ON c.company_id=j.company_id AND c.id=j.object_id LEFT JOIN business_resellers r ON r.company_id=c.company_id AND r.id=c.reseller_id LEFT JOIN portal_servers v ON v.company_id=c.company_id AND v.id=c.server_id LEFT JOIN panel_plans p ON p.company_id=c.company_id AND p.id=c.plan_id WHERE j.company_id=:cid AND j.operation='clients.renew' AND j.seq<=:anchor AND j.at<=:now) """
    args=dict(cid=cid,anchor=anchor,now=now,last30=ts(today-dt.timedelta(days=29)));common=" FROM history WHERE 1=1"
    for field,value in (("reseller_id",reseller),("plan_id",plan)):
        if value: common+=" AND "+field+"=:"+field;args[field]=value
    if q: common+=" AND ("+" OR ".join("instr(report_fold("+col+"),:q)>0" for col in ("username","reseller_name","server_name","plan_name"))+")";args["q"]=q
    selected=common
    if start: selected+=" AND at>=:start";args["start"]=ts(start)
    if end: selected+=" AND at<:end";args["end"]=ts(end+dt.timedelta(days=1))
    total,amount,legacy=db.execute(base+"SELECT count(*),coalesce(sum(price_cents),0),coalesce(sum(context='current'),0)"+selected,args).fetchone()
    integer(amount,0,2**53-1)
    if export:check(total<=1000,"Exportação limitada a 1.000 registros.")
    page=1 if export else min(page,max(1,(total+24)//25));args.update(limit=1000 if export else 25,offset=0 if export else (page-1)*25)
    items=[dict(r) for r in db.execute(base+"SELECT *"+selected+" ORDER BY at DESC,seq DESC LIMIT :limit OFFSET :offset",args)]
    def series(key,where,params,prefix=base):
        rows=[dict(r) for r in db.execute(prefix+"SELECT "+key+" AS day,count(*) AS count,coalesce(sum(price_cents),0) AS cents"+where+" GROUP BY 1 ORDER BY 1",params)]
        for r in rows:integer(r["cents"],0,2**53-1)
        return rows
    daily=series("report_day(at)",common+" AND at>=:last30",args);monthly=series("substr(report_day(at),1,7)",selected,args)
    fargs=dict(cid=cid,now=now,end=ts(today+dt.timedelta(days=30)));where=" FROM panel_clients WHERE company_id=:cid AND trial=0 AND suspended=0 AND NOT panel_blocked(reseller_id) AND expires_at>:now AND expires_at<:end"
    for field,value in (("reseller_id",reseller),("plan_id",plan)):
        if value: where+=" AND "+field+"=:"+field;fargs[field]=value
    forecast=series("report_day(expires_at)",where,fargs,"")
    plans=[dict(r) for r in db.execute("SELECT id,name FROM panel_plans WHERE company_id=? ORDER BY name,id",(cid,))]
    return dict(items=items,total=total,page=page,until_seq=anchor,amount_cents=amount,legacy_count=legacy,last30_cents=integer(sum(r["cents"] for r in daily),0,2**53-1),forecast_cents=integer(sum(r["cents"] for r in forecast),0,2**53-1),daily=daily,monthly=monthly,forecast=forecast,plans=plans,checked=now)


def save_plan(db, cid, d):
    saas._fields(
        d,
        (
            "id",
            "revision",
            "name",
            "server_id",
            "price_cents",
            "connections",
            "amount",
            "unit",
            "trial",
            "adult",
            "active",
        ),
    )
    old = get(db, "panel_plans", cid, d["id"]) if d.get("id") else None
    guard(old, d)
    ident = d.get("id") or uuid.uuid4().hex
    server(db, cid, d["server_id"])
    check(
        not old or old["server_id"] == d["server_id"],
        "Crie outro plano para mudar o servidor.",
    )
    check(d["unit"] in ("minutes", "hours", "days", "months", "years"))
    amount = integer(
        d["amount"], 1, {"months": 120, "years": 10}.get(d["unit"], 525600)
    )
    try:
        advance(int(time.time()), d)
    except (ValueError, OverflowError):
        raise ValueError("A duração ultrapassa a validade máxima de 2099.") from None
    db.execute(
        """INSERT INTO panel_plans VALUES(?,?,?,?,?,?,?,?,?,?,?,1)
        ON CONFLICT(company_id,id) DO UPDATE SET name=excluded.name,price_cents=excluded.price_cents,connections=excluded.connections,amount=excluded.amount,unit=excluded.unit,trial=excluded.trial,adult=excluded.adult,active=excluded.active,revision=panel_plans.revision+1""",
        (
            cid,
            ident,
            saas._s(d["name"], 120),
            d["server_id"],
            integer(d["price_cents"], 0, 9999999999),
            integer(d["connections"], 1, 100000),
            amount,
            d["unit"],
            flag(d["trial"]),
            flag(d["adult"]),
            flag(d["active"]),
        ),
    )
    return ident


def renewal_inputs(db, cid, d):
    """Mesmas verificações de escopo para leitura e confirmação, na transação do chamador."""
    from . import business

    old = db.execute(
        "SELECT id,revision,reseller_id,server_id,expires_at,suspended,trial "
        "FROM panel_clients WHERE company_id=? AND id=?",
        (cid, d["id"]),
    ).fetchone()
    check(old, "Registro indisponível para esta empresa.")
    guard(old, d)
    plan = get(db, "panel_plans", cid, d["plan_id"])
    check(
        type(d.get("plan_revision")) is int and d["plan_revision"] == plan["revision"],
        "Plano alterado. Atualize a lista antes de renovar.",
    )
    check(plan["active"], "Plano inativo.")
    check(old["server_id"] == plan["server_id"], "O plano pertence a outro servidor.")
    server(db, cid, old["server_id"])
    check(not old["suspended"], "Cliente suspenso na carteira.")
    check(old["trial"] or not plan["trial"], "Um cliente pago exige plano sem teste.")
    if old["reseller_id"]:
        business.validate_assignment(
            db, cid, old["reseller_id"], old["server_id"], old["id"]
        )
    return old, plan


def renewal_preview(db, cid, d):
    """Compara regras com uma única referência, sem inferir o contrato remoto."""
    saas._fields(d, ("id", "revision", "plan_id", "plan_revision"))
    old, plan = renewal_inputs(db, cid, d)
    now = int(time.time())
    previous = old["expires_at"]
    base = max(previous, now)
    converting = bool(old["trial"] and not plan["trial"])
    try:
        local = advance(base, plan)
    except (OverflowError, ValueError):
        local = None
    reason = None
    engine = None
    try:
        calculated = xui_renewal_dates.calculate_renewal(
            current_expiry=previous,
            now=now,
            duration_value=plan["amount"],
            duration_unit=plan["unit"],
            timezone_name=saas.SP.key,
            converting_trial=converting,
        )
        engine = {
            "base": calculated["baseExpiry"],
            "expires_at": calculated["expectedExpiry"],
            "strategy": calculated["strategy"],
        }
    except xui_renewal_dates.RenewalDateError as exc:
        reason = {
            "INVALID_DURATION": "A duração fica fora dos limites do motor de datas. Ele admite até 525.600 minutos, 8.760 horas, 366 dias, 12 meses ou 1 ano, conforme a unidade escolhida.",
            "CONVERSION_WOULD_SHORTEN_ACCESS": "A conversão começaria agora e reduziria o acesso vigente. O motor recusa esse encurtamento.",
            "NONEXISTENT_LOCAL_TIME": "A hora de destino não existe nesse dia no fuso selecionado.",
            "INVALID_TARGET_YEAR": "O ano de destino excede os limites do motor.",
            "INVALID_EXPIRY": "Uma das datas fica fora do intervalo do motor.",
            "INVALID_NEW_EXPIRY": "O vencimento não avançaria em relação à base.",
            "INVALID_TIMEZONE": "O fuso de comparação está indisponível.",
        }.get(str(exc), "O motor não pôde calcular esse prazo.")
    return {
        "as_of": now,
        "timezone": saas.SP.key,
        "previous": previous,
        "converting_trial": converting,
        "local": {"base": base, "expires_at": local},
        "engine": engine,
        "engine_reason": reason,
        "difference_seconds": engine["expires_at"] - local
        if engine is not None and local is not None
        else None,
    }


def write(db, key, cid, license, action, d):
    from . import business

    now = int(time.time())
    if action == "clients.rules":
        db.execute(
            "INSERT INTO panel_rules VALUES(?,?) ON CONFLICT(company_id) DO UPDATE SET data=excluded.data",
            (cid, json.dumps(settings(d))),
        )
        return cid
    if action == "clients.plan":
        return save_plan(db, cid, d)
    if action == "clients.price":
        return save_price(db,cid,d)
    if action == "clients.renew":
        saas._fields(d, ("id", "revision", "plan_id", "plan_revision", "confirm"))
        check(d["confirm"] is True)
        old, plan = renewal_inputs(db, cid, d)
        expires = advance(max(now, old["expires_at"]), plan)
        db.execute(
            "UPDATE panel_clients SET plan_id=?,price_cents=?,connections=?,trial=?,expires_at=?,revision=revision+1 WHERE company_id=? AND id=?",
            (
                plan["id"],
                plan["price_cents"],
                plan["connections"],
                plan["trial"],
                expires,
                cid,
                old["id"],
            ),
        )
        return old["id"]
    old = get(db, "panel_clients", cid, d["id"]) if d.get("id") else None
    guard(old, d)
    ident = d.get("id") or uuid.uuid4().hex
    if action == "clients.suspend":
        saas._fields(d, ("id", "revision", "suspended"))
        check(old)
        db.execute(
            "UPDATE panel_clients SET suspended=?,revision=revision+1 WHERE company_id=? AND id=?",
            (flag(d["suspended"]), cid, ident),
        )
        return ident
    plan = get(db, "panel_plans", cid, d["plan_id"])
    sid = plan["server_id"]
    check(plan["active"], "Plano inativo.")
    server(db, cid, sid)
    check(type(d.get("plan_revision")) is int, "Confira a versão do plano.")
    check(
        not old or old["trial"] or not plan["trial"],
        "Um cliente pago exige plano sem teste.",
    )

    saas._fields(
        d,
        (
            "id",
            "revision",
            "plan_id",
            "plan_revision",
            "reseller_id",
            "username",
            "password",
            "name",
            "email",
            "whatsapp",
            "telegram",
            "notes",
            "expires_at",
            "price_cents",
        ),
    )
    check(d["plan_revision"] == plan["revision"], "Plano alterado. Atualize a lista.")
    check(
        not old or old["server_id"] == sid,
        "A migração de servidor exige conferência separada.",
    )
    if old:
        # Uma edição parcial não transfere o cliente nem recalcula preço ou vencimento.
        preserved = (
            "reseller_id",
            "username",
            "name",
            "email",
            "whatsapp",
            "telegram",
            "notes",
            "expires_at",
            "price_cents",
        )
        d = {k: old[k] for k in preserved} | d
    owner = saas._s(d.get("reseller_id", ""), 160, False)
    if owner:
        business.validate_assignment(db, cid, owner, sid, ident if old else None)
    if not old and license["client_limit"] is not None:
        check(
            db.execute(
                "SELECT count(*) FROM panel_clients WHERE company_id=?", (cid,)
            ).fetchone()[0]
            < license["client_limit"],
            "Limite de clientes da licença atingido.",
        )
    user = saas._s(d["username"], 128)
    check(re.fullmatch("[A-Za-z0-9_.-]{4,128}", user), "Usuário local inválido.")
    check(
        not any(x in user.lower() for x in rules(db, cid)["blocked"]),
        "O usuário contém uma sequência bloqueada.",
    )
    pw = d.get("password", "")
    check(type(pw) is str)
    if pw:
        check(
            isinstance(pw, str)
            and 12 <= len(pw) <= 128
            and pw.casefold() != user.casefold()
            and pw.isprintable(),
            "Use uma senha independente de 12 a 128 caracteres.",
        )
        box = auth.seal(key, pw.encode(), "client:" + cid + ":" + ident)
    else:
        check(old, "Informe uma senha.")
        box = old["box"]
    email = saas._email(d["email"]) if d.get("email") else ""
    expires = (
        integer(d["expires_at"], 1, 4102444799)
        if d.get("expires_at") is not None
        else advance(now, plan)
    )
    price = (
        integer(d["price_cents"], 0, 9999999999)
        if d.get("price_cents") is not None
        else plan["price_cents"]
    )
    contacts = [
        saas._s(d.get(k, ""), n, False, k == "notes")
        for k, n in [("name", 120), ("whatsapp", 32), ("telegram", 80), ("notes", 2000)]
    ]
    db.execute(
        """INSERT INTO panel_clients VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(company_id,id) DO UPDATE SET reseller_id=excluded.reseller_id,plan_id=excluded.plan_id,username=excluded.username,name=excluded.name,email=excluded.email,whatsapp=excluded.whatsapp,telegram=excluded.telegram,notes=excluded.notes,expires_at=excluded.expires_at,trial=excluded.trial,connections=excluded.connections,price_cents=excluded.price_cents,box=excluded.box,revision=excluded.revision""",
        (
            cid,
            ident,
            owner,
            plan["id"],
            sid,
            user,
            contacts[0],
            email,
            *contacts[1:],
            expires,
            old["created_at"] if old else now,
            old["suspended"] if old else 0,
            plan["trial"],
            plan["connections"],
            price,
            box,
            old["revision"] + 1 if old else 1,
        ),
    )
    return ident


def dispatch(db, key, cid, generation, username, action, d, rid, session_check=None):
    check(type(action) is str and action in ACTIONS and type(d) is dict)
    check(type(generation) is int, "Sessão indisponível.")
    db.execute(
        "BEGIN IMMEDIATE"
        if action not in ("clients.read", "clients.suggest", "clients.renew_preview", "clients.prices", "clients.renewals")
        else "BEGIN"
    )
    try:
        state = saas.license_state(db, cid, generation)
        check(
            state["allowed"]
            and db.execute(
                "SELECT 1 FROM portal_users WHERE company_id=? AND username=?",
                (cid, username),
            ).fetchone(),
            "Acesso indisponível.",
        )
        if action == "clients.read":
            result = listing(db, cid, d)
        elif action == "clients.prices":
            result=list_prices(db,cid,d)
        elif action == "clients.renewals":
            result=renewal_report(db,cid,d)
        elif action == "clients.renew_preview":
            result = renewal_preview(db, cid, d)
        elif action == "clients.suggest":
            result = suggest(db, cid, d)
        else:
            check(str(uuid.UUID(rid)) == rid)
            fp = hmac.digest(
                key,
                ("clients:" + action + json.dumps(d, sort_keys=True)).encode(),
                "sha256",
            ).hex()
            prev = db.execute(
                "SELECT fp,result FROM portal_ops WHERE company_id=? AND rid=?",
                (cid, rid),
            ).fetchone()
            if prev:
                check(
                    hmac.compare_digest(prev[0], fp),
                    "Identificador já utilizado com outros dados.",
                )
                result = json.loads(prev[1])
            else:
                before = (
                    get(db, "panel_clients", cid, d["id"])
                    if action in ("clients.save", "clients.suspend", "clients.renew")
                    and d.get("id")
                    else {}
                )
                ident = write(db, key, cid, state, action, d)
                after = (
                    get(db, "panel_clients", cid, ident)
                    if action in ("clients.save", "clients.suspend", "clients.renew")
                    else get(db,"panel_plans",cid,ident) if action=="clients.price" else {}
                )
                journal=db.execute(
                    "INSERT INTO panel_journal(company_id,object_id,operation,at,old_expiry,new_expiry,price_cents) VALUES(?,?,?,?,?,?,?)",
                    (
                        cid,
                        ident,
                        action,
                        int(time.time()),
                        before.get("expires_at"),
                        after.get("expires_at"),
                        after.get("price_cents"),
                    ),
                )
                if action=="clients.renew":
                    _renewal_context(db,cid,journal.lastrowid,after)
                auth.audit(db, "empresa/" + cid, action, "ok")
                result = {"id": ident, "expires_at": after.get("expires_at")}
                if action=="clients.price":
                    result.update(price_cents=after["price_cents"],revision=after["revision"])
                db.execute(
                    "INSERT INTO portal_ops VALUES(?,?,?,?)",
                    (cid, rid, fp, json.dumps(result)),
                )
        if session_check is not None:
            session_check()
        else:
            check(
                saas.license_state(db, cid, generation)["allowed"],
                "Licença indisponível.",
            )
        db.commit()
        return result
    except sqlite3.IntegrityError:
        db.rollback()
        raise ValueError(
            "Nome já utilizado neste servidor ou vínculo inválido."
        ) from None
    except (
        KeyError,
        TypeError,
        OverflowError,
        AttributeError,
        sqlite3.ProgrammingError,
    ):
        db.rollback()
        raise ValueError("Confira os campos da carteira.") from None
    except BaseException:
        db.rollback()
        raise
