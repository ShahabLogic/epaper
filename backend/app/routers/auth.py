"""Auth router — login, current user, and the role the client should route to."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.invitations import audit
from app.models import ROLE_SCHOOL_ADMIN, ROLE_SUPER_ADMIN, ROLE_TEACHER, School, User
from app.schemas import LoginRequest, TokenResponse, UserOut
from app.security import create_access_token, current_user, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# where the client should send each role after login
LANDING = {
    ROLE_SUPER_ADMIN: "/super",
    ROLE_SCHOOL_ADMIN: "/admin",
    ROLE_TEACHER: "/teacher",
    "student": "/teacher",
}


def _out(user: User, db: Session) -> UserOut:
    school = db.get(School, user.school_id) if user.school_id else None
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        school_id=user.school_id,
        school_name=school.name if school else "",
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(
        select(User).where(User.email == payload.email.strip().lower())
    ).scalars().first()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")

    user.last_login_at = datetime.now(timezone.utc)
    audit(db, action="user.login", school_id=user.school_id, actor=user,
          entity="user", entity_id=str(user.id))
    db.commit()

    return TokenResponse(
        access_token=create_access_token(user),
        teacher=_out(user, db),
        landing=LANDING.get(user.role, "/"),
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(user, db)
