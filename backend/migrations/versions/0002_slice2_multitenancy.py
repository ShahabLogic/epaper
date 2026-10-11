"""Slice 2 — multi-tenancy: schools, roles, invitations, audit, and school_id.

Revision ID: 0002_slice2_multitenancy
Revises: 0001_slice1_baseline
Create Date: 2026-10-07

What this migration does, in order:

1. `schools` gains `slug` (unique) and `is_active`.
2. `teachers` becomes `users` (renamed, not recreated — ids and foreign keys survive),
   gains `is_active` and `last_login_at`, and `school_id` becomes NULLABLE because a
   SuperAdmin belongs to no school.
3. `invitations` and `audit_log` are created.
4. `questions.school_id` (NULL = the shared global bank) and `board_patterns.school_id`
   (+ the bibliographic columns: document_name / document_year / document_url /
   scheme_status / practical_note) are added.
5. `papers.teacher_id` becomes `papers.created_by` → users.id.
6. **Existing data is adopted by "Demo School"** (created here if absent): every
   existing user, paper and school-scoped row is attached to it, so a Slice 1
   database is fully usable after `alembic upgrade head`.
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_slice2_multitenancy"
down_revision = "0001_slice1_baseline"
branch_labels = None
depends_on = None

DEMO_SCHOOL = "Demo School"
DEMO_SLUG = "demo-school"


def _has_table(conn, name: str) -> bool:
    return name in sa.inspect(conn).get_table_names()


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()

    # ---- 1. schools: slug + is_active -------------------------------------
    with op.batch_alter_table("schools") as batch:
        batch.add_column(sa.Column("slug", sa.String(80), nullable=True))
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute(
        sa.text(
            "UPDATE schools SET slug = :slug WHERE slug IS NULL OR slug = ''"
        ).bindparams(slug=DEMO_SLUG)
    )
    with op.batch_alter_table("schools") as batch:
        batch.alter_column("slug", existing_type=sa.String(80), nullable=False)
        batch.create_index("ix_schools_slug", ["slug"], unique=True)

    # ---- 2. teachers -> users --------------------------------------------
    if _has_table(conn, "teachers"):
        op.rename_table("teachers", "users")
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
            batch.add_column(sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
            batch.alter_column("school_id", existing_type=sa.Integer(), nullable=True)
            batch.create_index("ix_users_email", ["email"], unique=True)

    # ---- 3. invitations + audit_log --------------------------------------
    op.create_table(
        "invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("invited_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_invitations_school_id", "invitations", ["school_id"])
    op.create_index("ix_invitations_email", "invitations", ["email"])
    op.create_index("ix_invitations_token_hash", "invitations", ["token_hash"], unique=True)

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_email", sa.String(200), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity", sa.String(60), nullable=True),
        sa.Column("entity_id", sa.String(60), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_log_school_id", "audit_log", ["school_id"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])

    # ---- 4. content tables get school_id ---------------------------------
    # NULL means GLOBAL (the shared board bank). Only school-authored rows are scoped.
    # NB: named constraints — SQLite's batch rewrite refuses to guess a name.
    with op.batch_alter_table("questions") as batch:
        batch.add_column(
            sa.Column("school_id", sa.Integer(),
                      sa.ForeignKey("schools.id", name="fk_questions_school_id"), nullable=True)
        )

    with op.batch_alter_table("board_patterns") as batch:
        batch.add_column(
            sa.Column("school_id", sa.Integer(),
                      sa.ForeignKey("schools.id", name="fk_board_patterns_school_id"), nullable=True)
        )
        batch.add_column(sa.Column("document_name", sa.String(300), nullable=True))
        batch.add_column(sa.Column("document_year", sa.String(120), nullable=True))
        batch.add_column(sa.Column("document_url", sa.String(500), nullable=True))
        batch.add_column(
            sa.Column("scheme_status", sa.String(20), nullable=False, server_default="provisional")
        )
        batch.add_column(sa.Column("practical_note", sa.Text(), nullable=True))

    # ---- 5. papers.teacher_id -> papers.created_by ------------------------
    if "teacher_id" in _columns(conn, "papers"):
        with op.batch_alter_table("papers") as batch:
            batch.alter_column("teacher_id", new_column_name="created_by", existing_type=sa.Integer())

    # ---- 6. adopt all existing data into Demo School ---------------------
    row = conn.execute(sa.text("SELECT id FROM schools ORDER BY id LIMIT 1")).fetchone()
    if row is None:
        conn.execute(
            sa.text(
                "INSERT INTO schools (name, slug, is_active, enable_tier_b_pool) "
                "VALUES (:name, :slug, :active, :tier_b)"
            ),
            # Bound booleans, not 1/0 literals: Postgres rejects integers in BOOLEAN columns.
            {"name": DEMO_SCHOOL, "slug": DEMO_SLUG, "active": True, "tier_b": False},
        )
        demo_id = conn.execute(sa.text("SELECT id FROM schools ORDER BY id LIMIT 1")).scalar_one()
    else:
        demo_id = row[0]
        conn.execute(
            sa.text("UPDATE schools SET name = :name, slug = :slug WHERE id = :id"),
            {"name": DEMO_SCHOOL, "slug": DEMO_SLUG, "id": demo_id},
        )

    # people and papers belong to a school; the shared question/pattern bank stays global
    conn.execute(sa.text("UPDATE users SET school_id = :s WHERE school_id IS NULL"), {"s": demo_id})
    conn.execute(sa.text("UPDATE papers SET school_id = :s WHERE school_id IS NULL"), {"s": demo_id})
    conn.execute(sa.text("UPDATE users SET role = 'teacher' WHERE role IS NULL OR role = ''"))


def downgrade() -> None:
    conn = op.get_bind()

    with op.batch_alter_table("papers") as batch:
        batch.alter_column("created_by", new_column_name="teacher_id", existing_type=sa.Integer())

    with op.batch_alter_table("board_patterns") as batch:
        for col in ("practical_note", "scheme_status", "document_url", "document_year", "document_name", "school_id"):
            batch.drop_column(col)

    with op.batch_alter_table("questions") as batch:
        batch.drop_column("school_id")

    op.drop_table("audit_log")
    op.drop_table("invitations")

    op.rename_table("users", "teachers")
    with op.batch_alter_table("teachers") as batch:
        batch.drop_column("last_login_at")
        batch.drop_column("is_active")
        batch.drop_index("ix_users_email")

    with op.batch_alter_table("schools") as batch:
        batch.drop_index("ix_schools_slug")
        batch.drop_column("is_active")
        batch.drop_column("slug")
