'use client';

/**
 * /invite/<token> — the public sign-up page.
 *
 * No authentication: the token IS the credential. The page asks the server what the
 * token is for, shows exactly that (email, role, school, expiry), and only then asks
 * for a name and password. A used, revoked, superseded or expired token yields 410.
 */
import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import type { InvitationPreview } from '@/lib/types';

const ROLE_TEXT: Record<string, string> = {
  teacher: 'a teacher account',
  school_admin: 'a school administrator account',
  student: 'a student account',
};

export default function InvitePage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const token = typeof params?.token === 'string' ? params.token : '';

  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!token) return;
    api
      .invitationPreview(token)
      .then(setPreview)
      .catch((e) =>
        setLoadError(
          e instanceof ApiError && e.status === 410
            ? 'This invitation has already been used, cancelled, or has expired. Ask your school admin for a new link.'
            : 'This invitation link is not valid.',
        ),
      );
  }, [token]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError('Choose a password of at least 8 characters.');
      return;
    }
    if (password !== confirm) {
      setError('The two passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      await api.acceptInvitation({ token, full_name: fullName.trim(), password });
      setDone(true);
      setTimeout(() => router.push('/login'), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not complete sign-up');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-10">
      <div className="mb-6 text-center">
        <div className="mb-2 text-4xl">✉️</div>
        <h1 className="text-2xl font-bold text-gray-900">Set up your account</h1>
        {preview && (
          <p className="mt-1 text-sm text-gray-600">
            You have been invited as <strong>{ROLE_TEXT[preview.role] ?? preview.role}</strong> at{' '}
            <strong>{preview.school_name}</strong>.
          </p>
        )}
      </div>

      {loadError && (
        <div className="card p-6">
          <p className="text-sm text-red-700">{loadError}</p>
          <a className="btn-ghost mt-4 inline-block" href="/login">
            Back to sign in
          </a>
        </div>
      )}

      {!loadError && done && (
        <div className="card p-6 text-center">
          <p className="text-lg font-semibold text-emerald-700">Account created</p>
          <p className="mt-1 text-sm text-gray-600">
            Taking you to the sign-in page — use {preview?.email} and the password you just chose.
          </p>
        </div>
      )}

      {!loadError && !done && preview && (
        <form onSubmit={onSubmit} className="card p-6 shadow-sm">
          <div className="mb-4 rounded-md bg-gray-50 px-3 py-2 text-sm">
            <p className="text-gray-500">Signing up as</p>
            <p className="font-medium text-gray-900">{preview.email}</p>
            <p className="mt-1 text-xs text-gray-500">
              Link expires {new Date(preview.expires_at).toLocaleString()}
            </p>
          </div>

          <div className="mb-4">
            <label className="label" htmlFor="name">
              Full name
            </label>
            <input
              id="name"
              className="input"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
          </div>
          <div className="mb-4">
            <label className="label" htmlFor="pw">
              Choose a password
            </label>
            <input
              id="pw"
              type="password"
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
              required
            />
          </div>
          <div className="mb-5">
            <label className="label" htmlFor="pw2">
              Repeat the password
            </label>
            <input
              id="pw2"
              type="password"
              className="input"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              autoComplete="new-password"
              required
            />
          </div>

          {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

          <button type="submit" className="btn-primary w-full" disabled={busy}>
            {busy ? 'Creating your account…' : 'Create account'}
          </button>
        </form>
      )}

      {!loadError && !preview && !done && <p className="text-center text-sm text-gray-500">Checking your link…</p>}
    </main>
  );
}
