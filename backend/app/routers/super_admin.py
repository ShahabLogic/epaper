"""SuperAdmin router — platform-level school management.

Guarded by `require_super_admin`. A SuperAdmin has NO school_id, so none of these
endpoints can read school content: they create schools, list them, and issue the
first SchoolAdmin invitation. Tenant content is unreachable from here by design.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.invitations import audit, build_invite_url, create_invitation
from app.models import (
    ROLE_SCHOOL_ADMIN,
    AuditLog,
    Invitation,
    Paper,
    Question,
    School,
    User,
)
from app.schemas import (
    CreateInvitationRequest,
    CreateSchoolRequest,
    InvitationCreatedOut,
    InvitationOut,
    SchoolOut,
)
from app.security import require_super_admin

router = APIRouter(prefix="/api/super", tags=["super-admin"])


def _slugify(name: str) -> str:
    keep = [c.lower() if c.isalnum() else "-" for c in name.strip()]
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")[:80] or "school"


@router.get("/schools", response_model=list[SchoolOut])
def list_schools(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    return db.execute(select(School).order_by(School.name)).scalars().all()


@router.post("/schools", response_model=SchoolOut, status_code=status.HTTP_201_CREATED)
def create_school(
    payload: CreateSchoolRequest,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Create a school. Optionally also issue the first SchoolAdmin invite in one call,
    which is the whole onboarding flow: school -> invite admin -> admin invites teachers."""
    slug = (payload.slug or _slugify(payload.name)).lower()
    if db.execute(select(School.id).where(School.slug == slug)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, f"Slug {slug!r} is already taken")

    school = School(name=payload.name.strip(), slug=slug, is_active=True)
    db.add(school)
    db.flush()
    audit(db, action="school.created", school_id=school.id, actor=admin,
          entity="school", entity_id=str(school.id), detail={"name": school.name})
    db.commit()
    db.refresh(school)

    if payload.admin_email:
        invite, token = create_invitation(
            db, school=school, email=payload.admin_email, role=ROLE_SCHOOL_ADMIN,
            actor=admin, request=request,
        )
        # returned once; see InvitationCreatedOut
        school.__dict__["_invite"] = {
            "id": invite.id, "email": invite.email, "token": token,
            "invite_url": build_invite_url(token, request),
        }
    return school


@router.post(
    "/schools/{school_id}/invitations",
    response_model=InvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
def invite_school_admin(
    school_id: int,
    payload: CreateInvitationRequest,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    school = db.get(School, school_id)
    if school is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "School not found")
    invite, token = create_invitation(
        db, school=school, email=payload.email, role=ROLE_SCHOOL_ADMIN,
        actor=admin, request=request,
    )
    return InvitationCreatedOut(
        id=invite.id, email=invite.email, role=invite.role, token=token,
        invite_url=build_invite_url(token, request), expires_at=invite.expires_at,
    )


@router.get("/schools/{school_id}/users")
def school_users(
    school_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Account metadata only — never content."""
    if db.get(School, school_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "School not found")
    rows = db.execute(
        select(User).where(User.school_id == school_id).order_by(User.role, User.email)
    ).scalars().all()
    return [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
         "is_active": u.is_active, "last_login_at": u.last_login_at}
        for u in rows
    ]


@router.get("/schools/{school_id}/invitations", response_model=list[InvitationOut])
def school_invitations(
    school_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    if db.get(School, school_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "School not found")
    return db.execute(
        select(Invitation).where(Invitation.school_id == school_id)
        .order_by(Invitation.created_at.desc())
    ).scalars().all()


@router.get("/audit")
def audit_tail(
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
    ).scalars().all()
    return [
        {"id": r.id, "at": r.created_at, "action": r.action, "school_id": r.school_id,
         "actor": r.actor_email, "entity": r.entity, "entity_id": r.entity_id}
        for r in rows
    ]


@router.get("/stats")
def stats(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    """Platform counts. Deliberately aggregate only — no tenant content."""
    return {
        "schools": db.execute(select(func.count()).select_from(School)).scalar_one(),
        "users": db.execute(select(func.count()).select_from(User)).scalar_one(),
        "global_questions": db.execute(
            select(func.count()).select_from(Question).where(Question.school_id.is_(None))
        ).scalar_one(),
        "papers": db.execute(select(func.count()).select_from(Paper)).scalar_one(),
    }
