"""Site comercial e painel de titular com identidade vinculada ao host."""

import hmac, json, re, secrets, sqlite3, uuid, os
from pathlib import Path
from contextlib import closing
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool
from . import saas, auth, web, notify, payment, profile
from .auth import Denied, now, digest


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS portal_schema(version INTEGER PRIMARY KEY);
    INSERT OR IGNORE INTO portal_schema VALUES(1);
    CREATE TABLE IF NOT EXISTS portal_challenges(id TEXT PRIMARY KEY,payload BLOB,proof TEXT,expires INTEGER,tries INTEGER);
    CREATE TABLE IF NOT EXISTS portal_users(company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),username TEXT UNIQUE COLLATE NOCASE,pw TEXT,responsible TEXT,channel TEXT,contact TEXT,UNIQUE(channel,contact));
    CREATE TABLE IF NOT EXISTS portal_sessions(token TEXT PRIMARY KEY,company_id TEXT REFERENCES portal_users(company_id),generation INTEGER,expires INTEGER);
    CREATE TABLE IF NOT EXISTS portal_ops(company_id TEXT,rid TEXT,fp TEXT,result TEXT,PRIMARY KEY(company_id,rid));
    CREATE TABLE IF NOT EXISTS portal_servers(company_id TEXT,id TEXT PRIMARY KEY,name TEXT,url TEXT,box BLOB,UNIQUE(company_id,name));
    """)
    profile.init(db)
    payment.init(db)
    from . import ai

    ai.init(db)
    from . import pb_sync, invites, business, clients

    clients.init(db)
    business.init(db)
    invites.init(db)
    pb_sync.init(db)


def mac(key, s):
    return hmac.digest(key, s.encode(), "sha256").hex()


def opts(obj, *fields):
    return {k: obj[k] for k in fields}


def identify(db, host, base):
    if saas.settings(db)["base_domain"] != base:
        raise Denied("Domínio comercial indisponível.", 503)
    if host == base:
        return None
    suffix = "." + base
    if not host.endswith(suffix):
        raise Denied("Painel indisponível.", 404)
    row = db.execute(
        "SELECT id FROM saas_companies WHERE slug=?", (host[: -len(suffix)],)
    ).fetchone()
    if not row:
        raise Denied("Painel indisponível.", 404)
    return saas.company(db, row[0])


def plans(db):
    items = (saas.plan(db, i) for (i,) in db.execute("SELECT id FROM saas_plans"))
    return [
        opts(
            p,
            "id",
            "name",
            "description",
            "amount_cents",
            "final_cents",
            "duration_days",
            "features",
        )
        for p in items
        if p["active"]
    ]


def catalog(db, key, c, base):
    cfg = saas.settings(db)
    ch = cfg["verification_channel"]
    ps = plans(db)
    return dict(
        plans=ps,
        trial_hours=cfg["trial_hours"],
        channel=ch,
        signup_enabled=bool(
            not c and ps and not cfg["maintenance"] and notify.enabled(db, key, ch)
        ),
        tenant=profile.info(db, c) if c else None,
        base_domain=base,
    )


def signup(db, key, d, ip):
    auth.throttle(db, "signup:" + ip, 30)
    cfg = saas.settings(db)
    if cfg["maintenance"]:
        raise Denied("Cadastro em manutenção.", 503)
    ch = cfg["verification_channel"]
    email = saas._email(d["email"]).lower()
    name = saas._s(d["name"], 120)
    user = saas._s(d["username"], 64)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", user):
        raise Denied("Confira o nome de usuário.", 400)
    contact = email if ch == "smtp" else saas._s(d.get("contact"), 20).lstrip("+")
    if ch != "smtp" and not re.fullmatch("[1-9][0-9]{4,14}", contact):
        raise Denied("Confira o contato do canal selecionado.", 400)
    auth.throttle(db, "contact:" + ch + ":" + contact, 4)
    slug = saas._s(d.get("slug", ""), 30, False).lower() or saas._slug(name)
    if len(slug) < 3 or not saas.LABEL.fullmatch(slug) or slug in saas.RESERVED:
        raise Denied("Subdomínio inválido ou reservado.", 400)
    if (
        db.execute(
            "SELECT 1 FROM saas_companies WHERE slug=? OR lower(email)=?", (slug, email)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM portal_users WHERE username=? OR (channel=? AND contact=?)",
            (user, ch, contact),
        ).fetchone()
    ):
        raise Denied("Dados de cadastro indisponíveis.", 409)
    if not saas.plan(db, d["plan_id"])["active"]:
        raise Denied("Plano indisponível.", 409)
    data = dict(
        name=name,
        email=email,
        slug=slug,
        plan_id=d["plan_id"],
        username=user,
        pw=auth.password(d["password"]),
        responsible=saas._s(d["responsible"], 120),
        channel=ch,
        contact=contact,
        base=cfg["base_domain"],
    )
    challenge = secrets.token_urlsafe(32)
    otp = f"{secrets.randbelow(1000000):06d}"
    db.execute("DELETE FROM portal_challenges WHERE expires<=? OR tries>=5", (now(),))
    db.execute(
        "INSERT INTO portal_challenges VALUES(?,?,?,?,0)",
        (
            challenge,
            auth.seal(key, json.dumps(data).encode(), "signup:" + challenge),
            mac(key, challenge + ":" + otp),
            now() + 900,
        ),
    )
    try:
        notify.send(
            db,
            key,
            ch,
            contact,
            f"Confirme o cadastro de {name} no Gestor com o código {otp}. Validade de 15 minutos. Se não solicitou, ignore.",
        )
    except Exception:
        db.execute("DELETE FROM portal_challenges WHERE id=?", (challenge,))
        raise Denied(
            "Não foi possível confirmar o envio. Confira o canal configurado.", 503
        ) from None
    return dict(challenge=challenge, slug=slug)


def verify(db, key, d, origin):
    challenge = d["challenge"]
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT * FROM portal_challenges WHERE id=? AND expires>? AND tries<5",
        (challenge, now()),
    ).fetchone()
    if not row or not hmac.compare_digest(
        row["proof"], mac(key, challenge + ":" + str(d.get("otp", "")))
    ):
        db.execute(
            "UPDATE portal_challenges SET tries=tries+1 WHERE id=?", (challenge,)
        )
        db.commit()
        raise Denied("Código inválido ou expirado.", 400)
    v = json.loads(auth.unseal(key, row["payload"], "signup:" + challenge))
    cfg = saas.settings(db)
    if (
        cfg["maintenance"]
        or cfg["base_domain"] != v["base"]
        or cfg["verification_channel"] != v["channel"]
    ):
        raise Denied("Reinicie o cadastro.", 409)
    if db.execute(
        "SELECT 1 FROM saas_companies WHERE lower(email)=?", (v["email"],)
    ).fetchone():
        raise Denied("Cadastro indisponível.", 409)
    c = saas.register_trial(db, opts(v, "name", "email", "slug", "plan_id"))
    db.execute(
        "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
        (c["id"], v["username"], v["pw"], v["responsible"], v["channel"], v["contact"]),
    )
    db.execute("DELETE FROM portal_challenges WHERE id=?", (challenge,))
    db.commit()
    url = origin.replace("://", "://" + c["slug"] + ".", 1) + "/"
    sent = True
    try:
        notify.send(
            db,
            key,
            v["channel"],
            v["contact"],
            f"Seu painel está disponível em {url} . Entre com o usuário e a senha escolhidos no cadastro. O teste termina em {auth.iso(c['expires_at'])}.",
        )
    except Exception:
        sent = False
        auth.audit(db, "portal", "welcome." + c["id"], "envio não confirmado")
    return dict(url=url, notified=sent)


def reset(db, key, c, d, ip):
    if not c:
        raise Denied()
    auth.throttle(db, "reset:" + ip, 20)
    auth.throttle(db, "reset-company:" + c["id"], 4)
    token = secrets.token_urlsafe(32)
    row = db.execute(
        "SELECT channel,contact,pw FROM portal_users WHERE company_id=? AND username=?",
        (c["id"], d.get("username")),
    ).fetchone()
    if row:
        otp = f"{secrets.randbelow(1000000):06d}"
        data = json.dumps(dict(company=c["id"], previous=digest(row["pw"]))).encode()
        db.execute(
            "DELETE FROM portal_challenges WHERE expires<=? OR tries>=5", (now(),)
        )
        db.execute(
            "INSERT INTO portal_challenges VALUES(?,?,?,?,0)",
            (
                token,
                auth.seal(key, data, "reset:" + token),
                mac(key, "reset:" + token + ":" + otp),
                now() + 900,
            ),
        )
        try:
            notify.send(
                db,
                key,
                row["channel"],
                row["contact"],
                f"Código para redefinir sua senha do Gestor: {otp}. Validade de 15 minutos. Se não solicitou, ignore.",
            )
        except Exception:
            db.execute("DELETE FROM portal_challenges WHERE id=?", (token,))
            auth.audit(db, "portal", "reset." + c["id"], "envio não confirmado")
    return {"challenge": token}


def reset_confirm(db, key, c, d):
    if not c:
        raise Denied()
    token = d["challenge"]
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT * FROM portal_challenges WHERE id=? AND expires>? AND tries<5",
        (token, now()),
    ).fetchone()
    if not row or not hmac.compare_digest(
        row["proof"], mac(key, "reset:" + token + ":" + str(d.get("otp", "")))
    ):
        db.execute("UPDATE portal_challenges SET tries=tries+1 WHERE id=?", (token,))
        db.commit()
        raise Denied("Código inválido ou expirado.", 400)
    data = json.loads(auth.unseal(key, row["payload"], "reset:" + token))
    current = db.execute(
        "SELECT pw FROM portal_users WHERE company_id=?", (c["id"],)
    ).fetchone()
    if (
        data["company"] != c["id"]
        or not current
        or data["previous"] != digest(current[0])
    ):
        raise Denied()
    db.execute(
        "UPDATE portal_users SET pw=? WHERE company_id=?",
        (auth.password(d["password"]), c["id"]),
    )
    db.execute("DELETE FROM portal_sessions WHERE company_id=?", (c["id"],))
    db.execute("DELETE FROM portal_challenges WHERE id=?", (token,))
    auth.audit(db, "empresa/" + c["id"], "reset", "ok")
    db.commit()
    return {"ok": True}


def login(db, c, d, ip, origin):
    user = saas._s(d.get("username"), 64)
    auth.throttle(db, "login:" + ip, 100)
    auth.throttle(db, "portal:" + user.lower(), 10)
    row = db.execute("SELECT * FROM portal_users WHERE username=?", (user,)).fetchone()
    if (
        not auth.matches(
            d.get("password"), row["pw"] if row else "00" * 16 + ":" + "00" * 32
        )
        or not row
        or (c and c["id"] != row["company_id"])
    ):
        raise Denied("Confira os dados de acesso.", 401)
    if not c:
        slug = saas.company(db, row["company_id"])["slug"]
        return dict(url=origin.replace("://", "://" + slug + ".", 1) + "/"), None
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM portal_sessions WHERE expires<=?", (now(),))
    db.execute(
        "INSERT INTO portal_sessions VALUES(?,?,?,?)",
        (digest(token), c["id"], c["generation"], now() + 3600),
    )
    return dict(ok=True), token


def authorize(db, c, token):
    if not c:
        raise Denied()
    s = db.execute(
        "SELECT s.*,u.username FROM portal_sessions s JOIN portal_users u ON u.company_id=s.company_id WHERE token=? AND s.company_id=? AND expires>?",
        (digest(token), c["id"], now()),
    ).fetchone()
    if not s:
        raise Denied("Entre no painel da empresa.", 401)
    state = saas.license_state(db, c["id"], s["generation"])
    if state["generation"] != s["generation"]:
        raise Denied("Licença ou cadastro alterado. Entre novamente.", 401)
    return s, state


def server_view(key, row):
    fields = opts(row, "id", "name", "url")
    return dict(
        fields,
        revision=mac(key, "server:" + json.dumps(fields) + bytes(row["box"]).hex()),
    )


def edit_server(db, key, cid, d):
    saas._fields(d, ("id", "revision", "name", "url", "secret"))
    row = db.execute(
        "SELECT * FROM portal_servers WHERE id=? AND company_id=?", (d["id"], cid)
    ).fetchone()
    if not row or server_view(key, row)["revision"] != d["revision"]:
        raise Denied("Atualize o cadastro do servidor.", 409)
    name = saas._s(d["name"], 100)
    url = saas._url(d["url"])
    if not url:
        raise Denied("Informe o endereço HTTPS.", 400)
    if url != row["url"]:
        if not d.get("secret"):
            raise Denied("Informe uma nova chave ao mudar o endereço.", 400)
        if db.execute(
            "SELECT 1 FROM panel_plans WHERE company_id=? AND server_id=?",
            (cid, row["id"]),
        ).fetchone():
            raise Denied(
                "Há planos vinculados. Cadastre outro servidor para mudar o destino.",
                409,
            )
    box = (
        auth.seal(
            key, saas._s(d["secret"], 8192).encode(), "server:" + cid + ":" + row["id"]
        )
        if d.get("secret")
        else row["box"]
    )
    db.execute(
        "UPDATE portal_servers SET name=?,url=?,box=? WHERE company_id=? AND id=?",
        (name, url, box, cid, row["id"]),
    )
    return {"id": row["id"]}


def me(db, key, c, token):
    from . import ai, pb_sync, clients

    s, state = authorize(db, c, token)
    cid = c["id"]
    orders = [
        dict(r)
        for r in db.execute(
            "SELECT status,amount_cents,plan_name,url FROM portal_orders WHERE company_id=? ORDER BY created_at DESC LIMIT 100",
            (cid,),
        )
    ]
    checkout_ok = (
        state["status"] != "suspended"
        and not saas.settings(db)["maintenance"]
        and payment.enabled(db, key)
    )
    for o in orders:
        if not checkout_ok or o["status"] != "pending":
            o["url"] = ""
    feed = (
        saas.tenant_feed(db, cid, s["generation"])
        if state["allowed"]
        else dict(posts=[], tickets=[])
    )
    tickets = [
        dict(
            id=t["id"],
            messages=t["messages"],
            title=t["title"],
            status=t["status"],
            body=t["messages"][0]["body"],
            response="\n".join(m["body"] for m in t["messages"][1:]),
        )
        for t in feed["tickets"]
    ]
    servers = (
        [
            server_view(key, r)
            for r in db.execute(
                "SELECT id,name,url,box FROM portal_servers WHERE company_id=?", (cid,)
            )
        ]
        if state["allowed"]
        else []
    )
    return dict(
        username=s["username"],
        company=profile.info(db, c),
        provisioning=pb_sync.tenant_status(db, cid),
        client_metrics=clients.metrics(db, cid) if state["allowed"] else None,
        license=state,
        orders=orders,
        checkout_enabled=checkout_ok,
        ai=ai.summary(db, cid, s["generation"]) if state["allowed"] else None,
        posts=feed["posts"],
        tickets=tickets,
        servers=servers,
        csrf=mac(key, "portal:" + token),
    )


def change(db, key, c, token, action, d, rid, origin):
    db.execute("BEGIN IMMEDIATE")
    s, state = authorize(db, c, token)
    cid = c["id"]
    if action == "password":
        return profile.change_password(db, cid, d)
    if action == "checkout":
        if state["status"] == "suspended" or saas.settings(db)["maintenance"]:
            raise Denied()
        db.commit()
        return payment.checkout(db, key, cid, d["plan_id"], rid, origin)
    if not state["allowed"]:
        raise Denied("Licença indisponível.")
    if action.startswith(("business.", "clients.", "content.")):
        from . import business, clients, content

        db.commit()
        try:
            if action in business.ACTIONS:
                return business.dispatch(
                    db, cid, s["generation"], s["username"], action, d, rid
                )
            if action in clients.ACTIONS:
                return clients.dispatch(
                    db, key, cid, s["generation"], s["username"], action, d, rid
                )
            if action in content.ACTIONS:
                if set(d) & {"company_id", "generation"}:
                    raise Denied()
                return content.dispatch(
                    db,
                    key,
                    "tenant/" + cid,
                    action,
                    dict(d, company_id=cid, generation=s["generation"]),
                    rid,
                )
            raise Denied()
        except ValueError as e:
            raise Denied(str(e), 400) from None
    if action == "chat":
        from . import ai

        saas._fields(d, ("provider", "message"))
        db.commit()
        try:
            return ai.chat(
                db, key, cid, s["generation"], d["provider"], d["message"], rid
            )
        except ValueError as e:
            raise Denied(str(e), 400) from None
    fp = mac(key, action + json.dumps(d, sort_keys=True))
    prev = db.execute(
        "SELECT fp,result FROM portal_ops WHERE company_id=? AND rid=?", (cid, rid)
    ).fetchone()
    if prev:
        if prev[0] != fp:
            raise Denied()
        db.commit()
        return json.loads(prev[1])
    if action == "profile":
        out = profile.save(db, cid, d)
    elif action == "ticket":
        out = saas.tenant_ticket(db, cid, s["generation"], d)
    elif action == "server.edit":
        out = edit_server(db, key, cid, d)
    elif action == "server":
        saas._fields(d, ("name", "url", "secret"))
        name = saas._s(d["name"], 100)
        url = saas._url(d["url"])
        if not url:
            raise Denied()
        ident = uuid.uuid4().hex
        box = auth.seal(
            key, saas._s(d["secret"], 8192).encode(), "server:" + cid + ":" + ident
        )
        db.execute(
            "INSERT INTO portal_servers VALUES(?,?,?,?,?)", (cid, ident, name, url, box)
        )
        out = {"id": ident}
    else:
        raise Denied()
    db.execute(
        "INSERT INTO portal_ops VALUES(?,?,?,?)", (cid, rid, fp, json.dumps(out))
    )
    auth.audit(db, "empresa/" + cid, "portal." + action, "ok")
    db.commit()
    return out


def app_for(path, key, origin, root):
    p = web.origin_check(origin)
    base = p.hostname
    secure = p.scheme == "https"
    suffix = (":" + str(p.port)) if p.port else ""
    cookie = "__Host-gestor_panel" if secure else "gestor_panel_local"
    root = Path(root)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(req, call_next):
        try:
            host = req.headers.get("host", "")
            if len(req.headers.getlist("host")) != 1 or not host.endswith(suffix):
                raise Denied()
            h = host.removesuffix(suffix)
            with closing(auth.dbopen(path)) as db:
                identify(db, h, base)
            req.state.host = h
            if (
                req.method == "POST"
                and req.url.path != "/api/payment"
                and req.headers.get("origin") != p.scheme + "://" + host
            ):
                raise Denied()
            r = await call_next(req)
        except Denied as e:
            r = web.error(e.msg, e.status)
        except (TypeError, ValueError, KeyError, sqlite3.IntegrityError):
            r = web.error("Confira os dados e a disponibilidade da operação.", 400)
        except Exception:
            r = web.error(
                "Operação não confirmada. Consulte o estado antes de repetir.", 503
            )
        return web.protect(r)

    @app.get("/")
    def index():
        return FileResponse(root / "index.html")

    @app.get("/marca/{version}")
    def mark(version: str, request: Request):
        from fastapi.responses import Response

        with closing(auth.dbopen(path)) as db:
            c = identify(db, request.state.host, base)
            return Response(
                profile.image(db, c, version),
                media_type="image/png",
                headers={"Cross-Origin-Resource-Policy": "same-origin"},
            )

    @app.get("/assets/{file}")
    def asset(file: str):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(js|css|woff2|svg|png|webp)", file):
            raise Denied()
        # O Vite usa nomes com hash. Uma aba antiga pode terminar de carregar a versão anterior.
        current = root.resolve()
        f = current / "assets" / file
        if (
            not f.is_file()
            and current.name == "portal"
            and current.parent.parent.name == "releases"
            and re.fullmatch(
                r"[A-Za-z0-9_-]+-[A-Za-z0-9_-]{8,}[.](js|css|woff2|png|webp)", file
            )
        ):
            for candidate in current.parent.parent.iterdir():
                old = candidate / "portal" / "assets" / file
                if re.fullmatch("[a-f0-9]{64}", candidate.name) and old.is_file():
                    return FileResponse(old)
        if not f.is_file():
            raise Denied("Arquivo indisponível.", 404)
        return FileResponse(f)

    @app.post("/api/{action}")
    async def api(action: str, request: Request):
        d = await web.payload(
            request, limit=2097152 if action in ("content.render", "profile") else 65536
        )
        return await run_in_threadpool(dispatch, action, d, request)

    def dispatch(action, d, req):
        with closing(auth.dbopen(path)) as db:
            c = identify(db, req.state.host, base)
            if action == "payment":
                if (
                    c
                    or len(req.query_params.getlist("data.id")) != 1
                    or any(
                        len(req.headers.getlist(k)) != 1
                        for k in ("x-signature", "x-request-id")
                    )
                ):
                    raise Denied()
                payment.webhook(db, key, dict(req.query_params), dict(req.headers), d)
                return {"ok": True}
            if action == "catalog":
                return catalog(db, key, c, base)
            if action == "signup" and not c:
                return signup(db, key, d, req.client.host)
            if action == "verify" and not c:
                return verify(db, key, d, origin)
            if action == "accept" and c:
                from . import invites

                try:
                    return invites.accept(db, key, c["id"], d, req.client.host)
                except ValueError as e:
                    raise Denied(str(e), 400) from None
            if action == "reset":
                return reset(db, key, c, d, req.client.host)
            if action == "reset_confirm":
                return reset_confirm(db, key, c, d)
            if action == "login":
                out, t = login(db, c, d, req.client.host, origin)
                r = JSONResponse(out)
                if t:
                    r.set_cookie(
                        cookie,
                        t,
                        httponly=True,
                        secure=secure,
                        samesite="strict",
                        max_age=3600,
                    )
                return r
            token = req.cookies.get(cookie, "")
            if action == "me":
                return me(db, key, c, token)
            if not hmac.compare_digest(
                mac(key, "portal:" + token), req.headers.get("x-csrf", "")
            ):
                raise Denied()
            if action == "logout":
                db.execute(
                    "DELETE FROM portal_sessions WHERE token=?", (digest(token),)
                )
                r = JSONResponse({"ok": True})
                r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
                return r
            rid = str(uuid.UUID(req.headers.get("x-request-id", "")))
            out = change(db, key, c, token, action, d, rid, origin)
            if action == "password":
                r = JSONResponse(out)
                r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
                return r
            return out

    return app
