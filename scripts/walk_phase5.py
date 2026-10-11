"""Phase 5 browser walks, run against the TEST stack only (API :8001, web :3001, /tmp/walk.db).

Never points at dev.db. Setup (paper generation, edits) uses the API; every walked action
goes through the UI. Writes screenshots to docs/evidence/phase5/ and findings to
docs/evidence/phase5/findings.json.

Walks:
  A  version restore + diff on /paper/[id]
  B  D-02: archive a shared board question is refused with 409, shown on /admin/review
  C  SuperAdmin takedown: dry run -> purge -> paper shows "content removed"
  D  PDF export from /paper/[id] downloads a real PDF (no 401)
  E  /admin/analytics and /question-bank show real numbers
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8001"
WEB = "http://127.0.0.1:3001"
OUT = Path("/home/user/docs/evidence/phase5")
OUT.mkdir(parents=True, exist_ok=True)
FINDINGS: dict = {"walks": {}}


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:400]


def token(email, pw):
    s, b = api("POST", "/api/auth/login", body={"email": email, "password": pw})
    assert s == 200, (s, b)
    return b["access_token"]


def ui_login(page, email, pw):
    page.goto(f"{WEB}/login", wait_until="networkidle")
    page.fill("#email", email)
    page.fill("#password", pw)
    page.get_by_role("button", name=re.compile("Sign in")).click()
    page.wait_for_url(lambda u: "/login" not in u, timeout=20000)
    page.wait_for_load_state("networkidle")


def record(key, ok, **facts):
    FINDINGS["walks"][key] = {"ok": ok, **facts}
    print(f"[{'PASS' if ok else 'FAIL'}] {key}: {json.dumps(facts, ensure_ascii=False)[:400]}")


def main():
    t_teacher = token("teacher@school.pk", "physics123")
    t_principal = token("principal@school.pk", "principal123")
    t_super = token("super@paperdesk.pk", "super123")

    # Setup: one paper for walks A, C, D. Two edits so there is a version to restore.
    s, paper = api("POST", "/api/papers/generate", t_teacher,
                   {"pattern_code": "PB-BISE-C9-PHY", "school_name": "Demo School",
                    "session_label": "Walk paper"})
    assert s == 201, (s, paper)
    pid = paper["id"]
    api("PATCH", f"/api/papers/{pid}", t_teacher, {"session_label": "Walk v2 label"})
    api("PATCH", f"/api/papers/{pid}", t_teacher, {"session_label": "Walk v3 label"})
    s, full = api("GET", f"/api/papers/{pid}", t_teacher)
    urdu_items = sum(1 for sec in full.get("sections", []) for it in sec.get("items", [])
                     if it.get("source_dataset") == "MBZUAI/UrduMMLU")
    FINDINGS["setup"] = {"paper_id": pid, "items_from_urdummlu": urdu_items}

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ---- A: version restore + diff -------------------------------------------------
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        dialogs = []
        page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
        ui_login(page, "teacher@school.pk", "physics123")
        page.goto(f"{WEB}/paper/{pid}", wait_until="networkidle")
        try:
            page.wait_for_selector('[data-testid="paper-versions"]', timeout=20000)
            # option 0 is the current version (no restore button); pick an older one
            opts = page.locator('[data-testid="version-select"] option')
            page.locator('[data-testid="version-select"]').select_option(index=opts.count() - 1)
            page.wait_for_timeout(500)
            diff_text = page.locator('[data-testid="version-diff"]').first.inner_text() \
                if page.locator('[data-testid="version-diff"]').count() else ""
            page.screenshot(path=str(OUT / "A1-versions-diff-1366.png"), full_page=False)
            page.locator('[data-testid="restore-version"]').first.scroll_into_view_if_needed()
            page.locator('[data-testid="restore-version"]').first.click()
            page.get_by_text(re.compile("Restored|Nothing to restore")).first.wait_for(timeout=15000)
            page.wait_for_timeout(800)
            s, after = api("GET", f"/api/papers/{pid}", t_teacher)
            page.screenshot(path=str(OUT / "A2-after-restore-1366.png"), full_page=False)
            record("A_version_restore_diff", True,
                   diff_panel_text=diff_text[:200].replace("\n", " | "),
                   confirm_dialogs=dialogs, session_label_after_restore=after.get("session_label"))
        except Exception as exc:  # record, do not hide
            page.screenshot(path=str(OUT / "A-failure.png"), full_page=True)
            record("A_version_restore_diff", False, error=str(exc)[:300])
        ctx.close()

        # ---- B: D-02 409 on a shared board question -------------------------------------
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        ui_login(page, "principal@school.pk", "principal123")
        page.goto(f"{WEB}/admin/review", wait_until="networkidle")
        try:
            page.wait_for_selector('[data-testid="duplicate-pairs"], [data-testid="duplicates-empty"]', timeout=20000)
            pair = page.locator('[data-testid="duplicate-pair"]').first
            pair.scroll_into_view_if_needed()
            arch = pair.get_by_role("button", name=re.compile(r"Archive", re.I)).first
            disabled = arch.is_disabled()
            tip = arch.get_attribute("title") or ""
            page.screenshot(path=str(OUT / "B1-archive-disabled-on-shared-1366.png"), full_page=False)
            # The server's 409 is what the UI guard mirrors. Check it directly with the principal's token.
            t_p = token("principal@school.pk", "principal123")
            pairs = api("GET", "/api/admin/duplicates", t_p)[1]["open"]
            shared_pair = next(x for x in pairs if x["high"]["shared"])
            s409, body409 = api("POST", "/api/admin/duplicates/decide", t_p,
                                {"low_id": shared_pair["low"]["id"], "high_id": shared_pair["high"]["id"],
                                 "decision": "archive_high"})
            record("B_d02_409_shared_archive_refused", disabled and s409 == 409,
                   archive_button_disabled=disabled, tooltip=tip[:200],
                   server_status=s409, server_detail=str(body409)[:200])
        except Exception as exc:
            page.screenshot(path=str(OUT / "B-failure.png"), full_page=True)
            record("B_d02_409_shared_archive_refused", False, error=str(exc)[:300])
        ctx.close()

        # ---- C: takedown dry run -> purge -> content removed ----------------------------
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        c_dialogs = []
        page.on("dialog", lambda d: (c_dialogs.append(d.message), d.accept()))
        ui_login(page, "super@paperdesk.pk", "super123")
        page.goto(f"{WEB}/super/sources", wait_until="networkidle")
        try:
            row = page.locator('[data-testid="source-row"]').filter(has_text="UrduMMLU").first
            row.locator('[data-testid="open-takedown"]').click()
            page.wait_for_selector('[data-testid="takedown-panel"]', timeout=15000)
            page.get_by_label("Requester (the rights-holder)").fill("Walk test rights-holder")
            page.get_by_label("Reason").fill("Phase 5 walk: takedown flow check")
            page.locator('[data-testid="dry-run"]').click()
            page.locator('[data-testid="dry-run-result"]').wait_for(timeout=20000)
            dry_text = page.locator('[data-testid="dry-run-result"]').inner_text()
            page.screenshot(path=str(OUT / "C1-dry-run-1366.png"), full_page=False)
            page.locator('[data-testid="confirm-purge"]').click()
            page.locator('[data-testid="purge-result"]').wait_for(timeout=20000)
            purge_text = page.locator('[data-testid="purge-result"]').inner_text()
            page.screenshot(path=str(OUT / "C2-purged-1366.png"), full_page=False)
            # Paper now
            tpage = browser.new_context(viewport={"width": 1366, "height": 900}).new_page()
            ui_login(tpage, "teacher@school.pk", "physics123")
            tpage.goto(f"{WEB}/paper/{pid}", wait_until="networkidle")
            tpage.wait_for_timeout(1500)
            removed = tpage.locator('[data-testid="content-removed"]').count()
            tpage.screenshot(path=str(OUT / "C3-paper-content-removed-1366.png"), full_page=False)
            record("C_takedown_dry_run_purge_content_removed", removed > 0 and urdu_items > 0,
                   confirm_dialogs=c_dialogs,
                   dry_run=dry_text[:200].replace("\n", " | "), purge=purge_text[:200].replace("\n", " | "),
                   content_removed_notices_on_paper=removed, urdummlu_items_in_paper=urdu_items)
        except Exception as exc:
            page.screenshot(path=str(OUT / "C-failure.png"), full_page=True)
            record("C_takedown_dry_run_purge_content_removed", False, error=str(exc)[:300])
        ctx.close()

        # ---- D: PDF export -------------------------------------------------------------
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        responses = []
        page.on("response", lambda r: responses.append((r.status, r.url)) if "/pdf" in r.url else None)
        ui_login(page, "teacher@school.pk", "physics123")
        page.goto(f"{WEB}/paper/{pid}", wait_until="networkidle")
        try:
            # The PDF button opens the file inline in a new tab (openInTab), not as a download.
            dls = []
            ctx.on("download", lambda d: dls.append(d))
            with ctx.expect_page(timeout=30000) as pop_info:
                page.get_by_role("button", name=re.compile("Download PDF")).first.click()
            pop = pop_info.value
            # downloadAuthed opens about:blank synchronously, then navigates it to a blob: URL
            # once the fetch returns. Wait for that navigation; about:blank is not the result.
            try:
                pop.wait_for_url(lambda u: u.startswith("blob:"), timeout=30000)
            except Exception:
                pass
            try:
                pop.wait_for_load_state("load", timeout=10000)
            except Exception:
                # Headless Chromium has no PDF viewer: navigating a PDF blob turns into a
                # download and the navigation is aborted (ERR_ABORTED). Recorded as such below.
                pass
            pop_url = pop.url
            page.wait_for_timeout(1500)
            dl_names = [d.suggested_filename for d in dls]
            pop_title = pop.title()
            pdf_ok = [r for r in responses if r[0] == 200]
            page.wait_for_timeout(800)
            # Re-fetch the same endpoint with the teacher's token to capture the bytes and check the magic.
            t_t = token("teacher@school.pk", "physics123")
            req = urllib.request.Request(f"{API}/api/papers/{pid}/pdf",
                                         headers={"Authorization": f"Bearer {t_t}"})
            with urllib.request.urlopen(req) as r:
                head = r.read()[:5]
                ctype = r.headers.get("content-type")
            record("D_pdf_export_opens",
                   bool(pdf_ok) and head == b"%PDF-" and (pop_url.startswith("blob:") or bool(dl_names)),
                   popup_url_prefix=pop_url[:20], downloads=dl_names, popup_title=pop_title[:80],
                   pdf_status_200=bool(pdf_ok),
                   content_type=ctype, magic=head.decode(errors="replace"))
        except Exception as exc:
            page.screenshot(path=str(OUT / "D-failure.png"), full_page=True)
            record("D_pdf_export_opens", False, error=str(exc)[:300], pdf_responses=responses[-3:])
        ctx.close()

        # ---- E: analytics and question bank numbers ------------------------------------
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        ui_login(page, "principal@school.pk", "principal123")
        page.goto(f"{WEB}/admin/analytics", wait_until="networkidle")
        try:
            page.wait_for_selector('[data-testid="analytics-bank"]', timeout=20000)
            bank = page.locator('[data-testid="analytics-bank"]').inner_text()
            page.screenshot(path=str(OUT / "E1-admin-analytics-1366.png"), full_page=True)
            ok_a = bool(re.search(r"\d", bank))
            record("E1_admin_analytics_numbers", ok_a, bank_panel=bank[:300].replace("\n", " | "))
        except Exception as exc:
            page.screenshot(path=str(OUT / "E1-failure.png"), full_page=True)
            record("E1_admin_analytics_numbers", False, error=str(exc)[:300])
        page.goto(f"{WEB}/question-bank", wait_until="networkidle")
        try:
            page.wait_for_selector('[data-testid="bank-pager-status"]', timeout=20000)
            status = page.locator('[data-testid="bank-pager-status"]').inner_text()
            page.screenshot(path=str(OUT / "E2-question-bank-1366.png"), full_page=False)
            record("E2_question_bank_counts", bool(re.search(r"\d", status)), pager=status[:200])
        except Exception as exc:
            page.screenshot(path=str(OUT / "E2-failure.png"), full_page=True)
            record("E2_question_bank_counts", False, error=str(exc)[:300])
        ctx.close()
        browser.close()

    (OUT / "findings.json").write_text(json.dumps(FINDINGS, indent=2, ensure_ascii=False))
    passed = sum(1 for w in FINDINGS["walks"].values() if w["ok"])
    print(f"\nWALKS: {passed}/{len(FINDINGS['walks'])} passed; setup={FINDINGS['setup']}")


if __name__ == "__main__":
    main()
