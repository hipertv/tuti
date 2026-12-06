"""Preferências públicas do painel e alteração de senha pelo titular."""

import hashlib, io, json, re
from . import auth, saas, content


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS portal_marks(
        company_id TEXT PRIMARY KEY REFERENCES saas_companies(id), png BLOB NOT NULL, digest TEXT NOT NULL)""")


def info(db, c):
    value = {k: c[k] for k in ("name", "slug", "brand", "color")}
    row = db.execute(
        "SELECT digest FROM portal_marks WHERE company_id=?", (c["id"],)
    ).fetchone()
    value["logo"] = row[0] if row else ""
    value["revision"] = hashlib.sha256(
        json.dumps(value, sort_keys=True).encode()
    ).hexdigest()
    return value


def image(db, c, version):
    if c and re.fullmatch("[a-f0-9]{64}", version):
        row = db.execute(
            "SELECT png FROM portal_marks WHERE company_id=? AND digest=?",
            (c["id"], version),
        ).fetchone()
        if row:
            return row[0]
    raise auth.Denied("Imagem indisponível.", 404)


def save(db, cid, d):
    saas._fields(d, ("brand", "color", "revision", "logo", "remove"))
    c = saas.company(db, cid)
    if d["revision"] != info(db, c)["revision"]:
        raise auth.Denied("A identidade foi alterada. Atualize a página.", 409)
    color = d["color"]
    if (
        not re.fullmatch("#[a-fA-F0-9]{6}", color)
        or type(d["remove"]) is not bool
        or (d["remove"] and d.get("logo"))
    ):
        raise auth.Denied("Confira a cor e o logotipo.", 400)
    if d["remove"]:
        db.execute("DELETE FROM portal_marks WHERE company_id=?", (cid,))
    elif d.get("logo"):
        try:
            im = content.logo_image(d["logo"])
        except content.ContentError as e:
            raise auth.Denied(str(e), 400) from None
        im.info.clear()
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png = buf.getvalue()
        db.execute(
            "INSERT INTO portal_marks VALUES(?,?,?) ON CONFLICT(company_id) DO UPDATE SET png=excluded.png,digest=excluded.digest",
            (cid, png, hashlib.sha256(png).hexdigest()),
        )
    data = json.loads(
        db.execute("SELECT data FROM saas_companies WHERE id=?", (cid,)).fetchone()[0]
    )
    data.update(brand=saas._s(d["brand"], 120, False), color=color)
    db.execute("UPDATE saas_companies SET data=? WHERE id=?", (json.dumps(data), cid))
    return {"ok": True}


def change_password(db, cid, d):
    saas._fields(d, ("current", "password", "confirmation"))
    auth.throttle(db, "password-change:" + cid, 6)
    row = db.execute(
        "SELECT pw FROM portal_users WHERE company_id=?", (cid,)
    ).fetchone()
    if not row or not auth.matches(d.get("current"), row[0]):
        auth.audit(db, "empresa/" + cid, "portal.password", "não confirmado")
        db.commit()
        raise auth.Denied("Confira a senha atual.", 400)
    if (
        not d.get("password")
        or d["password"] != d.get("confirmation")
        or d["password"] == d["current"]
    ):
        raise auth.Denied("Use outra senha e confira a confirmação.", 400)
    db.execute(
        "UPDATE portal_users SET pw=? WHERE company_id=?",
        (auth.password(d["password"]), cid),
    )
    db.execute("DELETE FROM portal_sessions WHERE company_id=?", (cid,))
    auth.audit(db, "empresa/" + cid, "portal.password", "ok")
    db.commit()
    return {"ok": True}
