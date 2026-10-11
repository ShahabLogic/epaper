'use client';

/**
 * Client-side session helpers.
 *
 * These are CONVENIENCE guards, not security: the browser is not trusted, and every
 * rule here is enforced again server-side (`require_super_admin` / `require_school_admin`
 * / `require_teacher` / `require_member`). The job of this file is only to send people
 * to the right place and to avoid showing links they cannot use.
 */
import { useEffect, useState } from 'react';
import { auth } from './api';
import type { Role, SessionUser } from './types';

/** Highest role first — a page may allow "this role or better". */
const RANK: Record<Role, number> = { super_admin: 3, school_admin: 2, teacher: 1, student: 0 };

export const ROLE_LABEL: Record<Role, string> = {
  super_admin: 'Platform admin',
  school_admin: 'School admin',
  teacher: 'Teacher',
  student: 'Student',
};

export function atLeast(role: Role | null | undefined, minimum: Role): boolean {
  if (!role) return false;
  return RANK[role] >= RANK[minimum];
}

export function landingFor(user: SessionUser | null): string {
  if (!user) return '/login';
  if (user.role === 'super_admin') return '/super';
  if (user.role === 'school_admin') return '/admin';
  return '/teacher';
}

/**
 * `useRequireRole('school_admin')` renders nothing until we know the user is good
 * enough; anyone else is redirected. Returns the user when ready.
 */
export function useRequireRole(minimum: Role = 'student'): SessionUser | null {
  const [user, setUser] = useState<SessionUser | null>(null);

  useEffect(() => {
    const current = auth.user;
    if (!auth.token || !current) {
      window.location.href = '/login';
      return;
    }
    if (!atLeast(current.role, minimum)) {
      // send them somewhere they ARE allowed rather than showing a dead end
      window.location.href = landingFor(current);
      return;
    }
    setUser(current);
  }, [minimum]);

  return user;
}

export type NavItem = { href: string; label: string };

/** Links this role can actually use — mirrors the server's route guards. */
export function navFor(user: SessionUser | null): NavItem[] {
  if (!user) return [];
  const items: NavItem[] = [];
  if (user.role === 'super_admin') {
    items.push({ href: '/super', label: 'Schools' });
    items.push({ href: '/super/sources', label: 'Takedowns' });
    items.push({ href: '/super/purges', label: 'Purge log' });
  }
  if (atLeast(user.role, 'school_admin')) {
    items.push({ href: '/admin', label: 'School' });
    items.push({ href: '/admin/review', label: 'Review' });
    items.push({ href: '/admin/analytics', label: 'Analytics' });
  }
  if (user.role !== 'super_admin') {
    items.push({ href: '/teacher', label: 'Generate' });
    items.push({ href: '/question-bank', label: 'Question Bank' });
    items.push({ href: '/library', label: 'Library' });
    if (user.role !== 'student') {
      items.push({ href: '/question-bank/import', label: 'Import' });
      items.push({ href: '/ai', label: 'AI Drafts' });
      items.push({ href: '/tools/omr', label: 'OMR sheets' });
    }
  }
  return items;
}
