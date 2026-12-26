"""Deployment-owned destinations. Never include trace content in notifications."""

import hmac
import ipaddress
import json
import os
import smtplib
import socket
import ssl
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit

import httpx

from apps.api.access import scoped


def webhook(url, body, secret, uid):
    target = urlsplit(url)
    host = target.hostname
    if (
        not secret
        or not host
        or target.scheme != "https"
        or target.port not in (443, None)
        or target.username
        or target.password
        or target.fragment
    ):
        raise ValueError("invalid destination")
    addresses = [
        ipaddress.ip_address(info[4][0])
        for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        raise ValueError("invalid destination")
    # Pin to the validated address and negotiate TLS for the configured name.
    endpoint = httpx.URL(url).copy_with(host=str(addresses[0]))
    signature = hmac.digest(secret.encode(), body, "sha256").hex()
    with httpx.Client(timeout=4, follow_redirects=False, trust_env=False) as client:
        client.post(
            endpoint,
            content=body,
            headers={
                "Host": host,
                "Content-Type": "application/json",
                "X-Tracely-Signature": signature,
                "Idempotency-Key": uid,
            },
            extensions={"sni_hostname": host},
        ).raise_for_status()


def notify(channel, body, uid):
    if channel == "local":
        return
    if channel == "webhook":
        webhook(os.environ["ALERT_WEBHOOK"], body, os.environ["ALERT_SIGNING_KEY"], uid)
        return
    if channel != "email":
        raise ValueError("invalid channel")
    message = EmailMessage()
    message["From"] = os.environ["ALERT_FROM"]
    message["To"] = os.environ["ALERT_TO"]
    message["Subject"] = "Tracely incident"
    message.set_content(body.decode())
    with smtplib.SMTP_SSL(
        os.environ["SMTP_HOST"], 465, context=ssl.create_default_context(), timeout=5
    ) as server:
        if os.getenv("SMTP_USER"):
            server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        server.send_message(message)


def dispatch(project):
    with scoped(project) as db:
        row = db.execute("""update deliveries set status='sending',attempts=attempts+1,due=now()+interval '1 minute'
          where id=(select id from deliveries where status in ('pending','sending') and due<=now() order by due for update skip locked limit 1)
          returning id,observed,state,channel,attempts""").fetchone()
    if not row:
        return
    uid, observed, state, channel, attempts = row
    body = json.dumps(
        {
            "id": str(uid),
            "time": observed.isoformat(),
            "state": state,
            "path": "/?"
            + urlencode(
                {
                    "project": project,
                    "from": (observed - timedelta(minutes=10)).isoformat(),
                    "until": observed.isoformat(),
                    **(
                        {"errors": "1"}
                        if state.split()[0] in ("open", "resolved", "tool_failures")
                        else {}
                    ),
                }
            ),
        }
    ).encode()
    try:
        if channel != "local" and project != os.getenv("ALERT_PROJECT"):
            raise ValueError("destination not configured")
        notify(channel, body, str(uid))
        status = "sent"
    except (OSError, httpx.HTTPError, KeyError, ValueError, smtplib.SMTPException):
        status = "failed" if attempts >= 5 else "pending"
    with scoped(project) as db:
        db.execute(
            "update deliveries set status=%s,due=now()+%s*interval '1 minute' where id=%s and attempts=%s",
            (status, 2 ** min(5, attempts), uid, attempts),
        )
