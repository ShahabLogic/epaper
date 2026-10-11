"""TenantScope — the single mechanism that makes a cross-tenant leak structural.

Design rule (docs/03-architecture-and-plan.md §2, Slice 2 acceptance criteria):

    Every content read or write in the application takes a `TenantScope` as its
    FIRST positional argument. A scope cannot be built for a SuperAdmin, because a
    SuperAdmin belongs to no school. Therefore there is no code path that reads or
    writes school content without a school — "I forgot to filter by school_id" is
    not a mistake this codebase can make.

This is deliberately the same shape as the Tier A/B visibility gate in
`repository.py`: one function, one place, enforced by construction plus a test.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fastapi import HTTPException, status
from sqlalchemy import Column, or_

from app.models import ROLE_SCHOOL_ADMIN, ROLE_STUDENT, ROLE_SUPER_ADMIN, ROLE_TEACHER, SCHOOL_ROLES, User


class NoSchoolContext(HTTPException):
    """Raised when a user with no school tries to touch school content."""

    def __init__(self, detail: str = "This account has no school context"):
        super().__init__(status.HTTP_403_FORBIDDEN, detail)


@dataclass(frozen=True)
class TenantScope:
    """Proof that a request is acting on behalf of exactly one school.

    Frozen so it cannot be mutated mid-request. Construct it with
    `TenantScope.of(user)` — never by hand.
    """

    user_id: int
    school_id: int
    role: str
    school_name: str = ""
    allows_tier_b: bool = False      # flag ON *and* the current disclaimer accepted

    @property
    def may_read_tier_b(self) -> bool:
        """Tier B is visible to a school's teachers and admins — never to students.

        Spec: "Tier B questions become visible to that school's teachers only."
        """
        return self.allows_tier_b and self.role in ("teacher", "school_admin")

    def __post_init__(self) -> None:
        if self.school_id is None:
            raise ValueError(
                "TenantScope requires a school_id. SuperAdmin has none by design — "
                "use the /api/super/* routers, which do not go through TenantScope."
            )
        if self.role not in SCHOOL_ROLES:
            raise ValueError(f"role {self.role!r} is not a school role")

    # ---------- construction ----------
    @classmethod
    def of(cls, user: User, school_name: str = "", allows_tier_b: bool = False) -> "TenantScope":
        """Build a scope from an authenticated user. Raises 403 for SuperAdmin."""
        if user.school_id is None:
            raise NoSchoolContext(
                "A platform administrator has no school and cannot read school content"
            )
        return cls(
            user_id=user.id,
            school_id=int(user.school_id),
            role=user.role,
            school_name=school_name,
            allows_tier_b=bool(allows_tier_b),
        )

    # ---------- role checks ----------
    @property
    def is_school_admin(self) -> bool:
        return self.role == ROLE_SCHOOL_ADMIN

    @property
    def is_student(self) -> bool:
        return self.role == ROLE_STUDENT

    def require(self, *roles: str) -> None:
        if self.role not in roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"This action needs one of: {', '.join(roles)} (you are {self.role})",
            )

    def require_content_author(self) -> None:
        """Students are read-only in Slice 2."""
        self.require(ROLE_SCHOOL_ADMIN, ROLE_TEACHER)


def scoped_clause(column: Column, scope: TenantScope, *, include_global: bool) -> object:
    """Build the `school_id` predicate for a query.

    include_global=True   -> global rows (school_id IS NULL) plus this school's rows.
                             Used for Question and BoardPattern, where a shared board
                             bank/template legitimately belongs to everyone.
    include_global=False  -> strictly this school's rows. Used for Paper, which is
                             never global.
    """
    if include_global:
        return or_(column.is_(None), column == scope.school_id)
    return column == scope.school_id


def assert_same_school(row_school_id: int | None, scope: TenantScope, *, what: str) -> None:
    """Defence in depth: assert a row fetched by primary key belongs to the scope.

    Anything fetched by id bypasses the WHERE clause, so any such fetch must be
    followed by this check. Raises 404 (not 403) so the existence of another
    school's row is not disclosed.
    """
    if row_school_id != scope.school_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


@dataclass(frozen=True)
class PlatformScope:
    """Proof that a request acts on the GLOBAL bank (school_id IS NULL), not for one school.

    R-53 (owner, 2026-10-10): global content needs global authority. Only a SuperAdmin gets
    this scope. It may approve, reject and re-class global drafts. It never acts on a school's
    own rows: `assert_global` answers 404 for those, so another school's draft is not disclosed.
    TenantScope is unchanged: a SuperAdmin still has no school and still cannot read school content.
    """

    user_id: int
    role: str = ROLE_SUPER_ADMIN

    @classmethod
    def of(cls, user: User) -> "PlatformScope":
        if user.role != ROLE_SUPER_ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrator access required")
        return cls(user_id=user.id)

    def assert_global(self, row) -> None:
        """Raise 404 unless `row` is a global row. Use after every fetch by id."""
        if getattr(row, "school_id", None) is not None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
