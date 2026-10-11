"""Idempotent seeding: two schools, six accounts, the Tier A MCQ batch, the authored
short/long bank, and the three board patterns.

Content rows are seeded GLOBAL (`school_id IS NULL`) because the board bank is shared;
only the accounts are school-scoped. Second School exists solely so the cross-tenant
isolation test has a real second tenant to attempt a leak from.

Authored counts exceed the slice minimum (5 short + 2 long) because the seeded
Punjab BISE pattern asks for 28 short and 25 long items on a single paper — you
cannot draw 28 from a pool of 5 without repeating questions.
"""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest_guard import canonical_name, is_excluded, provenance_note
from app.config import (
    DEMO_SCHOOL_NAME,
    DEMO_SCHOOL_SLUG,
    OTHER_SCHOOL_ADMIN_EMAIL,
    OTHER_SCHOOL_NAME,
    OTHER_SCHOOL_SLUG,
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_NAME,
    SCHOOL_ADMIN_PASSWORD,
    SEED_DIR,
    STUDENT_EMAIL,
    STUDENT_NAME,
    STUDENT_PASSWORD,
    SUPER_ADMIN_EMAIL,
    SUPER_ADMIN_NAME,
    SUPER_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_NAME,
    TEACHER_PASSWORD,
)
from app.models import (
    ROLE_SCHOOL_ADMIN,
    ROLE_STUDENT,
    ROLE_SUPER_ADMIN,
    ROLE_TEACHER,
    BoardPattern,
    PatternBasket,
    PatternSection,
    Question,
    QuestionOption,
    SLO,
    School,
    User,
)
from app.security import hash_password

CHAPTER_TITLES = json.loads((SEED_DIR / "authored_questions.json").read_text("utf-8"))["_meta"]["chapter_titles"]


def _get_or_create_school(db: Session, *, name: str, slug: str) -> School:
    school = db.execute(select(School).where(School.slug == slug)).scalars().first()
    if school is None:
        school = School(name=name, slug=slug, is_active=True, enable_tier_b_pool=False)
        db.add(school)
        db.flush()
    return school


def _get_or_create_user(
    db: Session, *, email: str, name: str, password: str, role: str, school: School | None
) -> User:
    user = db.execute(select(User).where(User.email == email)).scalars().first()
    if user is None:
        user = User(
            school_id=school.id if school else None,
            email=email,
            full_name=name,
            hashed_password=hash_password(password),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
    return user


def _seed_schools_and_users(db: Session) -> dict:
    """Slice 2 tenancy fixture.

    - SuperAdmin belongs to NO school and cannot read school content at all.
    - Demo School carries the whole seeded bank (global rows, school_id NULL) plus the
      original Slice 1 login, so everything built in Slice 1 still works unchanged.
    - Second School exists ONLY so the cross-tenant isolation test is meaningful:
      it gets a SchoolAdmin and a Teacher, and no content of its own.
    """
    demo = _get_or_create_school(db, name=DEMO_SCHOOL_NAME, slug=DEMO_SCHOOL_SLUG)
    second = _get_or_create_school(db, name=OTHER_SCHOOL_NAME, slug=OTHER_SCHOOL_SLUG)

    super_admin = _get_or_create_user(
        db, email=SUPER_ADMIN_EMAIL, name=SUPER_ADMIN_NAME,
        password=SUPER_ADMIN_PASSWORD, role=ROLE_SUPER_ADMIN, school=None,
    )
    admin = _get_or_create_user(
        db, email=SCHOOL_ADMIN_EMAIL, name=SCHOOL_ADMIN_NAME,
        password=SCHOOL_ADMIN_PASSWORD, role=ROLE_SCHOOL_ADMIN, school=demo,
    )
    teacher = _get_or_create_user(
        db, email=TEACHER_EMAIL, name=TEACHER_NAME,
        password=TEACHER_PASSWORD, role=ROLE_TEACHER, school=demo,
    )
    student = _get_or_create_user(
        db, email=STUDENT_EMAIL, name=STUDENT_NAME,
        password=STUDENT_PASSWORD, role=ROLE_STUDENT, school=demo,
    )
    other_admin = _get_or_create_user(
        db, email=OTHER_SCHOOL_ADMIN_EMAIL, name="Second Principal",
        password=SCHOOL_ADMIN_PASSWORD, role=ROLE_SCHOOL_ADMIN, school=second,
    )
    other_teacher = _get_or_create_user(
        db, email=OTHER_TEACHER_EMAIL, name="Second Teacher",
        password=OTHER_TEACHER_PASSWORD, role=ROLE_TEACHER, school=second,
    )
    return {
        "demo": demo,
        "second": second,
        "super_admin": super_admin,
        "school_admin": admin,
        "teacher": teacher,
        "student": student,
        "other_school_admin": other_admin,
        "other_teacher": other_teacher,
    }


def _seed_tier_a(db: Session) -> int:
    doc = json.loads((SEED_DIR / "tier_a_seed.json").read_text("utf-8"))
    n = 0
    for item in doc["items"]:
        if db.execute(select(Question.id).where(Question.code == item["code"])).first():
            continue
        q = Question(
            code=item["code"],
            school_id=None,                      # NULL = global bank
            class_level=item["class_level"],
            subject=item["subject"],
            chapter_no=item["chapter_no"],
            item_type=item["item_type"],
            language=item["language"],
            difficulty=item["difficulty"],
            bloom_level=item["bloom_level"],
            marks=item["marks"],
            stem_ur=item["stem_ur"],
            source_dataset=item["source_dataset"],
            source_url=item["source_url"],
            license=item["license"],
            license_url=item["license_url"],
            attribution_text=item["attribution_text"],
            ingested_at=item["ingested_at"],
            source_type=item["source_type"],
            status=item["status"],
            tier=item["tier"],
            upstream_source_name=item["upstream_source_name"],
            upstream_source_url=item["upstream_source_url"],
            board=item.get("board"),
            year=item.get("year"),
        )
        for i, opt in enumerate(item["options"]):
            q.options.append(
                QuestionOption(
                    label=opt["label"], text=opt["text"],
                    is_correct=bool(opt["is_correct"]), sort_order=i,
                )
            )
        db.add(q)
        n += 1
    return n


def _seed_tier_b(db: Session) -> int:
    """The quarantined third-party slice.

    Seeded with `status="quarantined"` and `tier="B"`, which means the repository gate
    hides every one of these rows until a SchoolAdmin accepts the liability disclaimer.
    They are never promoted to the global bank.
    """
    doc = json.loads((SEED_DIR / "tier_b_seed.json").read_text("utf-8"))
    n = 0
    for item in doc["items"]:
        if db.execute(select(Question.id).where(Question.code == item["code"])).first():
            continue
        # R-59: a row whose upstream is an excluded source is held under THAT source, never
        # under the dataset it arrived in. It stays quarantined; only the attribution changes.
        upstream = item["upstream_source_name"]
        source_dataset = item["source_dataset"]
        source_note = None
        if is_excluded(upstream):
            source_dataset = canonical_name(upstream)
            source_note = provenance_note(upstream)
        q = Question(
            code=item["code"], school_id=None,
            class_level=item["class_level"], subject=item["subject"],
            chapter_no=item["chapter_no"], item_type=item["item_type"],
            language=item["language"], difficulty=item["difficulty"],
            bloom_level=item["bloom_level"], marks=item["marks"],
            stem_ur=item["stem_ur"],
            source_dataset=source_dataset, source_note=source_note, source_url=item["source_url"],
            license=item["license"], license_url=item["license_url"],
            attribution_text=item["attribution_text"], ingested_at=item["ingested_at"],
            source_type=item["source_type"], status=item["status"], tier=item["tier"],
            upstream_source_name=item["upstream_source_name"],
            upstream_source_url=item["upstream_source_url"],
            board=item.get("board"), year=item.get("year"),
        )
        for i, opt in enumerate(item["options"]):
            q.options.append(
                QuestionOption(
                    label=opt["label"], text=opt["text"],
                    is_correct=bool(opt["is_correct"]), sort_order=i,
                )
            )
        db.add(q)
        n += 1
    return n


def _seed_slos(db: Session) -> int:
    """The authored Physics 9 SLO set (see seed_data/slos_physics9.json for the note
    explaining why it is authored rather than copied from the board)."""
    doc = json.loads((SEED_DIR / "slos_physics9.json").read_text("utf-8"))
    n = 0
    for item in doc["items"]:
        if db.execute(select(SLO.id).where(SLO.code == item["code"])).first():
            continue
        db.add(SLO(
            code=item["code"], class_level=item["class_level"], subject=item["subject"],
            chapter_no=item["chapter_no"], text_en=item["text_en"], text_ur=item["text_ur"],
            cognitive_level=item["cognitive_level"],
            source_dataset=item["source_dataset"], source_url=item["source_url"],
            license=item["license"], license_url=item["license_url"],
            attribution_text=item["attribution_text"], ingested_at=item["ingested_at"],
            source_type=item["source_type"], status=item["status"],
        ))
        n += 1
    return n


def _seed_authored(db: Session) -> int:
    """Authored (Tier C) pool — one file, human-reviewed, licence 'original'."""
    doc = json.loads((SEED_DIR / "authored_questions.json").read_text("utf-8"))
    meta = doc["_meta"]
    n = 0
    for key, item_type in (("short_questions", "short"), ("long_questions", "long")):
        n += _seed_authored_block(db, doc, meta, key, item_type)
    return n


def _seed_authored_block(db: Session, doc: dict, meta: dict, key: str, item_type: str) -> int:
    n = 0
    for item in doc.get(key, []):
        if db.execute(select(Question.id).where(Question.code == item["code"])).first():
            continue
        db.add(
            Question(
                code=item["code"],
                school_id=None,                      # NULL = global bank, visible to every school
                class_level=meta["class_level"],
                subject=meta["subject"],
                chapter_no=item["chapter_no"],
                item_type=item_type,
                language=meta["language"],
                difficulty=item["difficulty"],
                bloom_level=item["bloom_level"],
                marks=item["marks"],
                stem_en=item["stem_en"],
                answer_en=item["answer_en"],
                source_dataset=meta["source_dataset"],
                source_url=None,
                license=meta["license"],
                license_url=None,
                attribution_text=meta["attribution_text"],
                ingested_at="2026-10-07T00:00:00+00:00",
                source_type="authored",
                status="approved",
                tier="C",
            )
        )
        n += 1
    return n


def _seed_patterns(db: Session) -> int:
    """Computed section marks (attempted x per-item) so the arithmetic can never drift."""
    doc = json.loads((SEED_DIR / "patterns.json").read_text("utf-8"))
    n = 0
    for p in doc["patterns"]:
        existing = db.execute(select(BoardPattern).where(BoardPattern.code == p["code"])).scalars().first()
        if existing:
            # Package B: a pattern seeded before the cognitive spec existed gets it
            # filled in once. Only a NULL column is written, so a school's own edits
            # and a later spec change never get overwritten by the seed.
            if existing.cognitive_spec is None and p.get("cognitive_spec"):
                existing.cognitive_spec = p["cognitive_spec"]
                db.commit()
            continue
        pattern = BoardPattern(
            code=p["code"], board=p["board"], class_level=p["class_level"],
            subject=p["subject"], name=p["name"], total_marks=p["total_marks"],
            duration_minutes=p["duration_minutes"], practical_marks=p["practical_marks"],
            version=p["version"], status=p["status"], source_url=p["source_url"],
            document_name=p.get("document_name"),
            document_year=p.get("document_year"),
            document_url=p.get("document_url"),
            scheme_status=p.get("scheme_status", "provisional"),
            practical_note=p.get("practical_note"),
            verification_note=p.get("verification_note"),
            extra_source_urls=p.get("extra_source_urls"),
            chapter_weightage_pct=p.get("chapter_weightage_pct"),
            mcq_chapter_quotas=p.get("mcq_chapter_quotas"),
            cognitive_spec=p.get("cognitive_spec"),
            is_default=bool(p.get("is_default")),
        )
        total = 0
        for i, s_ in enumerate(p["sections"]):
            section_marks = s_["items_to_attempt"] * s_["marks_per_item"]
            section = PatternSection(
                code=s_["code"], title_en=s_["title_en"], item_type=s_["item_type"],
                section_marks=section_marks, items_to_set=s_["items_to_set"],
                items_to_attempt=s_["items_to_attempt"], marks_per_item=s_["marks_per_item"],
                instruction_en=s_["instruction_en"], sort_order=i,
            )
            for j, b in enumerate(s_.get("baskets", [])):
                quotas = {int(k): int(v) for k, v in (b.get("chapter_quotas") or {}).items()}
                chapters = [int(c) for c in (b.get("chapters") or [])]
                items_to_set = b.get("items_to_set") or sum(quotas.values()) or 0
                section.baskets.append(
                    PatternBasket(
                        label=b["label"],
                        chapter_ids=chapters or None,
                        chapter_quotas=quotas or None,
                        items_to_set=items_to_set,
                        items_to_attempt=b.get("items_to_attempt") or items_to_set,
                        sort_order=j,
                    )
                )
            pattern.sections.append(section)
            total += section_marks
        if total != p["total_marks"]:
            raise ValueError(
                f"pattern {p['code']}: derived marks {total} != declared total {p['total_marks']}"
            )
        db.add(pattern)
        n += 1
    return n


def seed_all(db: Session) -> dict:
    world = _seed_schools_and_users(db)
    result = {
        "schools": [world["demo"].name, world["second"].name],
        "users": {
            "super_admin": world["super_admin"].email,
            "school_admin": world["school_admin"].email,
            "teacher": world["teacher"].email,
            "student": world["student"].email,
            "other_teacher": world["other_teacher"].email,
        },
        "tier_a_mcqs": _seed_tier_a(db),
        "tier_b_quarantined": _seed_tier_b(db),
        "slos": _seed_slos(db),
        "authored": _seed_authored(db),
        "patterns": _seed_patterns(db),
    }
    db.commit()
    return result


if __name__ == "__main__":
    # The explicit seed command. Production uses this instead of seeding at startup:
    #   APP_ENV=production SUPER_ADMIN_PASSWORD=... SCHOOL_ADMIN_PASSWORD=... \
    #   SLICE1_TEACHER_PASSWORD=... STUDENT_PASSWORD=... OTHER_TEACHER_PASSWORD=... \
    #   python -m app.seed
    from app.append_only import install_guards
    from app.config import (
        OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD,
        STUDENT_EMAIL, STUDENT_PASSWORD, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD, TEACHER_EMAIL,
        TEACHER_PASSWORD,
    )
    from app.database import Base, SessionLocal, engine
    from app.startup_guard import check_seed_passwords, check_secrets

    check_secrets()
    check_seed_passwords({
        SUPER_ADMIN_EMAIL: SUPER_ADMIN_PASSWORD, SCHOOL_ADMIN_EMAIL: SCHOOL_ADMIN_PASSWORD,
        TEACHER_EMAIL: TEACHER_PASSWORD, STUDENT_EMAIL: STUDENT_PASSWORD,
        OTHER_TEACHER_EMAIL: OTHER_TEACHER_PASSWORD,
    })
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        install_guards(conn)
    with SessionLocal() as db:
        print(seed_all(db))

