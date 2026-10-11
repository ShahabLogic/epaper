'use client';

/**
 * /super/schools/[id] — one school, seen from the platform side.
 *
 * Accounts and invitations ONLY. There is deliberately no question or paper list
 * here: a SuperAdmin cannot read school content, and this page does not attempt to.
 */
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { AdminUser, Invitation, InvitationCreated, School } from '@/lib/types';

const STATUS_STYLE: Record<string, string> = {
  pending: 'bg-emerald-100 text-emerald-800',
  redeemed: 'bg-sky-100 text-sky-800',
  revoked: 'bg-red-100 text-red-700',
  expired: 'bg-gray-200 text-gray-600',
};

export default function SuperSchoolPage() {
  const params = useParams<{ id: string }>();
  const schoolId = Number(params?.id);
  const user = useRequireRole('super_admin');

  const [school, setSchool] = useState<School | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [invites, setInvites] = useState<Invitation[]>([]);
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api
      .superSchools()
      .then((rows) => setSchool(rows.find((s) => s.id === schoolId) ?? null))
      .catch((e) => setError(e.message));
    api.superSchoolUsers(schoolId).then(setUsers).catch((e) => setError(e.message));
  }, [schoolId]);

  useEffect(() => {
    if (user && Number.isFinite(schoolId)) refresh();
  }, [user, schoolId, refresh]);

  async function inviteAdmin() {
    const email = window.prompt('Email address for the new SchoolAdmin:');
    if (!email) return;
    try {
      setCreated(await api.superInviteAdmin(schoolId, { email: email.trim() }));
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the invitation');
    }
  }

  if (!user) return null;

  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">{school?.name ?? 'School'}</h1>
          <p className="text-sm text-gray-600">
            {school ? (
              <>
                slug <code>{school.slug}</code> ·{' '}
                {school.enable_tier_b_pool ? 'Tier B pool enabled' : 'Tier B pool off'}
              </>
            ) : (
              'Loading…'
            )}
          </p>
        </div>
        <div className="flex gap-2">
          <button className="btn-primary" onClick={inviteAdmin}>
            Invite admin
          </button>
          <a className="btn-ghost" href="/super">
            Back
          </a>
        </div>
      </header>

      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {created && (
        <section className="mb-6 rounded-md border-2 border-amber-400 bg-amber-50 p-4">
          <h2 className="font-semibold text-amber-900">Invitation for {created.email}</h2>
          <p className="mt-1 text-xs text-amber-800">{created.note}</p>
          <code className="mt-2 block overflow-x-auto rounded bg-white px-2 py-1 text-xs">
            {created.invite_url}
          </code>
        </section>
      )}

      <section className="card mb-6 p-6">
        <h2 className="mb-4 text-lg font-semibold">Accounts</h2>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-gray-500">
              <th className="pb-2">Name</th>
              <th className="pb-2">Email</th>
              <th className="pb-2">Role</th>
              <th className="pb-2">Last sign-in</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-t border-gray-200">
                <td className="py-2 font-medium">{u.full_name}</td>
                <td className="py-2">{u.email}</td>
                <td className="py-2">{u.role}</td>
                <td className="py-2 text-xs text-gray-500">
                  {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'never'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card p-6">
        <h2 className="mb-1 text-lg font-semibold">Invitations</h2>
        <p className="mb-4 text-xs text-gray-500">
          Statuses are derived live: pending, redeemed, revoked or expired.
        </p>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-gray-500">
              <th className="pb-2">Email</th>
              <th className="pb-2">Role</th>
              <th className="pb-2">Status</th>
              <th className="pb-2">Expires</th>
            </tr>
          </thead>
          <tbody>
            {invites.map((i) => (
              <tr key={i.id} className="border-t border-gray-200">
                <td className="py-2">{i.email}</td>
                <td className="py-2">{i.role}</td>
                <td className="py-2">
                  <span className={`badge ${STATUS_STYLE[i.status] ?? 'bg-gray-100 text-gray-600'}`}>
                    {i.status}
                  </span>
                </td>
                <td className="py-2 text-xs text-gray-500">{new Date(i.expires_at).toLocaleString()}</td>
              </tr>
            ))}
            {invites.length === 0 && (
              <tr>
                <td colSpan={4} className="py-3 text-sm text-gray-500">
                  No invitations yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </main>
  );
}
