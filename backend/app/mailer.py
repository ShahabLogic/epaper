"""Invite email delivery, behind a one-line-swappable interface.

The sandbox has no SMTP, so the default adapter is `LogOnlyMailer`: invites are
still fully functional (the link is surfaced in the admin UI), nothing is emailed.
On the single-host VPS deployment this becomes real email by setting

    MAIL_ADAPTER=smtp

in the root .env — one line, no business-logic change. `SmtpMailer` uses only the
standard library so the swap adds no dependency to the image.
"""
from __future__ import annotations

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Protocol

from app import config

log = logging.getLogger("app.mailer")


class InviteMailer(Protocol):
    """The only thing the invitation service is allowed to know about email."""

    def send_invite(
        self,
        *,
        to: str,
        invite_url: str,
        role: str,
        school_name: str,
        expires_at: datetime | None,
        invited_by: str = "",
    ) -> None: ...


def render_invite_body(
    *, invite_url: str, role: str, school_name: str, expires_at: datetime | None
) -> str:
    who = "a school administrator" if role == "school_admin" else "a teacher"
    expiry = expires_at.strftime("%d %b %Y, %H:%M UTC") if expires_at else "soon"
    return (
        f"You have been invited to join {school_name} as {who}.\n\n"
        f"Set your password here:\n{invite_url}\n\n"
        f"This link expires on {expiry} and can only be used once.\n"
        f"If you were not expecting this invitation you can ignore this email.\n"
    )


class LogOnlyMailer:
    """Default in the sandbox: records the invite, sends nothing."""

    name = "log"

    def send_invite(self, *, to, invite_url, role, school_name, expires_at, invited_by=""):
        log.info(
            "[invite] adapter=log to=%s role=%s school=%r url=%s expires=%s",
            to, role, school_name, invite_url, expires_at,
        )


class SmtpMailer:
    """Production adapter. Standard library only.

    Config: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_TLS.
    """

    name = "smtp"

    def __init__(self) -> None:
        self.host = config.SMTP_HOST
        self.port = config.SMTP_PORT
        self.user = config.SMTP_USER
        self.password = config.SMTP_PASSWORD
        self.sender = config.SMTP_FROM or config.SMTP_USER
        self.use_tls = config.SMTP_TLS

    def send_invite(self, *, to, invite_url, role, school_name, expires_at, invited_by=""):
        if not self.host:
            raise RuntimeError("MAIL_ADAPTER=smtp but SMTP_HOST is not configured")

        msg = EmailMessage()
        msg["Subject"] = f"Invitation to {school_name}"
        msg["From"] = self.sender
        msg["To"] = to
        msg.set_content(
            render_invite_body(
                invite_url=invite_url, role=role, school_name=school_name, expires_at=expires_at
            )
        )
        with smtplib.SMTP(self.host, self.port, timeout=20) as smtp:
            if self.use_tls:
                smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)
        log.info("[invite] adapter=smtp to=%s role=%s school=%r", to, role, school_name)


def get_mailer() -> InviteMailer:
    """One-line swap: MAIL_ADAPTER=log (sandbox) | smtp (production)."""
    if config.MAIL_ADAPTER.lower() == "smtp":
        return SmtpMailer()
    return LogOnlyMailer()
