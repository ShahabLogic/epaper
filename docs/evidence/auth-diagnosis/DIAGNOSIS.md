# MEGA-TURN #3: login "logged out again / not auth" — Phase 0 diagnosis (read-only)

Status: diagnosis only. No auth code changed. Waiting for owner decision (STOP-AND-REPORT).

## Environment this run
- Sandbox restarted (uptime reset). Dev API :8000 and dev site :3000 restarted from the workspace.
- `dev.db` untouched by this diagnosis: 149 questions, 6 users, 0 papers, 0 audit rows (unchanged from the reset).
- Reproductions ran on a separate test stack: API :8001 on `/tmp/repro.db` (APP_ENV=test, PAPERDESK_TEST=1), web :3001 pointing at :8001. No dev.db writes.

## Result 1 — clean browser, fresh sign-in: WORKS
Script: `repro2.py`. Teacher, principal, and super admin each sign in from an empty localStorage.
Every `/api` call after sign-in returns 200 and carries `Authorization`. No 401. Landing pages render with data.

## Result 2 — stale token in localStorage: REPRODUCED
Script: `trace.py`, `race.py`. Token is an old/invalid one (`eyJ…AAAA`).
- Visiting `/login` with any `rsp_token` present makes the login page `router.replace()` straight to the landing page (`app/login/page.tsx` useEffect). The sign-in form is never shown.
- The landing page's API calls with the stale token return 401 (`Invalid or expired token`).
- `lib/api.ts` `endSessionIfUnauthorised()` clears localStorage and sends the user to `/login?expired=1`.
- Net: the user cannot sign in cleanly while an old token is stored. The owner browser very likely holds a token from before the dev.db reset or an earlier session.

## Result 3 — 401 message texts (verified against live API, `security.py`)
| Request state | HTTP | detail |
|---|---|---|
| no Authorization header | 401 | `Not authenticated` |
| garbage / bad signature / expired | 401 | `Invalid or expired token` |
| sub user id not in DB | 401 | `Account not found` |
| role or school claim differs from DB | 401 | `Your access has changed since you signed in — please sign in again` |
| valid token, account disabled or school inactive | 403 | `This account is disabled` / `This school is not active` |

## Result 4 — the owner's symptom, mechanism (partly reproduced)
"Not auth" most likely = the text `Not authenticated`. That is what a call returns once localStorage has been cleared. Its `hadToken` is false, so no redirect happens, and the page shows the error.
Likely sequence: an OLDER page or tab still holds the stale token and has requests in flight. Those 401s arrive after a fresh sign-in has saved the new token. `endSessionIfUnauthorised()` then calls `auth.clear()` and wipes the new session, with no check that the 401 came from the token currently stored.
- Code path confirmed by reading `lib/api.ts`.
- Observed in `twotab.py`: after tab B signed in, tab A was on `/login?expired=1`. That run was messy (tab B did not navigate; timing was unstable). The cross-tab clear is NOT yet cleanly reproduced. Treat as a strong hypothesis, not a confirmed fact.

## Not reproduced
- Dev-only failure on :3000 (dev.db) was not reproduced. Not tested via :3000 to avoid writing audit rows to dev.db. Owner should say which account and browser they used, or run one sign-in on :3000 after the decision.
- A 401 caused by a role/school mismatch needs a token from before the reset. None was available here.

## Proposed fixes (NOT applied — need owner decision)
1. `login/page.tsx`: do not auto-redirect when a token is stored. Verify it with `GET /api/auth/me` first, and clear it on failure. Always show the sign-in form.
2. `lib/api.ts`: in `endSessionIfUnauthorised`, clear only if the token that produced the 401 still equals the stored token. A late 401 from an old token must not wipe a new session.
3. `security.py` (optional): a clearer message for "stale token" than "Not authenticated" when a Bearer token is present.
4. Test: a Playwright test (`test_ui_*`) for (1) and (2), following the existing test pattern. Add to the suite.

## Scripts in this folder
- `repro2.py` clean sign-in for three roles (all 200)
- `repro3.py` clean vs stale vs wrong password
- `trace.py` ordered trace of stale-token sign-in
- `race.py` delayed stale calls
- `twotab.py` two-tab race (inconclusive, see above)
- `clean-teacher-login.png` screenshot from the clean run
