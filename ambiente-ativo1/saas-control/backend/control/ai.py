"""Chat textual por empresa. Contratos de mensagens de ai_llm_common.js.
Nenhuma conversa fica no banco. Uma reserva consumida nunca é enviada novamente.
"""

import hashlib
import json
import os
import re
import time
from datetime import datetime

import httpx

from . import saas

ORIGINS = {
    "openai": "https://api.openai.com",
    "deepseek": "https://api.deepseek.com",
    "gemini": "https://generativelanguage.googleapis.com",
}
SYSTEM = "Responda em texto. Você não tem acesso a contas ou ferramentas. Não afirme ter realizado operações."
OFF = "Chat indisponível. Confira licença, plano e integração da empresa."
UNCERTAIN = "Resposta não confirmada. A reserva permanece na cota. Consulte o consumo do provedor antes de outra solicitação."
REPEATED = "Esta solicitação já foi reservada. Não houve reenvio. O histórico do texto não é armazenado."
SCHEMA = """
CREATE TABLE IF NOT EXISTS portal_ai_usage(
    company_id TEXT NOT NULL REFERENCES saas_companies(id),
    rid TEXT NOT NULL, month TEXT NOT NULL, at INTEGER NOT NULL,
    provider TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('reserved','answered','uncertain')),
    tokens INTEGER CHECK(tokens IS NULL OR tokens>=0),
    PRIMARY KEY(company_id,rid));
CREATE INDEX IF NOT EXISTS portal_ai_month ON portal_ai_usage(month,company_id);
"""


def init(db):
    if db.in_transaction:
        raise ValueError(OFF)
    db.executescript(SCHEMA)


def _now():
    return int(time.time())


def _month(ts):
    return datetime.fromtimestamp(ts, saas.SP).strftime("%Y-%m")


def _model(provider, config):
    if provider not in ORIGINS or config.get("url", "").rstrip("/") not in (
        "",
        ORIGINS[provider],
    ):
        return None
    model = config.get("model")
    return (
        model
        if isinstance(model, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}", model)
        else None
    )


def _license(db, cid, generation):
    if type(generation) is not int:
        raise ValueError(OFF)
    state = saas.license_state(db, cid, generation)
    if not state["allowed"]:
        raise ValueError(OFF)
    return state["ai_limit"]


def _counts(db, cid, generation, month):
    limit = _license(db, cid, generation)
    used = db.execute(
        "SELECT COUNT(*) FROM portal_ai_usage WHERE company_id=? AND month=?",
        (cid, month),
    ).fetchone()[0]
    providers = []
    if os.getenv("GESTOR_AI_ENABLED") == "YES" and (limit is None or used < limit):
        for provider, config in db.execute(
            "SELECT provider,config FROM saas_integrations WHERE company_id=? AND enabled=1 ORDER BY provider",
            (cid,),
        ):
            if _model(provider, json.loads(config)):
                providers.append(provider)
    return {"providers": providers, "used": used, "limit": limit}


def summary(db, company_id, generation):
    with saas._snapshot(db):
        return _counts(db, company_id, generation, _month(_now()))


def measurements(db, now):
    """Somente Superadmin. Soma de tokens informados, com denominador separado."""
    if not saas._table(db, "portal_ai_usage"):
        return []
    return [
        dict(r)
        for r in saas._rows(
            db,
            """SELECT company_id,COUNT(*) AS requests,
        SUM(tokens) AS tokens,COUNT(tokens) AS tokens_reported,
        SUM(CASE WHEN status!='answered' THEN 1 ELSE 0 END) AS uncertain
        FROM portal_ai_usage WHERE month=? GROUP BY company_id ORDER BY requests DESC,company_id""",
            (_month(now),),
        )
    ]


def _reserve(db, key, cid, generation, provider, rid):
    if db.in_transaction:
        raise ValueError(OFF)
    db.execute("BEGIN IMMEDIATE")
    try:
        now = _now()
        month = _month(now)
        available = _counts(db, cid, generation, month)
        if db.execute(
            "SELECT 1 FROM portal_ai_usage WHERE company_id=? AND rid=?", (cid, rid)
        ).fetchone():
            raise ValueError(REPEATED)
        if provider not in available["providers"]:
            raise ValueError(OFF)
        config = saas.get_integration(db, key, cid, provider)
        model, secret = _model(provider, config["config"]), config["secret"]
        if not model or not secret.isascii() or any(c.isspace() for c in secret):
            raise ValueError(OFF)
        db.execute(
            "INSERT INTO portal_ai_usage VALUES(?,?,?,?,?,'reserved',NULL)",
            (cid, rid, month, now, provider),
        )
        db.commit()
        return model, secret
    except BaseException:
        db.rollback()
        raise


def _before_send(db, key, cid, generation, provider, rid, model, secret):
    """Só desfaz a própria reserva quando ainda não houve tentativa de envio."""
    try:
        with saas._snapshot(db):
            limit = _license(db, cid, generation)
            config = saas.get_integration(db, key, cid, provider)
            month = _month(_now())
            reservation = db.execute(
                """SELECT 1 FROM portal_ai_usage WHERE company_id=? AND rid=? AND
                   month=? AND provider=? AND status='reserved'""",
                (cid, rid, month, provider),
            ).fetchone()
            if (
                not reservation
                or os.getenv("GESTOR_AI_ENABLED") != "YES"
                or config["secret"] != secret
                or _model(provider, config["config"]) != model
                or (limit is not None and db.execute(
                    "SELECT COUNT(*) FROM portal_ai_usage WHERE company_id=? AND month=?",
                    (cid, month),
                ).fetchone()[0] > limit)
            ):
                raise ValueError(OFF)
    except ValueError:
        db.execute(
            "DELETE FROM portal_ai_usage WHERE company_id=? AND rid=? AND status='reserved'",
            (cid, rid),
        )
        raise ValueError(OFF) from None


def _send(provider, model, secret, message):
    if provider == "gemini":
        path = "/v1beta/models/" + model + ":generateContent"
        headers = {"x-goog-api-key": secret}
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": message}]}],
            "generationConfig": {"maxOutputTokens": 1536},
        }
    else:
        path = "/v1/chat/completions" if provider == "openai" else "/chat/completions"
        headers = {"Authorization": "Bearer " + secret}
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": message},
            ],
            "stream": False,
            "max_completion_tokens" if provider == "openai" else "max_tokens": 1536,
        }
    with (
        httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client,
        client.stream(
            "POST", ORIGINS[provider] + path, headers=headers, json=payload
        ) as response,
    ):
        if response.status_code != 200:
            raise ValueError(UNCERTAIN)
        buf = bytearray()
        for part in response.iter_bytes():
            buf.extend(part)
            if len(buf) > 1_000_000:
                raise ValueError(UNCERTAIN)
    obj = json.loads(buf)
    if not isinstance(obj, dict):
        raise TypeError(UNCERTAIN)
    return obj


def _tokens(provider, obj):
    group, field = (
        ("usageMetadata", "totalTokenCount")
        if provider == "gemini"
        else ("usage", "total_tokens")
    )
    usage = obj.get(group)
    value = usage.get(field) if isinstance(usage, dict) else None
    return value if type(value) is int and 0 <= value <= 2_147_483_647 else None


def _answer(provider, obj):
    if provider == "gemini":
        candidate = obj["candidates"][0]
        parts = candidate["content"]["parts"]
        text = "\n".join(
            p["text"]
            for p in parts
            if not p.get("thought") and type(p.get("text")) is str
        )
    else:
        text = obj["choices"][0]["message"]["content"]
    return saas._s(text, 32_768, True, True)


def chat(db, key, company_id, generation, provider, message, rid):
    """Somente backend autenticado. Não guardar payload, resposta, chave ou exceção de transporte."""
    message = saas._s(message, 4000, True, True)
    if type(provider) is not str or provider not in ORIGINS:
        raise ValueError(OFF)
    if type(rid) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", rid):
        raise ValueError(OFF)
    rid = hashlib.sha256(rid.encode("ascii")).hexdigest()
    model, secret = _reserve(db, key, company_id, generation, provider, rid)
    _before_send(db, key, company_id, generation, provider, rid, model, secret)
    tokens, answer = None, None
    try:
        obj = _send(provider, model, secret, message)
        tokens = _tokens(provider, obj)
        candidate = _answer(provider, obj)
        if secret not in candidate:
            answer = candidate
    except (
        httpx.HTTPError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        # Qualquer falha após a reserva pode corresponder a uso no provedor.
        answer = None
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(
            """UPDATE portal_ai_usage SET status=?,tokens=?
                      WHERE company_id=? AND rid=? AND status='reserved'""",
            ("answered" if answer else "uncertain", tokens, company_id, rid),
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise
    if not answer:
        raise ValueError(UNCERTAIN)
    _license(db, company_id, generation)
    return {"answer": answer}
