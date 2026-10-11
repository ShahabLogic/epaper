'use client';

/**
 * /admin — ONE school's control room. SchoolAdmin+.
 *
 * Everything on this page is scoped server-side to the signed-in admin's school:
 * the invitation list, the regenerate/revoke actions and the audit trail all 404 on
 * another school's ids. The invite link is shown once, exactly as the server issues it.
 */
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import Nav from '@/components/nav';
import { useRequireRole } from '@/lib/session';
import type {
  AdminSummary,
  AdminUser,
  AuditRow,
  Invitation,
  InvitationCreated,
  LicenseSource,
  TierBState,
} from '@/lib/types';

const STATUS_STYLE: Record<string, string> = {
  pending: 'bg-emerald-100 text-emerald-800',
  redeemed: 'bg-sky-100 text-sky-800',
  revoked: 'bg-red-100 text-red-700',
  expired: 'bg-gray-200 text-gray-600',
};

export default function AdminPage() {
  const user = useRequireRole('school_admin');
  const [summary, setSummary] = useState<AdminSummary | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [invites, setInvites] = useState<Invitation[]>([]);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<'teacher' | 'school_admin'>('teacher');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const [copied, setCopied] = useState(false);
  // ---- Tier B (quarantined third-party pool) --------------------------------
  const [tierB, setTierB] = useState<TierBState | null>(null);
  const [sources, setSources] = useState<LicenseSource[]>([]);
  const [acknowledged, setAcknowledged] = useState(false);
  const [tierBBusy, setTierBBusy] = useState(false);
  const [tierBNote, setTierBNote] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api.adminSummary().then(setSummary).catch((e) => setError(e.message));
    api.adminUsers().then(setUsers).catch((e) => setError(e.message));
    api.adminInvitations().then(setInvites).catch((e) => setError(e.message));
    api.adminAudit(20).then(setAudit).catch(() => undefined);
    api.tierBState().then(setTierB).catch(() => undefined);
    api.tierBSources().then((r) => setSources(r.sources)).catch(() => undefined);
  }, []);

  async function onEnableTierB() {
    if (!tierB) return;
    setTierBBusy(true);
    setTierBNote(null);
    try {
      const next = await api.tierBEnable(tierB.required_version, acknowledged);
      setTierB(next);
      setAcknowledged(false);
      setTierBNote('Tier B is now enabled for this school. Every use is recorded.');
      refresh();
    } catch (e) {
      setTierBNote(e instanceof Error ? e.message : 'Could not enable Tier B');
    } finally {
      setTierBBusy(false);
    }
  }

  async function onDisableTierB() {
    setTierBBusy(true);
    setTierBNote(null);
    try {
      setTierB(await api.tierBDisable());
      setTierBNote('Tier B is disabled. Papers already generated keep their badge.');
      refresh();
    } catch (e) {
      setTierBNote(e instanceof Error ? e.message : 'Could not disable Tier B');
    } finally {
      setTierBBusy(false);
    }
  }

  useEffect(() => {
    if (user) refresh();
  }, [user, refresh]);

  async function onInvite(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const invite = await api.adminInvite({ email: email.trim().toLowerCase(), role });
      setCreated(invite);
      setEmail('');
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the invitation');
    } finally {
      setBusy(false);
    }
  }

  async function regenerate(id: number) {
    setError(null);
    try {
      setCreated(await api.adminRegenerate(id));
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not regenerate');
    }
  }

  async function revoke(id: number) {
    setError(null);
    try {
      await api.adminRevoke(id);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not revoke');
    }
  }

  if (!user) return null;

  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <Nav title="School administration" subtitle={summary?.school.name} />

      <section className="card mb-6 flex flex-wrap items-center justify-between gap-3 p-5" data-testid="admin-analytics-link">
        <div>
          <h2 className="text-base font-semibold">Analytics</h2>
          <p className="text-xs text-gray-600">
            Bank composition, chapter × Bloom coverage, question usage, and papers per teacher, for this school.
          </p>
        </div>
        <a className="btn-primary" href="/admin/analytics">Open analytics</a>
      </section>

      {summary && (
        <section className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ['Teachers', summary.counts.teachers],
            ['Students', summary.counts.students],
            ['Papers', summary.counts.papers],
            ['Questions visible', summary.counts.questions],
          ].map(([label, value]) => (
            <div key={label as string} className="card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
              <p className="mt-1 text-2xl font-bold text-brand-700">{value}</p>
            </div>
          ))}
        </section>
      )}

      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {created && (
        <section className="mb-6 rounded-md border-2 border-amber-400 bg-amber-50 p-4">
          <h2 className="font-semibold text-amber-900">
            Sign-up link for {created.email} ({created.role === 'teacher' ? 'teacher' : 'school admin'})
          </h2>
          <p className="mt-1 text-xs text-amber-800">{created.note}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="max-w-full flex-1 overflow-x-auto rounded bg-white px-2 py-1 text-xs">
              {created.invite_url}
            </code>
            <button
              className="btn-primary"
              onClick={() => {
                navigator.clipboard.writeText(created.invite_url);
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
              }}
            >
              {copied ? 'Copied' : 'Copy link'}
            </button>
            <button className="btn-ghost" onClick={() => setCreated(null)}>
              Dismiss
            </button>
          </div>
          <p className="mt-2 text-xs text-amber-800">
            Expires {new Date(created.expires_at).toLocaleString()}. Links are stored hashed and can
            never be shown twice.
          </p>
        </section>
      )}

      <section className="card mb-6 p-6">
        <h2 className="mb-1 text-lg font-semibold">Invite a teacher</h2>
        <p className="mb-4 text-sm text-gray-600">
          We email the link when SMTP is configured; in this environment the adapter logs it and the
          link is shown here once.
        </p>
        <form onSubmit={onInvite} className="grid gap-4 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label className="label" htmlFor="invite-email">
              Email
            </label>
            <input
              id="invite-email"
              type="email"
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teacher@school.pk"
              required
            />
          </div>
          <div>
            <label className="label" htmlFor="invite-role">
              Role
            </label>
            <select
              id="invite-role"
              className="input"
              value={role}
              onChange={(e) => setRole(e.target.value as 'teacher' | 'school_admin')}
            >
              <option value="teacher">Teacher</option>
              <option value="school_admin">School admin</option>
            </select>
          </div>
          <div className="sm:col-span-3">
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? 'Creating…' : 'Create invitation'}
            </button>
          </div>
        </form>
      </section>

      <section className="card mb-6 p-6">
        <h2 className="mb-4 text-lg font-semibold">Invitations</h2>
        {invites.length === 0 ? (
          <p className="text-sm text-gray-500">No invitations yet.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-gray-500">
                <th className="pb-2">Email</th>
                <th className="pb-2">Role</th>
                <th className="pb-2">Status</th>
                <th className="pb-2">Expires</th>
                <th className="pb-2 text-right">Actions</th>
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
                  <td className="py-2 text-xs text-gray-500">
                    {new Date(i.expires_at).toLocaleString()}
                  </td>
                  <td className="py-2 text-right">
                    {i.status === 'pending' && (
                      <>
                        <button className="btn-ghost" onClick={() => regenerate(i.id)}>
                          Regenerate
                        </button>
                        <button className="btn-ghost text-red-700" onClick={() => revoke(i.id)}>
                          Revoke
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card mb-6 p-6">
        <h2 className="mb-4 text-lg font-semibold">People</h2>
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

      {/* ---------------------------------------------------- Tier B panel */}
      {tierB && (
        <section className="card p-6" id="tier-b">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Tier B question pool</h2>
            <span
              className={`badge ${
                tierB.active
                  ? 'bg-amber-100 text-amber-900'
                  : tierB.needs_reacceptance
                    ? 'bg-red-100 text-red-800'
                    : 'bg-gray-100 text-gray-700'
              }`}
            >
              {tierB.active
                ? 'ENABLED'
                : tierB.needs_reacceptance
                  ? 'NEEDS RE-ACCEPTANCE'
                  : 'DISABLED'}
            </span>
          </div>
          <p className="mb-3 text-sm text-gray-600">
            {tierB.question_count.toLocaleString()} questions from third-party MCQ sites sit
            in quarantine. They are <strong>not board-verified</strong>. Nothing in this pool
            is visible to anyone at this school — students included — until you accept the
            disclaimer below. Enabling is per school: it is never inherited from another
            school and never switched on automatically.
          </p>

          {tierB.needs_reacceptance && (
            <p className="mb-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
              The disclaimer wording has changed since this school accepted version{' '}
              <strong>{tierB.accepted_version}</strong>. Tier B stays off until an
              administrator accepts version <strong>{tierB.required_version}</strong>.
            </p>
          )}

          {tierB.active ? (
            <div className="rounded border border-amber-300 bg-amber-50 p-3">
              <p className="text-sm text-amber-900">
                Accepted version <strong>{tierB.accepted_version}</strong>
                {tierB.accepted_at ? ` on ${new Date(tierB.accepted_at).toLocaleString()}` : ''} ·{' '}
                {tierB.uses_recorded} recorded Tier B use
                {tierB.uses_recorded === 1 ? '' : 's'} on generated papers.
              </p>
              <button className="btn-primary mt-3" disabled={tierBBusy} onClick={onDisableTierB}>
                Disable Tier B
              </button>
              <p className="mt-2 text-xs text-amber-800">
                Disabling is immediate: no new paper will draw from the pool. Papers already
                generated stay available to your teachers, badge and all.
              </p>
            </div>
          ) : (
            <div className="rounded border border-gray-200 p-3">
              <p className="text-sm font-semibold text-gray-900">{tierB.disclaimer.title}</p>
              <p className="mt-1 whitespace-pre-line text-sm text-gray-700">
                {tierB.disclaimer.text}
              </p>
              <p className="mt-2 text-xs text-gray-500">
                Disclaimer version {tierB.disclaimer.version}. We record who accepted it, when,
                their IP address and browser — accepting is logged.
              </p>
              <label className="mt-3 flex items-start gap-2 text-sm text-gray-800">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={acknowledged}
                  onChange={(e) => setAcknowledged(e.target.checked)}
                />
                <span>
                  I have read the disclaimer and accept responsibility for Tier B content on
                  this school&apos;s papers.
                </span>
              </label>
              <button
                className="btn-primary mt-3"
                disabled={!acknowledged || tierBBusy}
                onClick={onEnableTierB}
              >
                Enable Tier B question pool
              </button>
            </div>
          )}

          {tierBNote && (
            <p className="mt-3 rounded border border-gray-200 bg-gray-50 p-3 text-sm text-gray-700">
              {tierBNote}
            </p>
          )}

          <h3 className="mb-2 mt-5 text-sm font-semibold uppercase tracking-wide text-gray-500">
            Upstream sources
          </h3>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-xs uppercase tracking-wide text-gray-500">
                <th className="py-1.5 pr-3">Source</th>
                <th className="py-1.5 pr-3">Licence</th>
                <th className="py-1.5 pr-3">Questions</th>
                <th className="py-1.5 pr-3">Status</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((s) => (
                <tr key={s.key} className="border-t border-gray-100">
                  <td className="py-1.5 pr-3">
                    {s.source_url ? (
                      <a
                        className="text-sky-700 underline"
                        href={s.source_url}
                        target="_blank"
                        rel="noreferrer noopener"
                      >
                        {s.name}
                      </a>
                    ) : (
                      s.name
                    )}
                  </td>
                  <td className="py-1.5 pr-3 text-xs">
                    {s.license_url ? (
                      <a
                        className="text-sky-700 underline"
                        href={s.license_url}
                        target="_blank"
                        rel="noreferrer noopener"
                      >
                        {s.license}
                      </a>
                    ) : (
                      s.license
                    )}
                  </td>
                  <td className="py-1.5 pr-3 text-xs text-gray-600">
                    {s.question_count.toLocaleString()}
                  </td>
                  <td className="py-1.5 pr-3 text-xs">
                    {s.enabled == null
                      ? '—'
                      : s.enabled
                        ? 'enabled for this school'
                        : 'quarantined'}
                    {s.last_disclaimer_accepted_at && s.enabled != null && (
                      <span className="block text-gray-500">
                        accepted {new Date(s.last_disclaimer_accepted_at).toLocaleDateString()}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-xs text-gray-500">
            Full licence record (public, no sign-in needed):{' '}
            <a className="underline" href="/licenses">
              /licenses
            </a>
          </p>
        </section>
      )}

      <section className="card p-6">
        <h2 className="mb-1 text-lg font-semibold">Recent activity</h2>
        <p className="mb-4 text-xs text-gray-500">
          Every invitation, redemption and sign-in is recorded — this is your school&apos;s trail only.
        </p>
        <table className="w-full text-sm">
          <tbody>
            {audit.map((a) => (
              <tr key={a.id} className="border-t border-gray-200">
                <td className="py-1.5 text-xs text-gray-500">
                  {new Date(a.at).toLocaleString()}
                </td>
                <td className="py-1.5 font-medium">{a.action}</td>
                <td className="py-1.5 text-xs text-gray-600">{a.actor ?? '—'}</td>
                <td className="py-1.5 text-xs text-gray-500">{a.entity_id ?? ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
