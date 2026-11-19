"""결과를 메일로 알린다(.env 에 SMTP 설정이 있을 때만).

아무도 보지 않는 자동 실행이라, 실패를 알리지 않으면 며칠씩 글이 안 올라가도 모른다.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from .config import Config


def configured(cfg: Config) -> bool:
    return all(cfg.env.get(k, "").strip() for k in ("SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO"))


def send(cfg: Config, subject: str, body: str, attachments: list[Path] | None = None, *, required: bool = False) -> str:
    """보내고, 문제가 있으면 이유를 돌려준다(없으면 빈 글). 알림 실패로 프로그램이 죽으면 안 된다.

    required=True 면 메일 설정이 없을 때도 이유를 돌려준다(반자동 글은 메일이 곧 결과물이다).
    """
    if not configured(cfg):
        if required:
            return "메일 설정(SMTP_USER·SMTP_PASSWORD·EMAIL_TO)이 없어 글을 보낼 수 없습니다."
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
    for n, path in enumerate(attachments or [], 1):
        try:
            data = path.read_bytes()
        except OSError:
            return f"첨부할 사진이 없습니다: {path.name}"
        msg.add_attachment(data, maintype="image", subtype="jpeg", filename=f"사진{n}.jpg")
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
        return f"메일을 보내지 못했습니다: {e.__class__.__name__}"
    return ""
