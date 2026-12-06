"""Entrega de verificação. Nenhum código, endereço ou corpo é registrado em log."""

import os, re, smtplib, ssl, ipaddress, socket
from urllib.parse import urlsplit, quote
from email.message import EmailMessage
import httpx
from . import saas


def config(db, key, channel):
    provider = {"smtp": "smtp", "whatsapp": "evolution", "telegram": "telegram"}[
        channel
    ]
    item = saas.get_integration(db, key, "", provider)
    c = item["config"]
    if channel == "whatsapp" and (not c.get("url") or not c.get("instance")):
        raise ValueError()
    if channel != "telegram":
        host = c["host"] if channel == "smtp" else urlsplit(c["url"]).hostname
        if host not in os.getenv("GESTOR_NOTIFY_HOSTS", "").split(","):
            raise ValueError()
    return item


def enabled(db, key, channel):
    try:
        config(db, key, channel)
        return True
    except (KeyError, ValueError):
        return False


def send(db, key, channel, target, message):
    item = config(db, key, channel)
    c, k = item["config"], item["secret"]
    if channel != "telegram":
        host = c["host"] if channel == "smtp" else urlsplit(c["url"]).hostname
        if not all(
            ipaddress.ip_address(x[4][0]).is_global
            for x in socket.getaddrinfo(host, None)
        ):
            raise ValueError()
    if channel == "smtp":
        port = int(c["port"])
        if port not in (465, 587):
            raise ValueError()
        msg = EmailMessage()
        msg["Subject"] = "Acesso ao Gestor"
        msg["From"] = c["sender"]
        msg["To"] = target
        msg.set_content(message)
        ctx = ssl.create_default_context()
        with (
            smtplib.SMTP_SSL(host, port, timeout=12, context=ctx)
            if port == 465
            else smtplib.SMTP(host, port, timeout=12)
        ) as smtp:
            if port == 587:
                smtp.starttls(context=ctx)
            smtp.login(c["user"], k)
            if smtp.send_message(msg):
                raise ValueError()
        return
    if channel == "telegram":
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", k):
            raise ValueError()
        url = "https://api.telegram.org/bot" + k + "/sendMessage"
        body = {"chat_id": target, "text": message, "disable_web_page_preview": True}
        headers = {}
    else:
        url = (
            c["url"].rstrip("/") + "/message/sendText/" + quote(c["instance"], safe="")
        )
        body = {"number": target, "text": message, "linkPreview": False}
        headers = {"apikey": k}
    with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        res = client.post(url, json=body, headers=headers)
        res.raise_for_status()
        obj = res.json()
        if channel == "telegram" and obj.get("ok") is not True:
            raise ValueError()
        if channel == "whatsapp" and not (obj.get("key") or {}).get("id"):
            raise ValueError()
