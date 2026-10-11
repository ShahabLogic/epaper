'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { auth } from '@/lib/api';
import { ROLE_LABEL, navFor, useRequireRole } from '@/lib/session';

/** Shared header: brand, the links this role can use, who you are, sign out. */
export default function Nav({ title, subtitle }: { title: string; subtitle?: string }) {
  const user = useRequireRole('student');
  const pathname = usePathname();

  if (!user) return null;
  const items = navFor(user);

  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">{title}</h1>
        <p className="text-sm text-gray-600">
          {subtitle ? `${subtitle} · ` : ''}
          <strong>{user.full_name}</strong>{' '}
          <span className="text-gray-500">
            {user.school_name ? `— ${user.school_name}` : '— no school (platform)'}
          </span>
          <span className="ml-2 rounded bg-gray-100 px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-gray-600">
            {ROLE_LABEL[user.role]}
          </span>
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {items.map((it) => (
          <Link
            key={it.href}
            href={it.href}
            className={pathname === it.href ? 'btn-primary' : 'btn-ghost'}
          >
            {it.label}
          </Link>
        ))}
        <button
          className="btn-ghost"
          onClick={() => {
            auth.clear();
            window.location.href = '/login';
          }}
        >
          Sign out
        </button>
      </div>
    </header>
  );
}
