/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Production image: a self-contained server for Docker; native on Vercel.
  output: process.env.VERCEL ? undefined : 'standalone',
  // The browser tests run a second dev server (port 3001) from the same source tree; it
  // needs its own build directory so the two do not fight over .next.
  distDir: process.env.NEXT_DIST_DIR || '.next',
  /**
   * The user's browser cannot reach the sandbox's localhost, so every /api call
   * is made to a RELATIVE url and proxied by the Next server to the FastAPI
   * service. This is what makes the preview work behind https://{port}-{id}.e2b.app
   */
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: `${process.env.BACKEND_URL || 'http://127.0.0.1:8000'}/api/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
