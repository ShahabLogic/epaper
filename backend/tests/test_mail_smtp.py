"""Phase C — invitation email over SMTP.

What is proven here:
- MAIL_ADAPTER=smtp is selected by the environment alone (a subprocess, so the real
  environment-to-adapter path is exercised without reloading config in this process).
- The invitation email contains the invite URL, built from APP_BASE_URL, and that URL carries the
  same token the API returned once at creation and that the preview endpoint accepts.
- The token is stored only as a SHA-256 hash, and the hash in the database is the hash of the
  token that was emailed.
- When a MailHog (or any local SMTP catcher) is running, the email arrives there. That check skips
  when nothing listens on the loopback SMTP port.

Containment: every SMTP connection in these tests is refused unless its host is loopback. No test
sends mail outside the sandbox.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
import uuid
from pathlib import Path

import pytest
from email import message_from_string
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import config, mailer
from app.config import SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD
from app.database import SessionLocal
from app.invitations import hash_token
from app.main import app
from app.models import Invitation

BACKEND = Path(__file__).resolve().parents[1]
LOOPBACK = {"127.0.0.1", "localhost"}
BASE_URL = "https://paperdesk.test"          # the public address the email must contain
URL_RE = re.compile(r"https://paperdesk\.test/invite/([A-Za-z0-9_\-]+)")
MAILHOG_SMTP_PORT = int(os.getenv("MAILHOG_SMTP_PORT", "1025"))
MAILHOG_API = os.getenv("MAILHOG_API", "http://127.0.0.1:8025")


class CapturingSMTP:
    """Stands in for smtplib.SMTP. Records messages in memory. Refuses non-loopback hosts."""

    sent: list = []

    def __init__(self, host, port, timeout=None):
        if host not in LOOPBACK:
            raise AssertionError(f"test refused to contact non-loopback SMTP host {host!r}")
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, *a, **k):
        pass

    def login(self, *a, **k):
        pass

    def send_message(self, msg):
        CapturingSMTP.sent.append(msg)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def school_admin(client):
    r = client.post("/api/auth/login",
                    json={"email": SCHOOL_ADMIN_EMAIL, "password": SCHOOL_ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def smtp_config(monkeypatch):
    """Configure the SMTP adapter the way production does, pointed at loopback only."""
    monkeypatch.setattr(config, "MAIL_ADAPTER", "smtp")
    monkeypatch.setattr(config, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(config, "SMTP_PORT", 2525)
    monkeypatch.setattr(config, "SMTP_USER", "")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "")
    monkeypatch.setattr(config, "SMTP_FROM", "PaperDesk <no-reply@paperdesk.test>")
    monkeypatch.setattr(config, "SMTP_TLS", False)
    monkeypatch.setattr(config, "APP_BASE_URL", BASE_URL)
    return config


@pytest.fixture
def captured(smtp_config, monkeypatch):
    CapturingSMTP.sent = []
    monkeypatch.setattr(mailer.smtplib, "SMTP", CapturingSMTP)
    return CapturingSMTP


def _invite(client, headers, email):
    r = client.post("/api/admin/invitations", headers=headers,
                    json={"email": email, "role": "teacher"})
    assert r.status_code == 201, r.text
    return r.json()


def _captured_message(sent, address):
    """The captured invitation to `address`, parsed. Fails if none was sent."""
    for m in sent:
        if m["To"] == address:
            return message_from_string(m.as_string())
    raise AssertionError(f"no invitation email was sent to {address}")


def _body(msg) -> str:
    return msg.get_payload(decode=True).decode("utf-8")


# --------------------------------------------------------------------------- adapter selection
def _adapter_name(env_overrides: dict) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("MAIL_ADAPTER", "SMTP_HOST")}
    env.update({"DATABASE_URL": "sqlite:////tmp/paperdesk_mail_env_probe.db"})
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c",
         "from app.mailer import get_mailer; print(get_mailer().name)"],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)


def test_smtp_adapter_swaps_via_env():
    """MAIL_ADAPTER alone decides the adapter; the default is the log-only adapter."""
    smtp = _adapter_name({"MAIL_ADAPTER": "smtp", "SMTP_HOST": "127.0.0.1"})
    assert smtp.returncode == 0, smtp.stderr
    assert smtp.stdout.strip() == "smtp"

    log = _adapter_name({"MAIL_ADAPTER": "log"})
    assert log.returncode == 0, log.stderr
    assert log.stdout.strip() == "log"

    default = _adapter_name({})
    assert default.returncode == 0, default.stderr
    assert default.stdout.strip() == "log", "the default must send nothing"


def test_smtp_without_a_host_fails_loudly(smtp_config, monkeypatch):
    """A misconfigured production mailer must not silently drop invitations."""
    monkeypatch.setattr(config, "SMTP_HOST", "")
    with pytest.raises(RuntimeError, match="SMTP_HOST"):
        mailer.get_mailer().send_invite(
            to="x@school.pk", invite_url=f"{BASE_URL}/invite/t", role="teacher",
            school_name="Demo School", expires_at=None)


# --------------------------------------------------------------------------- the email
def test_invite_email_contains_valid_url(client, school_admin, captured):
    address = f"invitee-{uuid.uuid4().hex[:10]}@school.pk"
    created = _invite(client, school_admin, address)

    msg = _captured_message(captured.sent, address)
    assert msg["From"] == "PaperDesk <no-reply@paperdesk.test>"
    assert msg["To"] == address
    assert "Demo School" in msg["Subject"]

    body = _body(msg)
    found = URL_RE.findall(body)
    assert found, f"no invite URL in the email body:\n{body}"
    token = found[0]
    assert token == created["token"], "the emailed token is not the token the API returned"
    assert f"{BASE_URL}/invite/{token}" in body

    # The link is live: the preview endpoint accepts exactly this token.
    preview = client.get(f"/api/invitations/{token}")
    assert preview.status_code == 200, preview.text
    assert preview.json()["email"] == address


def test_invite_email_link_matches_stored_token_hash(client, school_admin, captured):
    address = f"hashcheck-{uuid.uuid4().hex[:10]}@school.pk"
    _invite(client, school_admin, address)
    msg = _captured_message(captured.sent, address)
    token = URL_RE.findall(_body(msg))[0]

    db = SessionLocal()
    try:
        row = db.execute(
            select(Invitation).where(Invitation.email == address,
                                     Invitation.revoked_at.is_(None))
            .order_by(Invitation.id.desc())
        ).scalars().first()
        assert row is not None, "no invitation row was stored"
        assert row.token_hash == hash_token(token), (
            "the stored hash is not the SHA-256 of the emailed token")
        assert len(row.token_hash) == 64 and token not in row.token_hash
        for column, value in vars(row).items():
            if column.startswith("_"):
                continue
            assert value != token, f"the plaintext token is stored in column {column!r}"
            if isinstance(value, str):
                assert token not in value, f"the plaintext token leaks into column {column!r}"
    finally:
        db.close()


# --------------------------------------------------------------------------- a real catcher
def _mailhog_up() -> bool:
    try:
        urllib.request.urlopen(f"{MAILHOG_API}/api/v2/messages", timeout=2)
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _mailhog_up(),
                    reason="no MailHog on 127.0.0.1:8025 (docker run -d -p 127.0.0.1:1025:1025 "
                           "-p 127.0.0.1:8025:8025 mailhog/mailhog)")
def test_invite_email_arrives_in_mailhog(client, school_admin, smtp_config, monkeypatch):
    """The real SMTP adapter, unmodified, delivers to a local catcher and the email arrives."""
    monkeypatch.setattr(config, "SMTP_PORT", MAILHOG_SMTP_PORT)
    assert config.SMTP_HOST in LOOPBACK, "MailHog test must stay on loopback"
    address = f"mailhog-{uuid.uuid4().hex[:10]}@school.pk"
    created = _invite(client, school_admin, address)

    # MailHog stores messages asynchronously; poll briefly.
    import time
    deadline = time.time() + 10
    item = None
    while time.time() < deadline and item is None:
        with urllib.request.urlopen(f"{MAILHOG_API}/api/v2/messages", timeout=5) as r:
            data = json.loads(r.read())
        for it in data.get("items", []):
            tos = [f"{t['Mailbox']}@{t['Domain']}" for t in it["To"]]
            if address in tos:
                item = it
                break
        if item is None:
            time.sleep(0.5)
    assert item is not None, f"the invitation to {address} did not arrive in MailHog"

    body = item["Content"]["Body"].replace("=\r\n", "").replace("=\n", "")
    token = URL_RE.findall(body)[0]
    assert token == created["token"]
