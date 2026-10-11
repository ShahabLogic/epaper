'use client';

/**
 * /super — the PLATFORM view. SuperAdmin only.
 *
 * This account belongs to no school, so this page can only manage schools and the
 * people in them. It cannot read a single question, paper or pattern — the server
 * returns 403 for every school-content route — and the UI does not pretend otherwise.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { InvitationCreated, PlatformReviewSummary, School } from '@/lib/types';

export default function SuperPage() {
  const user = useRequireRole('super_admin');
  const [schools, setSchools] = useState<School[]>([]);
  const [stats, setStats] = useState<{ schools: number; users: number; global_questions: number; papers: number } | null>(
    null,
  );
  const [name, setName] = useState('');
  const [adminEmail, setAdminEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** the plaintext invite link, held in memory only, shown once */
  const [invite, setInvite] = useState<(InvitationCreated & { school: string }) | null>(null);
  const [copied, setCopied] = useState(false);
  /** R-53: the shared (global) drafts waiting for this account */
  const [review, setReview] = useState<PlatformReviewSummary | null>(null);

  const refresh = useCallback(() => {
    api.superSchools().then(setSchools).catch((e) => setError(e.message));
    api.superStats().then(setStats).catch((e) => setError(e.message));
    api.superReviewSummary().then(setReview).catch(() => setReview(null));
  }, []);

  useEffect(() => {
    if (user) refresh();
  }, [user, refresh]);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const school = await api.superCreateSchool({
        name: name.trim(),
        ...(adminEmail.trim() ? { admin_email: adminEmail.trim() } : {}),
      });
      // if an admin email was given, the invite exists but its link was issued
      // separately — fetch a fresh one so the operator can copy it right now
      if (adminEmail.trim()) {
        const created = await api.superInviteAdmin(school.id, { email: adminEmail.trim() });
        setInvite({ ...created, school: school.name });
      }
      setName('');
      setAdminEmail('');
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the school');
    } finally {
      setBusy(false);
    }
  }

  async function inviteAgain(school: School) {
    const email = window.prompt(`Email address of the SchoolAdmin for ${school.name}:`);
    if (!email) return;
    try {
      const created = await api.superInviteAdmin(school.id, { email: email.trim() });
      setInvite({ ...created, school: school.name });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the invitation');
    }
  }

  if (!user) return null;

  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Platform administration</h1>
          <p className="text-sm text-gray-600">
            Signed in as <strong>{user.full_name}</strong> ({user.email}){' '}
            <span className="ml-2 rounded bg-gray-100 px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-gray-600">
              platform admin — no school
            </span>
          </p>
        </div>
        <button
          className="btn-ghost"
          onClick={() => {
            localStorage.clear();
            window.location.href = '/login';
          }}
        >
          Sign out
        </button>
      </header>

      {stats && (
        <section className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ['Schools', stats.schools],
            ['Accounts', stats.users],
            ['Shared questions', stats.global_questions],
            ['Papers generated', stats.papers],
          ].map(([label, value]) => (
            <div key={label as string} className="card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
              <p className="mt-1 text-2xl font-bold text-brand-700">{value}</p>
            </div>
          ))}
        </section>
      )}

      {review && (
        <Link href="/super/review" className="card mb-4 block p-4 hover:bg-slate-50">
          <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Platform review queue</p>
          <p className="mt-1 text-sm text-gray-800">
            <strong className="text-brand-700">{review.pending}</strong> shared draft{review.pending === 1 ? '' : 's'}{' '}
            waiting
            {review.unassigned > 0 && (
              <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium text-amber-900">
                {review.unassigned} class unknown
              </span>
            )}
          </p>
          <p className="mt-1 text-xs text-gray-600">
            {Object.entries(review.by_source_dataset)
              .map(([ds, n]) => `${ds}: ${n}`)
              .join(' · ') || 'Nothing waiting.'}
          </p>
        </Link>
      )}

      <p className="mb-6 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
        This account deliberately has <strong>no access to school content</strong> — no school&apos;s questions,
        papers or patterns. It creates schools and issues the first SchoolAdmin invitation. It also reviews{' '}
        <strong>shared (global) drafts</strong> at <code>/super/review</code>, which belong to no school. From
        there, each school runs itself.
      </p>

      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {invite && (
        <section className="mb-6 rounded-md border-2 border-amber-400 bg-amber-50 p-4">
          <h2 className="font-semibold text-amber-900">
            Invitation for {invite.email} — {invite.school}
          </h2>
          <p className="mt-1 text-xs text-amber-800">{invite.note}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="max-w-full flex-1 overflow-x-auto rounded bg-white px-2 py-1 text-xs">
              {invite.invite_url}
            </code>
            <button
              className="btn-primary"
              onClick={() => {
                navigator.clipboard.writeText(invite.invite_url);
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
              }}
            >
              {copied ? 'Copied' : 'Copy link'}
            </button>
            <button className="btn-ghost" onClick={() => setInvite(null)}>
              Dismiss
            </button>
          </div>
          <p className="mt-2 text-xs text-amber-800">
            Expires {new Date(invite.expires_at).toLocaleString()}. It is stored hashed, so it cannot
            be shown again — if it is lost, use <em>Invite admin</em> to issue a new one.
          </p>
        </section>
      )}

      <section className="card mb-6 p-6">
        <h2 className="mb-1 text-lg font-semibold">Create a school</h2>
        <p className="mb-4 text-sm text-gray-600">
          Add the SchoolAdmin&apos;s email and you can hand them their sign-up link immediately.
        </p>
        <form onSubmit={onCreate} className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="school-name">
              School name
            </label>
            <input
              id="school-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Govt. High School, Attock"
              required
            />
          </div>
          <div>
            <label className="label" htmlFor="admin-email">
              SchoolAdmin email (optional)
            </label>
            <input
              id="admin-email"
              type="email"
              className="input"
              value={adminEmail}
              onChange={(e) => setAdminEmail(e.target.value)}
              placeholder="principal@school.pk"
            />
          </div>
          <div className="sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? 'Creating…' : 'Create school'}
            </button>
          </div>
        </form>
      </section>

      <section className="card p-6">
        <h2 className="mb-4 text-lg font-semibold">Schools</h2>
        {schools.length === 0 ? (
          <p className="text-sm text-gray-500">No schools yet.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-gray-500">
                <th className="pb-2">School</th>
                <th className="pb-2">Slug</th>
                <th className="pb-2">Tier B pool</th>
                <th className="pb-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {schools.map((s) => (
                <tr key={s.id} className="border-t border-gray-200">
                  <td className="py-2 font-medium">
                    <Link className="underline" href={`/super/schools/${s.id}`}>
                      {s.name}
                    </Link>
                  </td>
                  <td className="py-2 text-gray-500">{s.slug}</td>
                  <td className="py-2">
                    {s.enable_tier_b_pool ? (
                      <span className="badge bg-amber-100 text-amber-800">enabled</span>
                    ) : (
                      <span className="badge bg-gray-100 text-gray-600">off</span>
                    )}
                  </td>
                  <td className="py-2 text-right">
                    <button className="btn-ghost" onClick={() => inviteAgain(s)}>
                      Invite admin
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
