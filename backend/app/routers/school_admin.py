"""SchoolAdmin router — everything inside ONE school.

Guarded by `require_school_admin`, which is built on `current_scope`. The scope's
`school_id` is the only school these endpoints can see, and `_own_invitation()`
verifies ownership by id before any mutation — an id from another tenant yields 404.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.invitations import (
    audit,
    build_invite_url,
    create_invitation,
    regenerate_invitation,
    revoke_invitation,
)
from app.models import Invitation, Paper, Question, School, User
from app.repository import QuestionRepository
from app.schemas import (
    CreateInvitationRequest,
    InvitationCreatedOut,
    InvitationOut,
)
from app.security import require_school_admin
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/admin", tags=["school-admin"])


def _own_invitation(scope: TenantScope, db: Session, invitation_id: int) -> Invitation:
    """Fetch an invitation by id, but ONLY within the caller's school."""
    invite = db.execute(
        select(Invitation).where(
            Invitation.id == invitation_id,
            Invitation.school_id == scope.school_id,     # <- the tenant guard
        )
    ).scalars().first()
    if invite is None:
        # 404, not 403: never confirm that another school's invitation exists
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    return invite


@router.get("/summary")
def summary(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    school = db.get(School, scope.school_id)
    counts = {
        "teachers": db.execute(
            select(func.count()).select_from(User).where(
                User.school_id == scope.school_id, User.role == "teacher"
            )
        ).scalar_one(),
        "students": db.execute(
            select(func.count()).select_from(User).where(
                User.school_id == scope.school_id, User.role == "student"
            )
        ).scalar_one(),
        "papers": db.execute(
            select(func.count()).select_from(Paper).where(Paper.school_id == scope.school_id)
        ).scalar_one(),
        "questions": (
            QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="mcq")
            + QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="short")
            + QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="long")
        ),
    }
    return {
        "school": {"id": school.id, "name": school.name, "slug": school.slug,
                   "enable_tier_b_pool": school.enable_tier_b_pool},
        "counts": counts,
    }


@router.get("/users")
def users(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    rows = db.execute(
        select(User).where(User.school_id == scope.school_id).order_by(User.role, User.email)
    ).scalars().all()
    return [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
         "is_active": u.is_active, "last_login_at": u.last_login_at}
        for u in rows
    ]


@router.post("/invitations", response_model=InvitationCreatedOut,
             status_code=status.HTTP_201_CREATED)
def invite(
    payload: CreateInvitationRequest,
    request: Request,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """A SchoolAdmin may invite teachers (and co-admins — a school often has several)."""
    school = db.get(School, scope.school_id)
    actor = db.get(User, scope.user_id)
    invite, token = create_invitation(
        db, school=school, email=payload.email, role=payload.role,
        actor=actor, request=request,
    )
    return InvitationCreatedOut(
        id=invite.id, email=invite.email, role=invite.role, token=token,
        invite_url=build_invite_url(token, request), expires_at=invite.expires_at,
    )


@router.get("/invitations", response_model=list[InvitationOut])
def invitations(
    scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)
):
    return db.execute(
        select(Invitation).where(Invitation.school_id == scope.school_id)
        .order_by(Invitation.created_at.desc())
    ).scalars().all()


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationOut)
def revoke(
    invitation_id: int,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    invite = _own_invitation(scope, db, invitation_id)
    actor = db.get(User, scope.user_id)
    return revoke_invitation(db, invite=invite, actor=actor)


@router.post("/invitations/{invitation_id}/regenerate", response_model=InvitationCreatedOut)
def regenerate(
    invitation_id: int,
    request: Request,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """Issue a new token and kill the old one in the same transaction."""
    invite = _own_invitation(scope, db, invitation_id)
    actor = db.get(User, scope.user_id)
    fresh, token = regenerate_invitation(db, invite=invite, actor=actor, request=request)
    return InvitationCreatedOut(
        id=fresh.id, email=fresh.email, role=fresh.role, token=token,
        invite_url=build_invite_url(token, request), expires_at=fresh.expires_at,
    )


@router.get("/audit")
def audit_tail(
    limit: int = 100,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    from app.models import AuditLog

    rows = db.execute(
        select(AuditLog).where(AuditLog.school_id == scope.school_id)
        .order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
    ).scalars().all()
    return [
        {"id": r.id, "at": r.created_at, "action": r.action, "school_id": r.school_id,
         "actor": r.actor_email, "entity": r.entity, "entity_id": r.entity_id}
        for r in rows
    ]
