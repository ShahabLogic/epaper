'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ApiError, api, auth } from '@/lib/api';

/**
 * One sign-in form for all four roles. Where you land is decided by the SERVER
 * (`landing` in the login response), so the client never has to guess.
 *
 * The fields start EMPTY. Demo accounts are offered only when the server says so
 * (`/api/config` returns them only in development), so a production page carries no
 * credentials at all.
 */
type DemoAccount = { label: string; email: string; password: string; note: string };

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<DemoAccount[]>([]);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    setExpired(new URLSearchParams(window.location.search).get('expired') === '1');
    api.config().then((c) => setDemo(c.demo_accounts)).catch(() => setDemo([]));

    // A stored token is only a hint. Redirecting on its mere presence sent people with an old or
    // revoked token straight past this form into pages that then 401 — the sign-in form never
    // appeared. Confirm it with the server first; a stale one is cleared and the form stays up.
    const stored = auth.token;
    if (!stored) return;
    api
      .me()
      .then(() => {
        if (auth.token === stored) router.replace(auth.landing ?? '/dashboard');
      })
      .catch((err) => {
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          if (auth.token === stored) auth.clear();
          setExpired(true);
        }
      });
  }, [router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.login(email.trim().toLowerCase(), password);
      auth.save(res.access_token, res.teacher, res.landing);
      router.push(res.landing);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-10">
      <div className="mb-6 text-center">
        <div className="mb-2 text-4xl">📄</div>
        <h1 className="text-2xl font-bold text-gray-900">PaperDesk</h1>
        <p className="mt-1 text-sm text-gray-600">
          Board-pattern papers for PTB classes, with OMR sheet and answer key
        </p>
      </div>

      <form onSubmit={onSubmit} className="card p-6 shadow-sm">
        {expired && (
          <p className="mb-4 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="session-expired">
            Your session has ended. Sign in again to continue.
          </p>
        )}

        <div className="mb-4">
          <label className="label" htmlFor="email">
            Email
          </label>
          <input
            id="email"
            type="email"
            className="input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            required
          />
        </div>

        <div className="mb-5">
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            type="password"
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </div>

        {error && (
          <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
        )}

        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>

        {demo.length > 0 && (
          <div className="mt-5 rounded-md bg-amber-50 p-3 text-xs text-amber-900" data-testid="demo-accounts">
            <p className="font-semibold">Development demo accounts — click to fill</p>
            <p className="mt-1 text-[11px]">Shown only when the server runs with APP_ENV=development.</p>
            <ul className="mt-2 space-y-1">
              {demo.map((a) => (
                <li key={a.email}>
                  <button
                    type="button"
                    className="underline"
                    onClick={() => {
                      setEmail(a.email);
                      setPassword(a.password);
                    }}
                  >
                    {a.label}
                  </button>{' '}
                  — <code>{a.email}</code> / <code>{a.password}</code> ({a.note})
                </li>
              ))}
            </ul>
          </div>
        )}
      </form>

      <p className="mt-4 text-center text-xs text-gray-500">
        Invited by a school? Open the link from your email — it takes you straight to sign-up.
      </p>
    </main>
  );
}
