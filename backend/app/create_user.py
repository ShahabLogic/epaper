"""Create a user account from the command line.

Use this to add accounts without the invitation email flow (which needs SMTP). The account
is real: its password is stored as a bcrypt hash, and the action is written to audit_log.

    python -m app.create_user --email teacher2@school.pk --name "Second Teacher" \
        --role teacher --school "Demo School"

    --role     super_admin | school_admin | teacher | student
    --school   school name or numeric id. Required for every role except super_admin, which
               must not belong to a school (see TenantScope in app/tenancy.py).
    --password optional. If omitted, you are prompted (input is not echoed). Passing it on
               the command line leaves it in your shell history.

Rules, enforced here:
  * the email is unique (stored lower-case)
  * the password is at least 10 characters
  * in APP_ENV=production the password may not be a known development password
  * the password is never written to the audit log or printed back
"""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from app.config import IS_PRODUCTION, KNOWN_DEV_PASSWORDS
from app.database import SessionLocal
from app.invitations import audit
from app.models import ROLES, ROLE_SUPER_ADMIN, School, User
from app.security import hash_password

MIN_PASSWORD_LENGTH = 10


class CreateUserError(ValueError):
    """Raised for a rule violation. The message is shown to the operator as-is."""


def create_user(
    db,
    *,
    email: str,
    full_name: str,
    role: str,
    school: str | None,
    password: str,
) -> User:
    email = email.strip().lower()
    full_name = full_name.strip()
    if not email or "@" not in email:
        raise CreateUserError("the email address is not valid")
    if not full_name:
        raise CreateUserError("the full name is required")
    if role not in ROLES:
        raise CreateUserError(f"role must be one of {', '.join(ROLES)}")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CreateUserError(f"the password must be at least {MIN_PASSWORD_LENGTH} characters")
    if IS_PRODUCTION and password in KNOWN_DEV_PASSWORDS:
        raise CreateUserError("APP_ENV=production: that password is a known development password")
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise CreateUserError(f"an account for {email} already exists")

    school_row = None
    if role == ROLE_SUPER_ADMIN:
        if school:
            raise CreateUserError("a super_admin belongs to no school; omit --school")
    else:
        if not school:
            raise CreateUserError(f"a {role} needs --school (a school name or id)")
        if school.isdigit():
            school_row = db.get(School, int(school))
        else:
            school_row = db.execute(select(School).where(School.name == school)).scalar_one_or_none()
        if school_row is None:
            raise CreateUserError(f"no school matches {school!r}")

    user = User(
        school_id=school_row.id if school_row else None,
        email=email,
        full_name=full_name,
        hashed_password=hash_password(password),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    audit(
        db,
        action="user.created",
        school_id=user.school_id,
        actor=None,
        entity="user",
        entity_id=str(user.id),
        detail={"email": email, "role": role, "via": "cli"},
    )
    db.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True, dest="full_name")
    ap.add_argument("--role", required=True, choices=ROLES)
    ap.add_argument("--school", default=None, help="school name or numeric id")
    ap.add_argument("--password", default=None, help="if omitted, you are prompted")
    args = ap.parse_args(argv)

    password = args.password
    if password is None:
        password = getpass.getpass("password: ")
        if password != getpass.getpass("repeat password: "):
            print("the two passwords do not match", file=sys.stderr)
            return 2

    with SessionLocal() as db:
        try:
            user = create_user(
                db,
                email=args.email,
                full_name=args.full_name,
                role=args.role,
                school=args.school,
                password=password,
            )
        except CreateUserError as exc:
            db.rollback()
            print(f"refused: {exc}", file=sys.stderr)
            return 1
        school_name = user.school.name if user.school_id else "(none, platform)"
        print(f"created user id={user.id} email={user.email} role={user.role} school={school_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
