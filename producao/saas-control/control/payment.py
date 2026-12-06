"""Checkout Pro por preferência. Acesso remoto desativado até autorização operacional.
O banco reserva o ciclo antes da chamada única de criação. A recuperação só consulta.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import uuid
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlsplit

import httpx

from . import saas

SCHEMA = """
CREATE TABLE IF NOT EXISTS portal_orders(
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES saas_companies(id),
 plan_id TEXT NOT NULL REFERENCES saas_plans(id), plan_name TEXT NOT NULL,
 amount_cents INTEGER NOT NULL CHECK(amount_cents>0), days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 3660),
 cycle INTEGER NOT NULL, merchant TEXT NOT NULL, mode TEXT NOT NULL, created_at INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('creating','uncertain','pending','paid','review')),
 preference_id TEXT UNIQUE, payment_id TEXT UNIQUE, url TEXT NOT NULL DEFAULT '', paid_at INTEGER,
 UNIQUE(company_id,cycle));
CREATE TABLE IF NOT EXISTS portal_checkout_requests(
 company_id TEXT NOT NULL, rid TEXT NOT NULL, order_id TEXT NOT NULL REFERENCES portal_orders(id),
 PRIMARY KEY(company_id,rid));
CREATE INDEX IF NOT EXISTS portal_orders_tenant ON portal_orders(company_id,created_at);
"""
ERROR = "Pagamento indisponível ou inconsistente. Consulte a situação do pedido."
UNCERTAIN = "Confirmação pendente. Consulte o pedido antes de qualquer nova operação."


def init(db):
    if db.in_transaction:
        raise ValueError(ERROR)
    db.executescript(SCHEMA)


def _check(ok):
    if not ok:
        raise ValueError(ERROR)


@contextlib.contextmanager
def _write(db):
    _check(not db.in_transaction)
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _now():
    return int(time.time())


def _num(x):
    _check(type(x) in (str, int) and re.fullmatch("[1-9][0-9]{0,29}", str(x)))
    return str(x)


def _config(db, key):
    mode = os.getenv("GESTOR_MP_MODE", "")
    _check(
        mode == "sandbox"
        or (mode == "live" and os.getenv("GESTOR_MP_APPROVED") == "YES")
    )
    with saas._snapshot(db):
        _check(
            not db.execute(
                "SELECT 1 FROM portal_orders WHERE mode!=? LIMIT 1", (mode,)
            ).fetchone()
        )
        account = saas.get_integration(db, key, "", "mercado_pago")
        signing = saas.get_integration(db, key, "", "mercado_pago_webhook")["secret"]
    token = account["secret"]
    _check(token.isascii() and not any(c.isspace() for c in token) and token != signing)
    return {
        "mode": mode,
        "merchant": _num(account["config"].get("merchant")),
        "token": token,
        "signing": signing,
    }


def enabled(db, key):
    try:
        _config(db, key)
        return True
    except ValueError:
        return False


def _request(cfg, path, payload=None):
    """Host e rotas definidos pelo adaptador. Sem redirecionamento, proxy de ambiente ou repetição."""
    try:
        headers = {
            "Authorization": "Bearer " + cfg["token"],
            "Accept": "application/json",
        }
        if payload is not None:
            headers["X-Idempotency-Key"] = payload["external_reference"]
        with (
            httpx.Client(trust_env=False, follow_redirects=False, timeout=8) as client,
            client.stream(
                "POST" if payload is not None else "GET",
                "https://api.mercadopago.com" + path,
                headers=headers,
                json=payload,
            ) as resp,
        ):
            if resp.status_code not in (200, 201):
                raise OSError(UNCERTAIN)
            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf.extend(chunk)
                if len(buf) > 2_000_000:
                    raise OSError(UNCERTAIN)
        result = json.loads(buf, parse_float=Decimal)
        if not isinstance(result, dict):
            raise OSError(UNCERTAIN)
        return result
    except (httpx.HTTPError, ValueError, OSError, UnicodeError, RecursionError):
        raise OSError(UNCERTAIN) from None


def _cents(value):
    _check(type(value) in (int, str, Decimal, float))
    try:
        amount = Decimal(str(value))
        _check(amount.is_finite() and 0 <= amount <= 10_000_000_000)
        _check(
            len(amount.as_tuple().digits) <= 20 and amount.as_tuple().exponent >= -12
        )
        cents = amount * 100
        _check(cents == int(cents))
        return int(cents)
    except (InvalidOperation, OverflowError):
        raise ValueError(ERROR) from None


def _one(db, oid):
    _check(type(oid) is str and re.fullmatch("[0-9a-f]{32}", oid))
    row = saas._rows(db, "SELECT * FROM portal_orders WHERE id=?", (oid,)).fetchone()
    _check(row is not None)
    return dict(row)


def _same(order, cfg):
    _check(order["mode"] == cfg["mode"] and order["merchant"] == cfg["merchant"])


def _change(db, o, status, why):
    if o["status"] != status:
        db.execute(
            "UPDATE portal_orders SET status=?,url=CASE WHEN ?='pending' THEN url ELSE '' END WHERE id=?",
            (status, status, o["id"]),
        )
        saas._event(db, "mercado_pago", "checkout." + status, o["id"], why)
    return {"status": status}


def _pref_id(x):
    _check(type(x) is str and re.fullmatch("[A-Za-z0-9_-]{1,160}", x))
    return x


def _validate_link(url, mode, ident):
    _check(type(url) is str and len(url) <= 2048 and not any(c.isspace() for c in url))
    p = urlsplit(url)
    prefix = "www." if mode == "live" else "sandbox."
    _check(
        p.scheme == "https"
        and p.netloc == prefix + "mercadopago.com.br"
        and p.path.rstrip("/") == "/checkout/v1/redirect"
        and parse_qs(p.query).get("pref_id") == [ident]
        and not p.fragment
    )


def customer_orders(db, key, cid, state, *, page=1, status="", legacy=False):
    """Read only the authenticated company's history inside the caller's snapshot."""
    _check(type(page) is int and 1 <= page <= 100000000)
    _check(
        type(status) is str
        and status in ("", "creating", "uncertain", "pending", "paid", "review")
    )
    where = "company_id=?"
    args = [cid]
    if status:
        where += " AND status=?"
        args.append(status)
    size = 100 if legacy else 20
    total = (
        None
        if legacy
        else db.execute(
            "SELECT COUNT(*) FROM portal_orders WHERE " + where, args
        ).fetchone()[0]
    )
    if not legacy:
        page = min(page, max(1, (total + size - 1) // size))
    cfg = None
    if state["renewal_allowed"]:
        try:
            cfg = _config(db, key)
        except ValueError:
            pass
    blocked = (
        db.execute(
            "SELECT 1 FROM portal_orders WHERE company_id=? AND status='review' LIMIT 1",
            (cid,),
        ).fetchone()
        is not None
    )
    orders = []
    for row in saas._rows(
        db,
        """SELECT id,created_at,paid_at,plan_name,days,amount_cents,
            status,mode,merchant,cycle,preference_id,url FROM portal_orders WHERE """
        + where
        + " ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
        (*args, size, (page - 1) * size),
    ):
        fields = ("status", "plan_name", "amount_cents")
        if not legacy:
            fields += ("id", "created_at", "paid_at", "days", "mode")
        item = {name: row[name] for name in fields}
        item["url"] = ""
        if (
            cfg
            and not blocked
            and row["status"] == "pending"
            and row["cycle"] == state["expires_at"]
        ):
            try:
                _same(row, cfg)
                _validate_link(row["url"], row["mode"], _pref_id(row["preference_id"]))
                item["url"] = row["url"]
            except ValueError:
                pass
        orders.append(item)
    return dict(
        orders=orders,
        total=total,
        page=page,
        size=size,
        review=blocked,
        checkout_enabled=bool(cfg and not blocked),
    )


def _preference(db, cfg, oid, pref):
    """Adota só uma preferência correspondente ao snapshot local e ao recebedor."""
    ident = _pref_id(pref.get("id"))
    _check(
        pref.get("external_reference") == oid
        and _num(pref.get("collector_id")) == cfg["merchant"]
    )
    url = pref.get("init_point" if cfg["mode"] == "live" else "sandbox_init_point")
    _validate_link(url, cfg["mode"], ident)
    with _write(db):
        o = _one(db, oid)
        _same(o, cfg)
        items = pref.get("items")
        _check(
            isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict)
        )
        item = items[0]
        _check(
            item.get("currency_id") == "BRL"
            and item.get("quantity") == 1
            and item.get("id") == o["plan_id"]
            and _cents(item.get("unit_price")) == o["amount_cents"]
        )
        _check(o["preference_id"] in (None, ident))
        if o["status"] in ("creating", "uncertain"):
            db.execute(
                "UPDATE portal_orders SET preference_id=?,url=? WHERE id=?",
                (ident, url, oid),
            )
            _change(db, o, "pending", "Preferência identificada.")
        return _one(db, oid)


def _reserve(db, cfg, cid, pid, rid, generation=None):
    _check(type(rid) is str and re.fullmatch("[A-Za-z0-9_-]{1,128}", rid))
    with _write(db):
        _check(
            not db.execute(
                "SELECT 1 FROM portal_orders WHERE mode!=? LIMIT 1", (cfg["mode"],)
            ).fetchone()
        )
        c = saas.company(db, cid)
        _check(saas.license_state(db, cid, generation)["renewal_allowed"])
        _check(
            not db.execute(
                "SELECT 1 FROM portal_orders WHERE company_id=? AND status='review' LIMIT 1",
                (cid,),
            ).fetchone()
        )
        prior = db.execute(
            "SELECT order_id FROM portal_checkout_requests WHERE company_id=? AND rid=?",
            (cid, rid),
        ).fetchone()
        row = (
            prior
            or db.execute(
                "SELECT id FROM portal_orders WHERE company_id=? AND cycle=?",
                (cid, c["expires_at"]),
            ).fetchone()
        )
        if row:
            o = _one(db, row[0])
            _same(o, cfg)
            _check(
                o["plan_id"] == pid
                and o["cycle"] == c["expires_at"]
                and o["status"] == "pending"
                and o["url"]
            )
            _validate_link(o["url"], o["mode"], _pref_id(o["preference_id"]))
            db.execute(
                "INSERT OR IGNORE INTO portal_checkout_requests VALUES(?,?,?)",
                (cid, rid, o["id"]),
            )
            return o, False
        _check(
            not db.execute(
                "SELECT 1 FROM portal_orders WHERE company_id=? AND status!='paid'",
                (cid,),
            ).fetchone()
        )
        p = saas.plan(db, pid)
        _check(p["active"])
        oid = uuid.uuid4().hex
        db.execute(
            """INSERT INTO portal_orders(id,company_id,plan_id,plan_name,amount_cents,days,cycle,merchant,mode,created_at,status)
                    VALUES(?,?,?,?,?,?,?,?,?,?,'creating')""",
            (
                oid,
                cid,
                pid,
                p["name"],
                p["final_cents"],
                p["duration_days"],
                c["expires_at"],
                cfg["merchant"],
                cfg["mode"],
                _now(),
            ),
        )
        db.execute(
            "INSERT INTO portal_checkout_requests VALUES(?,?,?)", (cid, rid, oid)
        )
        saas._event(db, "tenant/" + cid, "checkout.creating", oid)
        return _one(db, oid), True


def checkout(db, key, company_id, plan_id, rid, origin, *, generation=None):
    base = saas._url(origin).rstrip("/")
    _check(base and not urlsplit(base).path)
    if os.getenv("GESTOR_PATH_MODE") == "YES":
        base += "/gestor-saas"
    cfg = _config(db, key)
    order, create = _reserve(db, cfg, company_id, plan_id, rid, generation)
    if not create:
        return {"url": order["url"]}
    oid = order["id"]
    payload = {
        "external_reference": oid,
        "notification_url": base + "/api/payment?source_news=webhooks",
        "back_urls": {k: base + "/" for k in ("success", "failure", "pending")},
        "items": [
            {
                "id": plan_id,
                "title": order["plan_name"],
                "quantity": 1,
                "currency_id": "BRL",
                "unit_price": order["amount_cents"] / 100,
            }
        ],
    }
    try:
        pref = _request(cfg, "/checkout/preferences", payload)
        current = _preference(db, cfg, oid, pref)
        _check(current["status"] == "pending" and current["url"])
        return {"url": current["url"]}
    except (OSError, ValueError, sqlite3.IntegrityError):
        with _write(db):
            current = _one(db, oid)
            if current["status"] == "creating":
                _change(
                    db,
                    current,
                    "uncertain",
                    "Resultado da criação ainda não confirmado.",
                )
        raise OSError(UNCERTAIN) from None


def _verify(cfg, query, headers, body):
    _check(all(isinstance(v, dict) for v in (query, headers, body)))
    pid = _num(query.get("data.id"))
    _check(
        body.get("type") == "payment"
        and query.get("type", "payment") == "payment"
        and isinstance(body.get("data"), dict)
        and _num(body["data"].get("id")) == pid
    )
    req, signature = headers.get("x-request-id"), headers.get("x-signature")
    _check(
        type(req) is str
        and re.fullmatch("[A-Za-z0-9_-]{1,160}", req)
        and type(signature) is str
        and len(signature) < 512
    )
    parts = {}
    for pair in signature.split(","):
        k, sep, v = pair.strip().partition("=")
        _check(sep and k not in parts)
        parts[k] = v
    ts, v1 = parts.get("ts", ""), parts.get("v1", "")
    _check(
        re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", ts)
        and re.fullmatch("[0-9a-fA-F]{64}", v1)
    )
    _check(abs(_now() - int(ts) / (1000 if len(ts) == 13 else 1)) <= 300)
    manifest = f"id:{pid};request-id:{req};ts:{ts};".encode()
    expected = hmac.new(cfg["signing"].encode(), manifest, hashlib.sha256).hexdigest()
    _check(hmac.compare_digest(v1.lower(), expected))
    return pid


def _merchant_check(cfg, order, payment, pid):
    link = payment.get("order")
    _check(isinstance(link, dict) and link.get("type") == "mercadopago")
    mid = _num(link.get("id"))
    merchant_order = _request(cfg, "/merchant_orders/" + mid)
    _check(
        _num(merchant_order.get("id")) == mid
        and merchant_order.get("external_reference") == order["id"]
        and merchant_order.get("preference_id") == order["preference_id"]
    )
    collector = merchant_order.get("collector")
    _check(isinstance(collector, dict) and _num(collector.get("id")) == cfg["merchant"])
    payments = merchant_order.get("payments")
    _check(isinstance(payments, list))
    approved = [
        str(p.get("id"))
        for p in payments
        if isinstance(p, dict) and p.get("status") == "approved"
    ]
    if not approved:
        raise OSError(UNCERTAIN)
    _check(approved == [pid])


def _settle(db, key, cfg, pid, expected=None):
    payment = _request(cfg, "/v1/payments/" + pid)
    _check(_num(payment.get("id")) == pid)
    oid = payment.get("external_reference")
    _check(expected is None or expected == oid)
    order = _one(db, oid)
    _same(order, cfg)
    if order["status"] == "review":
        return {"status": "review"}
    if not order["preference_id"]:
        raise OSError(UNCERTAIN)
    state = payment.get("status")
    try:
        _check(
            payment.get("live_mode") is (cfg["mode"] == "live")
            and _num(payment.get("collector_id")) == cfg["merchant"]
            and payment.get("currency_id") == "BRL"
            and _cents(payment.get("transaction_amount")) == order["amount_cents"]
        )
        if state == "approved":
            _check(
                _cents(payment.get("transaction_amount_refunded")) == 0
                and not payment.get("refunds")
            )
            _merchant_check(cfg, order, payment, pid)
        elif state not in (
            "pending",
            "in_process",
            "authorized",
            "rejected",
            "cancelled",
        ):
            state = "review"
    except ValueError:
        state = "review"
    with _write(db):
        _check(_config(db, key) == cfg)
        o = _one(db, oid)
        _same(o, cfg)
        if o["status"] == "review":
            return {"status": "review"}
        if state == "review" or (o["payment_id"] == pid and state != "approved"):
            return _change(
                db,
                o,
                "review",
                "Divergência, estorno ou contestação. Conferir no provedor.",
            )
        if state != "approved":
            return {"status": o["status"]}
        if o["payment_id"] == pid and o["status"] == "paid":
            return {"status": "paid"}
        other = db.execute(
            "SELECT 1 FROM portal_orders WHERE payment_id=?", (pid,)
        ).fetchone()
        if (
            other
            or o["payment_id"]
            or saas.company(db, o["company_id"])["expires_at"] != o["cycle"]
        ):
            return _change(
                db, o, "review", "Pagamento adicional, repetido ou ciclo alterado."
            )
        saas.apply_payment(db, o["company_id"], o["plan_id"], o["days"], oid)
        db.execute(
            "UPDATE portal_orders SET paid_at=?,payment_id=? WHERE id=?",
            (_now(), pid, oid),
        )
        return _change(
            db, o, "paid", "Quitação conferida e licença atualizada na mesma transação."
        )


def webhook(db, key, query, headers, body):
    cfg = _config(db, key)
    return _settle(db, key, cfg, _verify(cfg, query, headers, body))


def reconcile(db, key, order_id):
    """Consulta remota sem novas cobranças. A confirmação válida pode liquidar o pedido local."""
    cfg = _config(db, key)
    o = _one(db, order_id)
    _same(o, cfg)
    if o["status"] == "review":
        return {"status": "review"}
    if not o["preference_id"]:
        found = _request(
            cfg, "/checkout/preferences/search?external_reference=" + order_id
        )
        rows = found.get("elements")
        if not rows:
            raise OSError(UNCERTAIN)
        _check(
            isinstance(rows, list)
            and len(rows) == 1
            and isinstance(rows[0], dict)
            and found.get("total") == 1
        )
        ident = _pref_id(rows[0].get("id"))
        pref = _request(cfg, "/checkout/preferences/" + ident)
        _check(pref.get("id") == ident)
        o = _preference(db, cfg, order_id, pref)
    data = _request(
        cfg, "/v1/payments/search?external_reference=" + order_id + "&limit=50"
    )
    results, paging = data.get("results"), data.get("paging")
    _check(
        isinstance(results, list)
        and isinstance(paging, dict)
        and paging.get("total") == len(results)
    )
    if sum(isinstance(p, dict) and p.get("status") == "approved" for p in results) > 1:
        with _write(db):
            return _change(
                db,
                _one(db, order_id),
                "review",
                "Mais de um pagamento aprovado para o pedido.",
            )
    ids = set()
    if o["payment_id"]:
        ids.add(o["payment_id"])
    for item in results:
        _check(isinstance(item, dict))
        ids.add(_num(item.get("id")))
    for pid in sorted(ids):
        _settle(db, key, cfg, pid, order_id)
    return {"status": _one(db, order_id)["status"]}
