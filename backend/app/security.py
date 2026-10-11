"""Auth: JWT issue/verify, role dependencies, and the TenantScope gate.

Slice 2 changes over Slice 1:
  * The JWT now carries `role` and `school_id`, and both are verified against the
    database on every request — a token minted before a user changed school (or was
    disabled) stops working immediately.
  * `current_user` returns the User row; `current_scope` returns a TenantScope, and
    raises 403 for SuperAdmin (who has no school) on content routes.
  * Role dependencies: require_super_admin / require_school_admin / require_teacher.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET
from app.database import get_db
from app.models import (
    ROLE_SCHOOL_ADMIN,
    ROLE_STUDENT,
    ROLE_SUPER_ADMIN,
    ROLE_TEACHER,
    School,
    User,
)
from app.tenancy import TenantScope

bearer = HTTPBearer(auto_error=False)


# --------------------------------------------------------------------------
# passwords
# --------------------------------------------------------------------------
def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode()


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode(), hashed.encode())
    except ValueError:
        return False


# --------------------------------------------------------------------------
# tokens — role and school_id travel INSIDE the signed token
# --------------------------------------------------------------------------
def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "school_id": user.school_id,          # None for SuperAdmin — intentional
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Decode the token, then re-check role + school against the database.

    Verifying the claims against the DB is what makes a revoked or moved user take
    effect immediately rather than at token expiry.
    """
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
        token_role = payload.get("role")
        token_school = payload.get("school_id")
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")

    # The token must still describe the account as it is now.
    if token_role != user.role or token_school != user.school_id:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Your access has changed since you signed in — please sign in again",
        )

    if user.school_id is not None:
        school = db.get(School, user.school_id)
        if school is None or not school.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This school is not active")

    return user


def current_scope(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> TenantScope:
    """The gate every content route passes through. 403 for SuperAdmin by design."""
    school = db.get(School, user.school_id) if user.school_id else None
    return TenantScope.of(
        user,
        school_name=school.name if school else "",
        allows_tier_b=bool(school.tier_b_active) if school else False,
    )


# --------------------------------------------------------------------------
# role dependencies (route guards)
# --------------------------------------------------------------------------
def require_super_admin(user: User = Depends(current_user)) -> User:
    if user.role != ROLE_SUPER_ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrator access required")
    return user


def require_platform(user: User = Depends(require_super_admin)):
    """SuperAdmin acting on the global bank (R-53). Returns a PlatformScope."""
    from app.tenancy import PlatformScope  # local: tenancy is imported above, keep the cycle obvious
    return PlatformScope.of(user)


def require_school_admin(scope: TenantScope = Depends(current_scope)) -> TenantScope:
    """SchoolAdmin or above. SuperAdmin is excluded — it has no school."""
    scope.require(ROLE_SCHOOL_ADMIN)
    return scope


def require_teacher(scope: TenantScope = Depends(current_scope)) -> TenantScope:
    """Teacher or SchoolAdmin (SchoolAdmin must be able to test what it manages)."""
    scope.require(ROLE_SCHOOL_ADMIN, ROLE_TEACHER)
    return scope


def require_member(scope: TenantScope = Depends(current_scope)) -> TenantScope:
    """Any school member, including the read-only Student stub."""
    scope.require(ROLE_SCHOOL_ADMIN, ROLE_TEACHER, ROLE_STUDENT)
    return scope
