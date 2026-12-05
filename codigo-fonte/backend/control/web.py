"""HTTP administrativo de origem única. Sem documentação ou CORS públicos."""

import json, os, re, hmac, sqlite3, uuid, hashlib
from contextlib import closing
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from . import auth, saas, worker
from .auth import Denied

READ = {
    "auth.me",
    "auth.sessions",
    "auth.audit",
    "auth.logout",
    "auth.reauth",
    "saas.read",
    "upgrade.status",
    "upgrade.public_status",
    "pb.status",
}
WRITE = {
    "tenant.invite",
    "pb.reconcile",
    "content.fetch",
    "content.render",
    "payment.reconcile",
    "auth.add",
    "auth.toggle",
    "auth.setLoginPolicy",
    "auth.revoke",
    "saas.settings",
    "saas.plan",
    "saas.company",
    "saas.license",
    "saas.integration",
    "saas.post",
    "saas.ticket",
    "upgrade.preview",
    "upgrade.public_approve",
    "upgrade.public_preview",
    "upgrade.public_publish",
    "upgrade.public_rollback",
    "upgrade.install",
    "upgrade.backup",
    "upgrade.recover",
    "upgrade.rollback",
    "upgrade.restore",
}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"


def error(msg, status):
    return JSONResponse({"error": msg}, status_code=status)


def protect(response):
    response.headers.update(
        {
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    return response


async def payload(req, binary=False, limit=65536):
    if req.headers.get("content-type", "").split(";")[0].strip() != (
        "application/octet-stream" if binary else "application/json"
    ):
        raise Denied("Formato inválido.", 415)
    b = bytearray()
    async for chunk in req.stream():
        b.extend(chunk)
        if len(b) > (worker.MAX if binary else limit):
            raise Denied("Tamanho excedido.", 413)
    if binary:
        return bytes(b)
    d = json.loads(b)
    if type(d) != dict:
        raise Denied()
    return d


def origin_check(origin):
    p = urlsplit(origin)
    if (
        not p.hostname
        or p.username
        or p.password
        or p.path
        or p.query
        or p.fragment
        or (
            p.scheme != "https"
            and not (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1"))
        )
    ):
        raise ValueError("Origem inválida. Exija HTTPS fora do loopback.")
    return p


def mounted(req):
    if req.headers.get("x-gestor-mounted") != "yes":
        return False
    if (os.getenv("GESTOR_PATH_MODE") != "YES" or not req.client
            or not ip_address(req.client.host).is_loopback):
        raise Denied("Acesso por caminho indisponível.", 403)
    return True


def client_ip(req):
    if mounted(req):
        return str(ip_address(req.headers.get("x-gestor-client-ip", req.client.host)))
    return req.client.host


def setup(path):
    with closing(auth.dbopen(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        auth.init(db)
        saas.init(db)


def app_for(path, key, origin, root, sock):
    p = origin_check(origin)
    secure = p.scheme == "https"
    cookie = "__Host-gestor_admin" if secure else "gestor_admin_local"
    root = Path(root)
    from contextlib import asynccontextmanager
    import threading

    @asynccontextmanager
    async def lifespan(_app):
        from . import pb_sync

        stop = threading.Event()
        thread = threading.Thread(
            target=pb_sync.run, args=(path, stop), daemon=True, name="gestor-pocketbase"
        )
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=5)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def guard(req, call_next):
        if req.headers.get("host") != p.netloc or (
            req.method == "POST" and req.headers.get("origin") != origin
        ):
            return protect(error("Origem não autorizada.", 403))
        try:
            mounted(req)
            response = await call_next(req)
        except Denied as e:
            response = error(e.msg, e.status)
        except (TypeError, ValueError, KeyError, sqlite3.IntegrityError):
            response = error("Dados inválidos ou registro duplicado.", 400)
        except Exception:
            response = error(
                "Operação não confirmada. Consulte o histórico antes de repetir.", 503
            )
        return protect(response)

    def render_index(prefix):
        release = (root / "current").resolve(strict=True)
        if release.parent != (root / "releases").resolve() or not re.fullmatch(
            "[a-f0-9]{64}", release.name
        ):
            raise Denied()
        s = (release / "index.html").read_text()
        return Response(
            s.replace("<head>", f'<head><base href="{prefix}/releases/{release.name}/">', 1),
            media_type="text/html",
        )

    @app.get("/")
    def index(request: Request):
        return render_index("/gestor-admin" if mounted(request) else "")

    @app.get("/releases/{version}/{file}")
    def asset(version: str, file: str):
        types = {"app.js": "text/javascript", "styles.css": "text/css"}
        if file not in types or not re.fullmatch("[a-f0-9]{64}", version):
            raise Denied()
        return Response(
            (root / "releases" / version / file).read_bytes(), media_type=types[file]
        )

    @app.get("/health")
    def health():
        with closing(auth.dbopen(path)) as db:
            db.execute("SELECT count(*) FROM admins").fetchone()
        render_index("")
        return {"ok": True}

    @app.post("/api/{action}")
    async def api(action: str, request: Request):
        if action not in READ | WRITE | {"auth.login", "auth.loginPolicy"}:
            raise Denied()
        d = await payload(
            request,
            action in ("upgrade.preview", "upgrade.install"),
            2097152 if action.startswith("content.") else 65536,
        )
        return await run_in_threadpool(dispatch, action, d, request)

    def dispatch(action, d, req):
        with closing(auth.dbopen(path)) as db:
            if action == "auth.loginPolicy":
                return JSONResponse({"required": auth.login_totp_required(db)})
            if action == "auth.login":
                token = auth.login(db, key, d, client_ip(req))
                a = auth.session(db, token)
                auth.audit(db, a["name"], action, "ok")
                r = JSONResponse(auth.identity(a, key, token))
                r.set_cookie(
                    cookie,
                    token,
                    secure=secure,
                    httponly=True,
                    samesite="strict",
                    max_age=28800,
                )
                return r
            token = req.cookies.get(cookie, "")
            a = auth.session(db, token)
            info = auth.identity(a, key, token)
            actor = a["name"]
            if action != "auth.me" and not hmac.compare_digest(
                info["csrf"], req.headers.get("x-csrf", "")
            ):
                raise Denied()
            rid = req.headers.get("x-request-id", "")
            if action in WRITE:
                if (
                    a["role"] != "owner"
                    and action != "auth.revoke"
                    and not (
                        a["role"] == "operator"
                        and action
                        in {
                            "saas.plan",
                            "saas.company",
                            "saas.license",
                            "saas.post",
                            "saas.ticket",
                        }
                    )
                ):
                    raise Denied()
                if action != "auth.setLoginPolicy" and not info["fresh"]:
                    raise Denied("Confirme sua identidade para continuar.", 428)
                if action not in ("upgrade.preview", "upgrade.public_preview"):
                    rid = str(uuid.UUID(rid))
            try:
                if action == "auth.setLoginPolicy":
                    # Registrar a tentativa fora da transação que pode ser revertida.
                    db.execute("BEGIN IMMEDIATE")
                    auth.throttle(db, "login-policy:" + actor, 8)
                    db.commit()
                    out = auth.set_login_policy(db, key, token, d)
                elif action in ("pb.status", "pb.reconcile", "tenant.invite"):
                    if a["role"] != "owner":
                        raise Denied()
                    from . import pb_sync, invites

                    try:
                        if action == "pb.status":
                            out = pb_sync.status(db)
                        elif action == "pb.reconcile":
                            if not pb_sync.status(db)["enabled"] or not d.get(
                                "company_id"
                            ):
                                raise Denied("Sincronização indisponível.", 409)
                            out = pb_sync.reconcile(db, d["company_id"])
                        else:
                            out = invites.invite(db, key, d["company_id"], actor, rid)
                    except ValueError as e:
                        raise Denied(str(e), 400) from None
                elif action.startswith("upgrade."):
                    if action.startswith("upgrade.public_") and a["role"] != "owner":
                        raise Denied()
                    out = worker.call(
                        sock,
                        action[8:],
                        d if isinstance(d, bytes) else json.dumps(d).encode(),
                        req.headers.get("x-package-sha256", ""),
                        rid,
                        actor,
                    )
                    if "error" in out:
                        raise Denied(out["error"], 409)
                elif action.startswith("content."):
                    from . import content

                    try:
                        out = content.dispatch(db, key, actor, action, d, rid)
                    except content.ContentError as e:
                        raise Denied(str(e), 400)
                elif action == "payment.reconcile":
                    from . import payment

                    out = payment.reconcile(db, key, d["order_id"])
                elif action.startswith("saas."):
                    try:
                        if action == "saas.read" and d == {"report": "services"}:
                            from . import payment, notify

                            # Inventário local. Nenhuma chamada, descriptografia exibida ou baixa.
                            mode = os.getenv("GESTOR_MP_MODE", "")
                            if not (
                                mode == "sandbox"
                                or (
                                    mode == "live"
                                    and os.getenv("GESTOR_MP_APPROVED") == "YES"
                                )
                            ):
                                mode = "off"
                            out = {
                                "chat": os.getenv("GESTOR_AI_ENABLED") == "YES",
                                "checkout": mode,
                                "payment_configured": saas._table(db, "portal_orders")
                                and payment.enabled(db, key),
                                "notifications": {
                                    channel: notify.enabled(db, key, channel)
                                    for channel in ("smtp", "whatsapp", "telegram")
                                },
                            }
                        else:
                            out = saas.dispatch(db, key, actor, action, d, rid or None)
                            if action == "saas.read" and not d:
                                out["service_report"] = True
                    except ValueError as e:
                        raise Denied(str(e), 400)
                elif action in WRITE:
                    db.execute("BEGIN IMMEDIATE")
                    old = db.execute(
                        "SELECT action,result FROM operations WHERE actor=? AND id=?",
                        (actor, rid),
                    ).fetchone()
                    fp = hmac.digest(
                        key, (action + json.dumps(d, sort_keys=True)).encode(), "sha256"
                    ).hex()
                    if old:
                        if old[0] != fp:
                            raise Denied()
                        out = json.loads(old[1])
                    else:
                        out = auth.handle(db, key, a, token, action, d)
                        db.execute(
                            "INSERT INTO operations VALUES(?,?,?,?)",
                            (actor, rid, fp, json.dumps(out)),
                        )
                    db.commit()
                else:
                    out = auth.handle(db, key, a, token, action, d)
            except Exception:
                db.rollback()
                auth.audit(db, actor, action, "não confirmado")
                raise
            if action not in (
                "auth.me",
                "auth.audit",
                "auth.sessions",
                "auth.setLoginPolicy",
                "saas.read",
                "upgrade.status",
                "upgrade.public_status",
                "pb.status",
            ):
                auth.audit(db, actor, action, "ok")
            r = JSONResponse(out)
            if action in ("auth.logout", "auth.setLoginPolicy"):
                r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
            return r

    return app
