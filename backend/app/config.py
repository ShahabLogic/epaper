"""Slice 1 settings. Kept deliberately small — no pydantic-settings dependency needed."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
PROJECT_ROOT = BASE_DIR.parent                             # repo root

# --- Environment ----------------------------------------------------------------
# One switch decides what this process is allowed to do. development: demo accounts and
# click-to-fill are offered, the seed runs at startup. test: a temporary database, no demo
# accounts. production: no demo accounts, no seed at startup, and the app refuses to start
# with a default secret or a default password (see app/startup_guard.py).
def _env(name: str, default: str) -> str:
    """Environment value, where a blank variable counts as unset (so an empty line in .env keeps the default)."""
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value


APP_ENV = _env("APP_ENV", "development").strip().lower()
if APP_ENV not in ("development", "test", "production"):
    raise RuntimeError(f"APP_ENV must be development, test or production; got {APP_ENV!r}")
IS_PRODUCTION = APP_ENV == "production"
DEMO_ACCOUNTS_ENABLED = APP_ENV == "development"  # owner decision: dev-only demo

# --- Database ---------------------------------------------------------------------
# dev.db is the owner's working database. Tests never open it (tests/conftest.py sets
# PAPERDESK_TEST and points DATABASE_URL at a temporary file; the guard below refuses dev.db).
DEV_DB_PATH = BASE_DIR / "dev.db"
from app.db_url import normalize_database_url  # noqa: E402  (stdlib-only module, no import cycle)

DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL") or f"sqlite:///{DEV_DB_PATH}", app_env=APP_ENV)
if os.getenv("PAPERDESK_TEST") and DATABASE_URL == f"sqlite:///{DEV_DB_PATH}":
    raise RuntimeError("Tests must never open dev.db. Set DATABASE_URL to a temporary file.")

#: Browser origins allowed to call the API. Comma-separated, e.g. https://paperdesk.vercel.app.
#: Empty means "*" outside production (dev and tests). Production with no value gets no CORS
#: origins, so a browser on another site cannot call the API until the owner sets this.
# Logging goes to stdout. Valid: DEBUG, INFO, WARNING, ERROR (default INFO).
LOG_LEVEL = _env("LOG_LEVEL", "INFO").strip().upper()
CORS_ORIGINS = [o.strip() for o in _env("CORS_ORIGINS", "").split(",") if o.strip()]

# The passwords every shipped copy of this code has used. Production refuses any of them.
KNOWN_DEV_PASSWORDS = frozenset({"super123", "principal123", "physics123", "student123"})

# --- Seed accounts. --- Slice 2 has real roles + an invite flow, but these three are
# --- seeded so the whole flow is clickable without an SMTP server. ---
SUPER_ADMIN_EMAIL = _env("SUPER_ADMIN_EMAIL", "super@paperdesk.pk")
SUPER_ADMIN_PASSWORD = _env("SUPER_ADMIN_PASSWORD", "" if IS_PRODUCTION else "super123")
SUPER_ADMIN_NAME = _env("SUPER_ADMIN_NAME", "Platform Owner")

DEMO_SCHOOL_NAME = _env("DEMO_SCHOOL_NAME", "Demo School")
DEMO_SCHOOL_SLUG = _env("DEMO_SCHOOL_SLUG", "demo-school")

SCHOOL_ADMIN_EMAIL = _env("SCHOOL_ADMIN_EMAIL", "principal@school.pk")
SCHOOL_ADMIN_PASSWORD = _env("SCHOOL_ADMIN_PASSWORD", "" if IS_PRODUCTION else "principal123")
SCHOOL_ADMIN_NAME = _env("SCHOOL_ADMIN_NAME", "Demo Principal")

TEACHER_EMAIL = _env("SLICE1_TEACHER_EMAIL", "teacher@school.pk")
TEACHER_PASSWORD = _env("SLICE1_TEACHER_PASSWORD", "" if IS_PRODUCTION else "physics123")
TEACHER_NAME = _env("SLICE1_TEACHER_NAME", "Demo Teacher")

STUDENT_EMAIL = _env("STUDENT_EMAIL", "student@school.pk")
STUDENT_PASSWORD = _env("STUDENT_PASSWORD", "" if IS_PRODUCTION else "student123")
STUDENT_NAME = _env("STUDENT_NAME", "Demo Student")

# --- second school, seeded ONLY so the cross-tenant isolation test is meaningful ---
OTHER_SCHOOL_NAME = _env("OTHER_SCHOOL_NAME", "Second School")
OTHER_SCHOOL_SLUG = _env("OTHER_SCHOOL_SLUG", "second-school")
OTHER_SCHOOL_ADMIN_EMAIL = _env("OTHER_SCHOOL_ADMIN_EMAIL", "principal@second.pk")
OTHER_TEACHER_EMAIL = _env("OTHER_TEACHER_EMAIL", "teacher@second.pk")
OTHER_TEACHER_PASSWORD = _env("OTHER_TEACHER_PASSWORD", "" if IS_PRODUCTION else "physics123")

# --- Tier B liability disclaimer -------------------------------------------------
# Confirmed spec (2026-10-07): enabling the Tier B pool requires the SchoolAdmin to
# accept this disclaimer on screen. The acceptance is logged with user_id, school_id,
# timestamp, IP, user_agent and the version below. CHANGING THE TEXT REQUIRES A NEW
# VERSION — schools that accepted v1 must re-accept before Tier B stays enabled.
TIER_B_DISCLAIMER_VERSION = _env("TIER_B_DISCLAIMER_VERSION", "1.0")
TIER_B_DISCLAIMER_TITLE = "Enable Tier B question pool — liabilities you are accepting"
TIER_B_DISCLAIMER_TEXT = _env("TIER_B_DISCLAIMER_TEXT",
    "The Tier B pool contains questions from third-party MCQ websites. These are NOT "
    "board-verified. The CC-BY-4.0 licence covers the dataset packaging; it does not "
    "confirm the underlying question text.\n\n"
    "By enabling this pool for your school you confirm that: (1) this school has the "
    "right to use these questions for its own internal assessment; (2) you accept "
    "responsibility for their accuracy and for how they are used; (3) questions drawn "
    "from this pool will be marked as third-party and not board-verified wherever they "
    "appear, including on printed papers; and (4) this setting is per-school, "
    "reversible at any time, and never shared with other schools.\n\n"
    "Every enable and disable is recorded with your user id, school, time, IP address "
    "and browser, together with this disclaimer version.",
)

# --- invitations ---
INVITE_EXPIRE_HOURS = int(_env("INVITE_EXPIRE_HOURS", "72"))   # configurable, default 72h
# Public base URL for invite links. Leave blank to derive it from the request
# (correct behind any proxy / preview host). Never hardcode localhost in a token.
APP_BASE_URL = _env("APP_BASE_URL", "").rstrip("/")

# --- mail ---
MAIL_ADAPTER = _env("MAIL_ADAPTER", "log")     # log | smtp  <- one-line swap
SMTP_HOST = _env("SMTP_HOST", "")
SMTP_PORT = int(_env("SMTP_PORT", "587"))
SMTP_USER = _env("SMTP_USER", "")
SMTP_PASSWORD = _env("SMTP_PASSWORD", "")
SMTP_FROM = _env("SMTP_FROM", "")
SMTP_TLS = _env("SMTP_TLS", "true").lower() != "false"

# A default signing key is a forgery key. Outside production the dev key is used so the
# demo works; in production JWT_SECRET must be supplied (startup_guard refuses otherwise).
DEV_JWT_SECRET = "slice1-dev-secret-do-not-use-in-production"
JWT_SECRET = _env("JWT_SECRET", "" if IS_PRODUCTION else DEV_JWT_SECRET)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(_env("JWT_EXPIRE_MINUTES", "480"))

SEED_DIR = BASE_DIR / "seed_data"
PDF_DIR = BASE_DIR / "app" / "pdf"
TEMPLATE_DIR = PDF_DIR / "templates"
FONT_DIR = PDF_DIR / "fonts"

# --- attribution (binding requirement; see docs/03-seed-content-strategy-FINAL.md §3.3) ---
TIER_A_FOOTER_ATTRIBUTION = (
    "Contains questions from UrduMMLU (CC-BY-4.0). See /licenses/urdummlu."
)
#: How the Tier A dataset is named in prose, written once so a rename cannot leave a
#: second copy behind in an exporter (R-41).
TIER_A_DATASET_LABEL = "UrduMMLU (CC-BY-4.0)"
SCHOOL_NAME_PLACEHOLDER = _env("SLICE1_SCHOOL_NAME", "[ SCHOOL / ACADEMY NAME ]")

# --- Slice 6: AI generation — provider-agnostic ---------------------------------
# Nothing here is a credential. The adapter reads the key from the environment at
# call time, so a key is never written to the database, a log line, or a response.
#
# AI_PROVIDER=offline  -> deterministic, no network, no key, reproducible in tests.
# AI_PROVIDER=openai   -> any OpenAI-compatible Chat Completions endpoint:
#                         OpenAI, Gemini's compat gateway, Groq, Together, or a
#                         school's own Ollama/vLLM. Point AI_BASE_URL at it and go.
AI_PROVIDER = _env("AI_PROVIDER", "offline").strip().lower()

AI_BASE_URL = _env("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
AI_MODEL = _env("AI_MODEL", "gpt-4o-mini")
# The judge is deliberately a *different* setting: the pipeline's whole point is that
# the model checking the work is not the model that did it.
AI_JUDGE_MODEL = _env("AI_JUDGE_MODEL", "")
AI_TIMEOUT_SECONDS = float(_env("AI_TIMEOUT_SECONDS", "60"))
AI_TEMPERATURE = float(_env("AI_TEMPERATURE", "0.7"))

#: A generation is rejected, not silently kept, when its nearest neighbour in the
#: bank scores at or above this. See risk register R-37.
AI_DEDUPE_THRESHOLD = float(_env("AI_DEDUPE_THRESHOLD", "0.55"))
