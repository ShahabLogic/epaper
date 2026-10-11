"""Migration tests.

The promise made to existing installs is: run `alembic upgrade head` on a Slice 1
database and everything still works, with your data adopted by "Demo School".
That promise is checked here rather than asserted in a README.
"""
import os
import sqlalchemy as sa
import sys
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def _config(db_url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = db_url
    return cfg


@pytest.fixture()
def db_url():
    """A throwaway database, and a clean import state for whatever runs next.

    `app.database` binds its engine at import time, so a test that imports it against
    a temporary URL must undo that afterwards or the following test modules inherit a
    deleted database. Also note that pytest collects this file first.
    """
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    url = f"sqlite:///{tmp.name}"
    previous = os.environ.get("DATABASE_URL")
    yield url

    os.environ.pop("ALEMBIC_DATABASE_URL", None)
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    # Drop the package too, not just its submodules: leaving `app` behind would let
    # later imports rebind `from app import config` to a stale module object that
    # monkeypatching can no longer reach (this bit us once).
    for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    try:
        os.unlink(tmp.name)
    except OSError:
        pass


def test_upgrade_head_matches_the_models(db_url):
    """`alembic upgrade head` on an empty database produces the model schema."""
    command.upgrade(_config(db_url), "head")

    engine = sa.create_engine(db_url)
    actual = set(sa.inspect(engine).get_table_names())

    os.environ["DATABASE_URL"] = db_url
    # Drop the package too, not just its submodules: leaving `app` behind would let
    # later imports rebind `from app import config` to a stale module object that
    # monkeypatching can no longer reach (this bit us once).
    for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from app.database import Base  # noqa: E402  (re-imported against the temp DB)

    expected = set(Base.metadata.tables)
    assert expected <= actual, f"migration is missing tables: {expected - actual}"
    assert "teachers" not in actual, "the Slice 1 table must be renamed, not left behind"

    for name, table in Base.metadata.tables.items():
        migrated = {c["name"] for c in sa.inspect(engine).get_columns(name)}
        missing = {c.name for c in table.columns} - migrated
        assert not missing, f"{name} missing columns {missing}"


def test_slice1_database_upgrades_and_is_adopted_by_demo_school(db_url):
    """The headline promise: an existing Slice 1 install keeps working."""
    cfg = _config(db_url)
    command.upgrade(cfg, "0001_slice1_baseline")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO schools (id, name, enable_tier_b_pool) VALUES (1, '[ SCHOOL ]', 0)"
        ))
        conn.execute(sa.text(
            "INSERT INTO teachers (id, school_id, email, full_name, hashed_password, role) "
            "VALUES (1, 1, 'old@teacher.pk', 'Old Teacher', 'x', 'teacher')"
        ))
        conn.execute(sa.text(
            "INSERT INTO questions (id, code, class_level, subject, chapter_no, item_type, language,"
            " difficulty, bloom_level, marks, source_dataset, license, attribution_text, ingested_at,"
            " source_type, status, tier) VALUES (1, 'Q-1', 9, 'Physics', 1, 'mcq', 'en', 'medium', 1, 1,"
            " 'd', 'CC', 'a', '2026-01-01T00:00:00+00:00', 'authored', 'approved', 'C')"
        ))
        conn.execute(sa.text(
            "INSERT INTO board_patterns (id, code, board, class_level, subject, name, total_marks,"
            " duration_minutes, practical_marks, version, status) "
            "VALUES (1, 'P-1', 'Punjab BISE', 9, 'Physics', 'Old', 60, 150, 10, 1, 'provisional')"
        ))
        conn.execute(sa.text(
            "INSERT INTO papers (id, code, school_id, teacher_id, pattern_id, title_en, class_level,"
            " subject, duration_minutes, total_marks, school_name, show_answer_key, shuffle_seed) "
            "VALUES (1, 'PP-1', 1, 1, 1, 'T', 9, 'Physics', 150, 60, 'Old School', 1, 42)"
        ))

    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        users = conn.execute(sa.text("SELECT email, role, school_id, is_active FROM users")).fetchall()
        assert len(users) == 1, "the old teacher row must survive the rename"
        assert users[0][0] == "old@teacher.pk" and users[0][1] == "teacher"
        assert users[0][3] in (1, True), "is_active must default to true"

        school = conn.execute(sa.text("SELECT id, name, slug FROM schools")).fetchone()
        assert school[1] == "Demo School", "the old school row becomes Demo School"
        assert school[2] == "demo-school"

        assert conn.execute(sa.text("SELECT school_id FROM users")).scalar() == school[0]
        assert conn.execute(sa.text("SELECT school_id FROM papers")).scalar() == school[0], \
            "existing papers belong to Demo School"
        assert conn.execute(sa.text("SELECT school_id FROM questions")).scalar() is None, \
            "the shared question bank stays global (school_id NULL)"
        assert conn.execute(sa.text("SELECT school_id FROM board_patterns")).scalar() is None, \
            "board patterns stay global"
        assert conn.execute(sa.text("SELECT created_by FROM papers")).scalar() == 1, \
            "teacher_id becomes created_by with the same value"

        # the new columns exist and carry their defaults
        pat = conn.execute(sa.text("SELECT scheme_status FROM board_patterns")).scalar()
        assert pat == "provisional", "pre-existing patterns are not silently claimed as current"


def test_downgrade_returns_to_the_baseline(db_url):
    cfg = _config(db_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0001_slice1_baseline")

    engine = sa.create_engine(db_url)
    tables = set(sa.inspect(engine).get_table_names())
    assert "teachers" in tables and "users" not in tables
    assert "invitations" not in tables and "audit_log" not in tables
    cols = {c["name"] for c in sa.inspect(engine).get_columns("questions")}
    assert "school_id" not in cols


def test_tier_b_migration_upgrades_and_defaults_off(db_url):
    """A Slice 2 install upgrades in place and stays OFF — never silently enabled."""
    cfg = _config(db_url)
    command.upgrade(cfg, "0002_slice2_multitenancy")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        # 0002 already creates "Demo School" for adoption; this test only needs to add
        # a user so the consent table's FK has something real to point at.
        school_id = conn.execute(sa.text("SELECT id FROM schools ORDER BY id LIMIT 1")).scalar()
        assert school_id is not None, "0002 must leave Demo School in place"
        conn.execute(
            sa.text(
                "INSERT INTO users (id, school_id, email, full_name, hashed_password, role) "
                "VALUES (1, :sid, 'a@b.pk', 'A', 'x', 'school_admin')"
            ),
            {"sid": school_id},
        )

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT enable_tier_b_pool, tier_b_disclaimer_version, tier_b_accepted_at FROM schools"
        )).fetchone()
        assert row[0] in (0, False), "Tier B must stay OFF for existing schools"
        assert row[1] is None and row[2] is None

        tables = set(sa.inspect(engine).get_table_names())
        assert {"tier_b_consents", "tier_b_usage", "pattern_baskets"} <= tables

        # the consent table records who, when, from where, and to which wording
        cols = {c["name"] for c in sa.inspect(engine).get_columns("tier_b_consents")}
        assert {"school_id", "user_id", "disclaimer_version", "accepted_at",
                "ip_address", "user_agent"} <= cols

        # papers snapshot the Tier B state at generation time
        paper_cols = {c["name"] for c in sa.inspect(engine).get_columns("papers")}
        assert {"tier_b_enabled", "contains_tier_b"} <= paper_cols

        # baskets carry their own chapter scope + attempt rule
        basket_cols = {c["name"] for c in sa.inspect(engine).get_columns("pattern_baskets")}
        assert {"label", "chapter_ids", "chapter_quotas",
                "items_to_set", "items_to_attempt"} <= basket_cols

    # downgrade past the Tier B revision removes all of it again
    command.downgrade(cfg, "0002_slice2_multitenancy")
    tables = set(sa.inspect(engine).get_table_names())
    assert not ({"tier_b_consents", "tier_b_usage", "pattern_baskets"} & tables)
    assert "enable_tier_b_pool" not in {
        c["name"] for c in sa.inspect(engine).get_columns("schools")
    }
    # and the school row itself is untouched
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT name FROM schools")).scalar() == "Demo School"


def test_ai_generation_migration_upgrades_and_downgrades(db_url):
    """Slice 6: the AI audit table and the question lineage columns, both ways.

    The important assertion is the last one — that downgrading removes the table and
    the columns cleanly, so an install that changes its mind is not stranded.
    """
    cfg = _config(db_url)
    command.upgrade(cfg, "0006_paper_variants")

    engine = sa.create_engine(db_url)
    before = set(sa.inspect(engine).get_table_names())
    assert "ai_generations" not in before

    command.upgrade(cfg, "0007_ai_generation")

    tables = set(sa.inspect(engine).get_table_names())
    assert "ai_generations" in tables

    gen_cols = {c["name"] for c in sa.inspect(engine).get_columns("ai_generations")}
    # the audit fields: who answered, what it was given, and what happened
    assert {
        "provider", "model", "judge_model", "is_real_model",
        "source_kind", "topic", "requested_count", "produced_count",
        "kept_count", "rejected_count", "rejected", "status", "error",
    } <= gen_cols

    q_cols = {c["name"] for c in sa.inspect(engine).get_columns("questions")}
    assert {"ai_generation_id", "ai_verdict", "ai_verdict_notes",
            "ai_grounding", "ai_similarity"} <= q_cols

    # a real run row survives a round trip
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO ai_generations (id, school_id, user_id, provider, model, "
            "source_kind, source_chars, class_level, subject, chapter_no, item_type, "
            "requested_count, produced_count, kept_count, rejected_count, status, created_at) "
            "VALUES (1, 1, 1, 'offline', 'offline-deterministic-v1', 'text', 900, 9, "
            "'Physics', 3, 'mcq', 5, 4, 3, 1, 'complete', '2026-10-08T00:00:00+00:00')"
        ))
        assert conn.execute(
            sa.text("SELECT kept_count FROM ai_generations WHERE id = 1")
        ).scalar() == 3

    # downgrade removes all of it again
    command.downgrade(cfg, "0006_paper_variants")
    tables = set(sa.inspect(engine).get_table_names())
    assert "ai_generations" not in tables
    q_cols = {c["name"] for c in sa.inspect(engine).get_columns("questions")}
    assert not ({"ai_generation_id", "ai_verdict", "ai_similarity"} & q_cols)


def test_takedown_migration_upgrades_and_downgrades(db_url):
    """Slice 2.5: the purge audit table and the soft-delete columns, both ways."""
    cfg = _config(db_url)
    command.upgrade(cfg, "0007_ai_generation")

    engine = sa.create_engine(db_url)
    assert "source_purges" not in set(sa.inspect(engine).get_table_names())

    command.upgrade(cfg, "0008_takedown")

    tables = set(sa.inspect(engine).get_table_names())
    assert "source_purges" in tables

    cols = {c["name"] for c in sa.inspect(engine).get_columns("source_purges")}
    assert {
        "id", "source_id", "action", "actor_user_id", "reason", "requester",
        "affected_count", "manifest_hash", "created_at",
    } <= cols

    q_cols = {c["name"] for c in sa.inspect(engine).get_columns("questions")}
    assert {"purged_at", "purged_by", "purge_reason", "purge_requester"} <= q_cols

    pq_cols = {c["name"] for c in sa.inspect(engine).get_columns("paper_questions")}
    assert {"source_removed_at", "purge_id"} <= pq_cols

    p_cols = {c["name"] for c in sa.inspect(engine).get_columns("papers")}
    assert "last_exported_at" in p_cols

    # a real takedown row survives a round trip
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO source_purges (id, source_id, action, reason, requester, "
            "affected_count, manifest_hash, created_at) VALUES (1, 'ustad360', "
            "'purge', 'rights-holder wrote to us', 'Ustad 360', 12, 'abc123', "
            "'2026-10-08T00:00:00+00:00')"
        ))
        assert conn.execute(
            sa.text("SELECT affected_count FROM source_purges WHERE id = 1")
        ).scalar() == 12

    command.downgrade(cfg, "0007_ai_generation")
    tables = set(sa.inspect(engine).get_table_names())
    assert "source_purges" not in tables
    q_cols = {c["name"] for c in sa.inspect(engine).get_columns("questions")}
    assert not ({"purged_at", "purge_reason"} & q_cols)


def test_append_only_tables_reject_update_and_delete_at_the_database_level(db_url):
    """R-48: the guard is in the SCHEMA, so it holds outside the application.

    The whole point of this test is the `sa.text` below. An ORM-level guard would
    pass a test written against the ORM and fail this one, because raw SQL never
    touches our Python. Rewriting an audit row has to be impossible, not merely
    unfashionable.
    """
    cfg = _config(db_url)
    command.upgrade(cfg, "head")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO source_purges (id, source_id, action, reason, "
            "affected_count, manifest_hash, created_at) VALUES "
            "(1, 'ustad360', 'purge', 'original reason', 3, 'hash', "
            "'2026-10-08T00:00:00+00:00')"
        ))
        # A row-level trigger can only fire on a row that exists, and neither SQLite
        # nor PostgreSQL has statement-level triggers, so the guard protects DATA, not
        # an empty table. Put a row in audit_log before asserting the guard on it —
        # otherwise the test below would pass against a table with nothing in it and
        # prove nothing.
        conn.execute(sa.text(
            "INSERT INTO audit_log (id, action, entity, entity_id, detail, created_at) "
            "VALUES (1, 'school.created', 'school', '1', '{}', "
            "'2026-10-08T00:00:00+00:00')"
        ))

    for statement in (
        "UPDATE source_purges SET reason = 'rewritten' WHERE id = 1",
        "DELETE FROM source_purges WHERE id = 1",
        "UPDATE audit_log SET action = 'school.created' WHERE id = 1",
        "DELETE FROM audit_log",
    ):
        with engine.begin() as conn:
            try:
                conn.execute(sa.text(statement))
            except Exception:
                continue
            pytest.fail(f"the append-only guard did not block: {statement}")

    # and the row is still exactly what was written
    with engine.connect() as conn:
        assert conn.execute(
            sa.text("SELECT reason FROM source_purges WHERE id = 1")
        ).scalar() == "original reason"

    # INSERT still works — append-only means grows, not frozen
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO source_purges (id, source_id, action, reason, "
            "affected_count, manifest_hash, created_at) VALUES "
            "(2, 'ustad360', 'reinstate', 'claim withdrawn', 3, 'hash2', "
            "'2026-10-08T01:00:00+00:00')"
        ))
        assert conn.execute(
            sa.text("SELECT COUNT(*) FROM source_purges")
        ).scalar() == 2
