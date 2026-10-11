import { redirect } from 'next/navigation';

// Rendered per request. Without this, Next prerenders "/" at build time and bakes the redirect
// into a static error page that is served with a 307 and no Location header (found on the
// production stack; see docs/DEPLOYMENT.md §Troubleshooting).
export const dynamic = 'force-dynamic';

export default function Home() {
  redirect('/login');
}
