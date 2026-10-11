"""Turn whatever DATABASE_URL a host hands us into the form this app uses.

Hosts disagree on the scheme:
* Neon, Heroku-style and most PaaS consoles give `postgres://...` or `postgresql://...`.
* SQLAlchemy needs the driver named: `postgresql+psycopg://...` (psycopg 3, which requirements.txt ships).

Rules (MEGA production turn, Phase 4):
1. `postgres://` and `postgresql://` are rewritten to `postgresql+psycopg://`. Anything already naming a
   driver is left alone.
2. `sslmode` is kept as given. Neon needs `?sslmode=require`; psycopg reads it straight from the URL.
3. In production (APP_ENV=production) a PostgreSQL URL with no `sslmode` gets `sslmode=require`, so a
   copy-pasted URL never talks to the database in clear text.
4. SQLite URLs are returned unchanged. Production refuses them in app/startup_guard.py.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_PG_PREFIXES = ("postgres://", "postgresql://")
_PSYCOPG = "postgresql+psycopg://"


def normalize_database_url(url: str, *, app_env: str = "development") -> str:
    url = (url or "").strip()
    if url.startswith(_PG_PREFIXES):
        url = _PSYCOPG + url.split("://", 1)[1]
    if url.startswith(_PSYCOPG) and app_env == "production":
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        if "sslmode" not in query:
            query["sslmode"] = "require"
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url


def is_postgres(url: str) -> bool:
    return url.startswith(("postgresql", "postgres"))


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")
