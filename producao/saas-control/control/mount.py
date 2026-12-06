"""Adaptador local para duas rotas fixas. O proxy TLS continua responsável pela raiz."""

import argparse
import asyncio
import re
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from ipaddress import ip_address

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from . import web, worker

ORIGIN = "https://gestor.hiperapps.online"
ADMIN = "/gestor-admin/"
PORTAL = "/gestor-saas/"
TENANT = re.compile(r"empresa/([a-z0-9][a-z0-9-]{1,28}[a-z0-9])(/.*)?")
TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}")
RESPONSE_HEADERS = (
    "content-type",
    "content-security-policy",
    "x-content-type-options",
    "referrer-policy",
    "x-frame-options",
    "permissions-policy",
    "cross-origin-resource-policy",
)


class Invalid(Exception):
    def __init__(self, status=400):
        self.status = status


def need(ok, status=400):
    if not ok:
        raise Invalid(status)


def single(headers, name):
    values = (
        headers.getlist(name) if hasattr(headers, "getlist") else headers.get_list(name)
    )
    need(len(values) <= 1)
    return values[0] if values else None


@dataclass(frozen=True)
class Target:
    admin: bool
    slug: str
    prefix: str
    path: str
    redirect: bool

    @property
    def webhook(self):
        return not self.admin and not self.slug and self.path == "/api/payment"

    def cookies(self, secure):
        # O prefixo __Host- exige Path=/ e por isso só é usado entre os serviços internos.
        if not self.admin and not self.slug:
            return None
        role = "admin" if self.admin else "panel"
        inner = "__Host-gestor_" + role if secure else "gestor_" + role + "_local"
        outer = (
            ("__Secure-" if secure else "")
            + "gestor_m_"
            + ("admin" if self.admin else "tenant_" + self.slug)
        )
        return outer, inner


def route(raw, method):
    need(len(raw) <= 512 and re.fullmatch(rb"/[a-zA-Z0-9._/-]*", raw), 404)
    path = raw.decode("ascii")
    admin = path == ADMIN[:-1] or path.startswith(ADMIN)
    need(admin or path == PORTAL[:-1] or path.startswith(PORTAL), 404)
    prefix, slug = (ADMIN if admin else PORTAL), ""
    tail = path[len(prefix) :]
    if not admin and tail.startswith("empresa/"):
        match = TENANT.fullmatch(tail)
        need(match, 404)
        slug = match[1]
        prefix += "empresa/" + slug + "/"
        tail = path[len(prefix) :]
    redirect = path == prefix[:-1]
    if method == "GET":
        if tail:
            allowed = (
                r"releases/[a-f0-9]{64}/(?:app[.]js|styles[.]css)"
                if admin
                else r"(?:assets/[a-zA-Z0-9_-]{1,160}[.](?:js|css|woff2|svg|png|webp)|marca/[0-9a-f]{64})"
            )
            need(re.fullmatch(allowed, tail), 404)
    else:
        need(method == "POST", 405)
        need(re.fullmatch(r"api/[a-z][a-zA-Z0-9_.-]{0,95}", tail), 404)
        need(not (slug and tail == "api/payment"), 404)
    return Target(admin, slug, prefix, "/" + tail, redirect)


def selected_cookie(headers, names):
    if names is None:
        return None
    outer, inner = names
    found = []
    for header in headers.getlist("cookie"):
        for field in header.split(";"):
            name, sep, value = field.strip().partition("=")
            if name == outer:
                need(sep and TOKEN.fullmatch(value))
                found.append(value)
    need(len(found) <= 1)
    return inner + "=" + found[0] if found else None


def set_session(response, value, target, secure):
    names = target.cookies(secure)
    need(names is not None, 502)
    outer, inner = names
    cookie = SimpleCookie()
    cookie.load(value)
    need(list(cookie) == [inner], 502)
    item = cookie[inner]
    age = item["max-age"]
    need(age in ("0", "28800" if target.admin else "3600"), 502)
    need(
        item["httponly"]
        and item["samesite"].lower() == "strict"
        and bool(item["secure"]) == secure,
        502,
    )
    options = {
        "path": target.prefix,
        "secure": secure,
        "httponly": True,
        "samesite": "strict",
    }
    if age == "0":
        response.delete_cookie(outer, **options)
    else:
        need(TOKEN.fullmatch(item.value), 502)
        response.set_cookie(outer, item.value, max_age=int(age), **options)


async def body(req, target):
    limit = 0
    if req.method == "POST":
        binary = target.admin and target.path in (
            "/api/upgrade.preview",
            "/api/upgrade.install",
        )
        large = target.path.startswith("/api/content.") or target.path == "/api/profile"
        limit = worker.MAX if binary else (2097152 if large else 65536)
        media = single(req.headers, "content-type") or ""
        need(
            media.split(";")[0].strip()
            == ("application/octet-stream" if binary else "application/json"),
            415,
        )
    need(single(req.headers, "content-encoding") in (None, "identity"), 415)
    length = single(req.headers, "content-length")
    if length is not None:
        need(re.fullmatch("[0-9]{1,12}", length))
        need(int(length) <= limit, 413)
    data = bytearray()
    async for chunk in req.stream():
        need(len(data) + len(chunk) <= limit, 413)
        data.extend(chunk)
    need(length is None or int(length) == len(data))
    return bytes(data)


def app_for(origin, admin_port=19371, portal_port=19372):
    parsed = web.origin_check(origin)
    secure = parsed.scheme == "https"
    if (
        origin != parsed.scheme + "://" + parsed.netloc
        or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?", parsed.netloc)
        or parsed.port == 0
        or admin_port == portal_port
        or any(
            type(p) is not int or not (1024 <= p <= 65535)
            for p in (admin_port, portal_port)
        )
    ):
        raise ValueError("Origem ou portas inválidas.")
    slots = asyncio.Semaphore(12)
    uploads = asyncio.Semaphore(2)

    async def forward(req):
        need(req.client and ip_address(req.client.host).is_loopback, 403)
        need(single(req.headers, "host") == parsed.netloc, 403)
        target = route(req.scope["raw_path"], req.method)
        query = req.scope.get("query_string", b"")
        need(
            len(query) <= 4096 and re.fullmatch(rb"[!-~]*", query) and b"#" not in query
        )
        incoming = single(req.headers, "origin")
        if req.method == "POST" and not target.webhook:
            need(incoming == origin, 403)
        else:
            need(incoming in (None, origin), 403)
        if target.redirect:
            return RedirectResponse(
                target.prefix + (("?" + query.decode("ascii")) if query else ""),
                status_code=308,
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
            )
        authority = (target.slug + "." if target.slug else "") + parsed.netloc
        ip = ip_address(single(req.headers, "x-gestor-client-ip") or req.client.host)
        headers = {
            "host": authority,
            "accept-encoding": "identity",
            "x-gestor-client-ip": str(ip),
            "x-gestor-mounted": "yes",
        }
        path = target.path
        if req.method == "POST":
            headers["content-type"] = single(req.headers, "content-type") or ""
            if target.webhook:
                path += "?" + query.decode("ascii")
                names = ("x-signature", "x-request-id")
            else:
                headers["origin"] = parsed.scheme + "://" + authority
                names = (
                    ("x-csrf", "x-request-id", "x-package-sha256")
                    if target.admin
                    else ("x-csrf", "x-request-id")
                )
                cookie = selected_cookie(req.headers, target.cookies(secure))
                if cookie:
                    headers["cookie"] = cookie
            for name in names:
                value = single(req.headers, name)
                if value is not None:
                    need(len(value) <= 512 and re.fullmatch("[ -~]+", value))
                    headers[name] = value
        content = await body(req, target)
        port = admin_port if target.admin else portal_port
        # Cliente sem jar compartilhado, variáveis de proxy, redirecionamentos ou repetição automática.
        async with (
            httpx.AsyncClient(
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(125, connect=3),
            ) as client,
            client.stream(
                req.method,
                f"http://127.0.0.1:{port}" + path,
                headers=headers,
                content=content,
            ) as result,
        ):
            need(
                200 <= result.status_code < 300 or 400 <= result.status_code < 600,
                502,
            )
            need(
                result.headers.get("content-encoding", "identity") == "identity",
                502,
            )
            data = bytearray()
            async for chunk in result.aiter_raw():
                need(len(data) + len(chunk) <= worker.MAX, 502)
                data.extend(chunk)
            outgoing = {
                name: result.headers[name]
                for name in RESPONSE_HEADERS
                if name in result.headers
            }
            outgoing["cache-control"] = "no-store"
            response = Response(
                bytes(data), status_code=result.status_code, headers=outgoing
            )
            value = single(result.headers, "set-cookie")
            if value is not None:
                set_session(response, value, target, secure)
            return response

    async def handle(req):
        try:
            pool = (
                uploads
                if req.scope["raw_path"]
                in (
                    b"/gestor-admin/api/upgrade.preview",
                    b"/gestor-admin/api/upgrade.install",
                )
                else slots
            )
            need(not pool.locked(), 503)
            async with pool, asyncio.timeout(155):
                return await forward(req)
        except Invalid as exc:
            status = exc.status
        except (ValueError, CookieError, UnicodeError):
            status = 400
        except Exception:  # noqa: BLE001 — falhas de transporte nunca expõem detalhes internos.
            status = 502
        return web.protect(
            JSONResponse(
                {"error": "Rota ou operação indisponível."}, status_code=status
            )
        )

    return Starlette(routes=[Route("/{path:path}", handle, methods=["GET", "POST"])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=ORIGIN)
    parser.add_argument("--port", type=int, default=19373)
    parser.add_argument("--admin-port", type=int, default=19371)
    parser.add_argument("--portal-port", type=int, default=19372)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.port in (
        args.admin_port,
        args.portal_port,
    ):
        parser.error("Escolha portas locais distintas e sem privilégios.")
    try:
        app = app_for(args.origin, args.admin_port, args.portal_port)
    except ValueError:
        parser.error("Confira origem e portas.")
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        access_log=False,
        proxy_headers=False,
        server_header=False,
    )


if __name__ == "__main__":
    main()
