#!/usr/bin/env python3
"""Verify a running PaperDesk production stack end to end, through Caddy over HTTPS.

    python3 scripts/verify_prod_stack.py --env-file deploy/.env.production \
        --base https://paper.example.pk --report docs/evidence/prod-stack/verify_report.json

Checks: /api/health 200, the login page renders, the API and web containers run as non-root,
sign-in works (good and bad password), a paper is generated, and its PDF downloads as a real PDF.
Seeding is run only with --seed (it creates the demo content from the env file's seed values).
Certificate trust: pass --cacert, or the script reads Caddy's local root CA automatically when
the base URL is https://localhost.
"""
import argparse
import json
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker-compose.prod.yml")]


def load_env(path):
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    return values


def compose(env_file, *args, check=True):
    cmd = COMPOSE + ["--env-file", env_file] + list(args)
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=check)


def http(base, path, ctx, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=60) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default="deploy/.env.production")
    ap.add_argument("--base", default="https://localhost")
    ap.add_argument("--cacert", default="")
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    env_file = str(Path(a.env_file).resolve())
    env = load_env(env_file)
    results = []

    def check(name, ok, detail=""):
        results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300]})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))
        return ok

    cafile = a.cacert
    if not cafile and a.base.startswith("https://localhost"):
        cafile = tempfile.mktemp(suffix=".crt")
        out = compose(env_file, "exec", "-T", "caddy", "cat",
                      "/data/caddy/pki/authorities/local/root.crt")
        Path(cafile).write_text(out.stdout)
    ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()

    # 1. users inside the containers
    for svc in ("fastapi", "nextjs"):
        uid = compose(env_file, "exec", "-T", svc, "id", "-u").stdout.strip()
        check(f"{svc} runs as non-root", uid == "10001", f"uid={uid}")

    # 2. health and login page through Caddy
    st, _, body = http(a.base, "/api/health", ctx)
    check("GET /api/health = 200 via Caddy", st == 200, f"status={st} body={body[:80]!r}")
    st, ctype, body = http(a.base, "/login", ctx)
    html = body.decode("utf-8", "replace").lower()
    check("GET /login renders the sign-in form", st == 200 and "password" in html,
          f"status={st} type={ctype}")

    # The root must redirect to /login with a Location header (it once answered 307 with none).
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    try:
        urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ctx)).open(
            a.base + "/", timeout=30)
        check("GET / redirects to /login", False, "answered without redirecting")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
        check("GET / redirects to /login with a Location header",
              e.code in (307, 308) and loc.endswith("/login"), f"status={e.code} location={loc!r}")

    # 3. optional seed of demo content, then sign-in
    if a.seed:
        out = compose(env_file, "exec", "-T", "fastapi", "python", "-m", "app.seed", check=False)
        check("python -m app.seed exits 0", out.returncode == 0, out.stdout.strip()[-160:] or out.stderr.strip()[-160:])

    teacher = env.get("SLICE1_TEACHER_EMAIL", "")
    tpass = env.get("SLICE1_TEACHER_PASSWORD", "")
    st, _, _ = http(a.base, "/api/auth/login", ctx, "POST",
                    {"email": teacher, "password": "definitely-wrong-password"})
    check("bad password is refused (401)", st == 401, f"status={st}")
    st, _, body = http(a.base, "/api/auth/login", ctx, "POST", {"email": teacher, "password": tpass})
    token = json.loads(body).get("access_token") if st == 200 else None
    check("teacher signs in with the real password (200 + JWT)", bool(token), f"status={st}")
    if not token:
        return finish(results, a)

    st, _, body = http(a.base, "/api/patterns", ctx, token=token)
    patterns = json.loads(body) if st == 200 else []
    check("the seeded patterns are visible to the teacher", len(patterns) > 0, f"count={len(patterns)}")
    if not patterns:
        return finish(results, a)
    code = patterns[0]["code"]

    st, _, body = http(a.base, "/api/papers/generate", ctx, "POST",
                       {"pattern_code": code, "seed": 7, "school_name": "Verification School"}, token=token)
    paper = json.loads(body) if st in (200, 201) else {}
    check("paper generation returns 201", st in (200, 201), f"status={st} pattern={code}")
    pid = paper.get("id")
    st, ctype, pdf = http(a.base, f"/api/papers/{pid}/pdf", ctx, token=token)
    check("PDF downloads with application/pdf", st == 200 and "pdf" in ctype, f"status={st} type={ctype}")
    check("PDF bytes start with %PDF- and are non-trivial", pdf[:5] == b"%PDF-" and len(pdf) > 5000,
          f"{len(pdf)} bytes")
    if pdf[:5] == b"%PDF-":
        out_pdf = Path(a.report).with_suffix(".sample.pdf") if a.report else None
        if out_pdf:
            out_pdf.write_bytes(pdf)
    return finish(results, a)


def finish(results, a):
    failed = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    if a.report:
        Path(a.report).write_text(json.dumps({"base": a.base, "results": results}, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
