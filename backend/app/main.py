"""FastAPI application entrypoint.

Two app shapes are needed by `uvicorn --reload`, so this module builds exactly ONE
application object at import time:

1. A single-file app for bare-metal dev (`uvicorn app.main:app`).
2. The same object, wrapped by the factory in `app/__init__` consumers, is reused by
   the tests via `TestClient(app)`.

Routers are registered in role order so that `/api/super/*` (platform) never shadows
`/api/admin/*` (one school): they are distinct prefixes, but keeping the order
explicit documents the privilege ladder.
"""
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, SessionLocal, engine
from app.invitations import router as invitations_router
from app.routers import (
    ai,
    auth,
    imports,
    slo_certification,
    licenses,
    papers,
    questions,
    review,
    school_admin,
    slo_tagging,
    analytics,
    super_admin,
    takedown,
    tier_b,
)
from app.seed import seed_all
from app.config import LOG_LEVEL

# One format for every module, written to stdout so the container runtime captures it.
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.config import CORS_ORIGINS, DATABASE_URL, IS_PRODUCTION
    from app.startup_guard import (check_database_passwords, check_database_url, check_schema_at_head,
                                   check_secrets)

    # Production refuses to start on an unsafe configuration, before it touches the database.
    check_secrets()
    check_database_url(DATABASE_URL)
    if not IS_PRODUCTION:
        # Development and tests build tables straight from the models. Production never does:
        # its schema comes from the migrations, and check_schema_at_head refuses an old schema.
        Base.metadata.create_all(bind=engine)
    # `create_all` builds tables, not constraints SQLAlchemy cannot express. The
    # append-only guard on the audit tables is one of those, so it is installed here
    # as well as in the migration — one definition in `app.append_only`, two callers,
    # so a development database is as protected as a migrated one (R-48).
    from app.append_only import install_guards

    with engine.begin() as conn:
        check_schema_at_head(conn)
        install_guards(conn)
    # Production never seeds at startup: its accounts are created deliberately with
    # `python -m app.seed`, with passwords from the environment.
    if IS_PRODUCTION:
        with SessionLocal() as db:
            check_database_passwords(db)
    else:
        with SessionLocal() as db:
            result = seed_all(db)
        print(f"[seed] {result}")
    app.state.cors_origins = CORS_ORIGINS
    yield


app = FastAPI(
    title="PaperDesk — PTB Paper Generator",
    version="0.6.0-slice6",
    description=(
        "Multi-tenant: SuperAdmin provisions schools, SchoolAdmins invite teachers by "
        "link, every read is scoped to the caller's school, and a teacher generates a "
        "Punjab BISE Class 9 Physics paper as a print-ready PDF. "
        "See docs/03-seed-content-strategy-FINAL.md for content licensing."
    ),
    lifespan=lifespan,
)

# Browser origins. Dev and tests: "*" when CORS_ORIGINS is empty. Production: only the origins listed
# in CORS_ORIGINS (for example the Vercel URL). Auth is a Bearer token, so credentials are not sent.
from app.config import CORS_ORIGINS as _CORS_ORIGINS, IS_PRODUCTION as _IS_PRODUCTION  # noqa: E402

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS or ([] if _IS_PRODUCTION else ["*"]),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(invitations_router)      # public: redeem an invite
app.include_router(questions.router)        # any school member (incl. Student stub)
from app.routers import library as _library_router  # noqa: E402  Phase C
app.include_router(_library_router.router)
from app.routers import saved_searches as _saved_searches_router  # noqa: E402  Phase D
app.include_router(_saved_searches_router.router)
from app.routers import omr as _omr_router  # noqa: E402  Phase E
app.include_router(_omr_router.router)
from app.routers import review_bulk as _review_bulk_router  # noqa: E402  Phase F
app.include_router(_review_bulk_router.router)
from app.routers import platform_review as _platform_review_router  # noqa: E402  R-53 (MEGA-TURN #5)
app.include_router(_platform_review_router.router)  # /api/super/review/* SuperAdmin, global drafts only
app.include_router(slo_certification.router)  # /api/questions/{id}/slos*  (Slice 8)
app.include_router(papers.router)           # Teacher+
app.include_router(school_admin.router)     # /api/admin/*  SchoolAdmin+
app.include_router(tier_b.router)           # /api/admin/tier-b/*, /api/admin/sources
app.include_router(imports.router)          # /api/questions/import/*  (template, preview, commit)
app.include_router(licenses.router)         # /api/licenses  (public licence record)
app.include_router(review.router)           # /api/admin/flags*  (the review queue)
app.include_router(analytics.router)        # /api/admin/analytics, /api/admin/duplicates (Slice 7)
app.include_router(slo_tagging.router)     # /api/admin/slo-tagging/*  (Package B review queue)
app.include_router(ai.router)               # /api/ai/*  (Slice 6: generation + draft review)
app.include_router(super_admin.router)      # /api/super/*  SuperAdmin only
app.include_router(takedown.router)         # /api/super/sources/*/purge|reinstate (Slice 2.5)


@app.get("/", tags=["meta"])
def root():
    return {"status": "ok", "service": "PaperDesk API", "version": "0.6.0-slice6"}


@app.get("/api/config", tags=["meta"])
def public_config() -> dict:
    """What the sign-in page may show before anyone is signed in.

    Demo accounts (with their passwords, for click-to-fill) are returned only when
    DEMO_ACCOUNTS_ENABLED. Outside development the list is empty, and the frontend shows an
    empty sign-in form. The passwords never reach a production client.
    """
    from app.config import APP_ENV, DEMO_ACCOUNTS_ENABLED, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD, \
        STUDENT_EMAIL, STUDENT_PASSWORD, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD, TEACHER_EMAIL, \
        TEACHER_PASSWORD

    demo = []
    if DEMO_ACCOUNTS_ENABLED:
        demo = [
            {"label": "Platform admin", "email": SUPER_ADMIN_EMAIL, "password": SUPER_ADMIN_PASSWORD,
             "note": "creates schools"},
            {"label": "School admin", "email": SCHOOL_ADMIN_EMAIL, "password": SCHOOL_ADMIN_PASSWORD,
             "note": "invites staff"},
            {"label": "Teacher", "email": TEACHER_EMAIL, "password": TEACHER_PASSWORD,
             "note": "generates papers"},
            {"label": "Student", "email": STUDENT_EMAIL, "password": STUDENT_PASSWORD,
             "note": "read-only"},
        ]
    return {"app_env": APP_ENV, "demo_accounts": demo}


@app.get("/api/health", tags=["meta"])
def health():
    """Liveness plus a database round trip. 503 when the database cannot answer `SELECT 1`.

    `schema_revision` is the migration the database is at; `schema_head` is the newest one shipped.
    They differ after a deploy that has not run its migrations yet.
    """
    from fastapi.responses import JSONResponse
    from sqlalchemy import text

    from app.config import APP_ENV
    from app.db_url import is_postgres

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            try:
                revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            except Exception:  # noqa: BLE001 - no alembic_version table yet
                revision = None
    except Exception:  # noqa: BLE001 - any failure to reach the database is a 503
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable", "slice": 6})
    from app.startup_guard import expected_schema_head

    head = expected_schema_head()
    return {"status": "ok", "database": "ok", "dialect": "postgresql" if is_postgres(str(engine.url))
            else "sqlite", "app_env": APP_ENV, "schema_revision": revision, "schema_head": head,
            "schema_current": revision == head, "slice": 6}
