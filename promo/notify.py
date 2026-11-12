"""결과를 메일로 알린다(.env 에 SMTP 설정이 있을 때만).

아무도 보지 않는 자동 실행이라, 실패를 알리지 않으면 며칠씩 글이 안 올라가도 모른다.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from .config import Config


def configured(cfg: Config) -> bool:
    return all(cfg.env.get(k, "").strip() for k in ("SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO"))


def send(cfg: Config, subject: str, body: str) -> str:
    """보내고, 문제가 있으면 이유를 돌려준다(없으면 빈 글). 알림 실패로 프로그램이 죽으면 안 된다."""
    if not configured(cfg):
        return ""
    host = cfg.env.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    try:
        port = int(cfg.env.get("SMTP_PORT", "465") or 465)
    except ValueError:
        port = 465
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.env["SMTP_USER"]
    msg["To"] = cfg.env["EMAIL_TO"]
    msg.set_content(body)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
                s.login(cfg.env["SMTP_USER"], cfg.env["SMTP_PASSWORD"])
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(cfg.env["SMTP_USER"], cfg.env["SMTP_PASSWORD"])
                s.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        return f"알림 메일을 보내지 못했습니다: {e.__class__.__name__}"
    return ""
