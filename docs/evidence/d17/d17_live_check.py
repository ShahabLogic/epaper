"""D-17 live check against a running API (test database only, never dev.db).

Sequence: create a Physics question with a Physics SLO tag -> PATCH subject to Chemistry (expect 409
naming the stale code) -> confirm nothing changed -> PATCH with drop_stale_slos=true (expect 200,
tag dropped, audit row written). Usage: python d17_live_check.py http://127.0.0.1:8002
"""
import sys
import httpx

sys.path.insert(0, "/home/user/backend")
from app.config import (SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD)  # noqa: E402

BASE = sys.argv[1].rstrip("/")
OPTS = [{"label": "A", "text": "2 N", "is_correct": False}, {"label": "B", "text": "6 N", "is_correct": False},
        {"label": "C", "text": "8 N", "is_correct": True}, {"label": "D", "text": "10 N", "is_correct": False}]
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def login(c, email, pw):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


with httpx.Client(base_url=BASE, timeout=30) as c:
    t = login(c, TEACHER_EMAIL, TEACHER_PASSWORD)
    p = login(c, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    slo = c.get("/api/questions/slos?class_level=9&subject=Physics&chapter_no=3", headers=t).json()[0]
    body = {"class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq", "difficulty": "medium",
            "bloom_level": 3, "marks": 1, "stem_en": "D-17 live probe: a 4 kg body accelerates at 2 m/s2. Which force acts?",
            "answer_en": "8 N", "options": OPTS, "slo_ids": [slo["id"]]}
    r = c.post("/api/questions", headers=t, json=body)
    check("create Physics question with Physics SLO tag -> 201", r.status_code == 201, str(r.status_code))
    qid = r.json()["id"]
    check("tag attached on create", r.json().get("slo_codes") == [slo["code"]], str(r.json().get("slo_codes")))

    refused = c.patch(f"/api/questions/{qid}", headers=t, json={"subject": "Chemistry"})
    d = refused.json().get("detail", {}) if refused.headers.get("content-type", "").startswith("application/json") else {}
    check("subject change with stale tag -> 409", refused.status_code == 409, str(refused.status_code))
    check("409 names the stale code", isinstance(d, dict) and d.get("stale_slo_codes") == [slo["code"]], str(d.get("stale_slo_codes")))
    check("409 says how to confirm", isinstance(d, dict) and "drop_stale_slos=true" in d.get("message", ""))

    rows = c.get("/api/questions?class_level=9&subject=Physics&chapter_no=3&item_type=mcq&limit=1000", headers=t).json()
    still = next((q for q in rows if q["id"] == qid), None)
    check("after refusal: still Physics", still is not None and still["subject"] == "Physics")
    check("after refusal: tag still attached", still is not None and still["slo_codes"] == [slo["code"]])

    ok = c.patch(f"/api/questions/{qid}", headers=t, json={"subject": "Chemistry", "drop_stale_slos": True})
    check("confirmed subject change -> 200", ok.status_code == 200, str(ok.status_code))
    rows = c.get("/api/questions?class_level=9&subject=Chemistry&chapter_no=3&item_type=mcq&limit=1000", headers=t).json()
    after = next((q for q in rows if q["id"] == qid), None)
    check("after confirm: Chemistry, no SLO tags", after is not None and after["subject"] == "Chemistry" and after["slo_codes"] == [])
    audit = c.get("/api/admin/audit?limit=500", headers=p).json()
    drops = [a for a in audit if a["action"] == "question.slo_tags_dropped"]
    check("drop is audited (question.slo_tags_dropped)", bool(drops))

    # A safe refusal path also needs the in-app message shape the UI reads.
    print(f"\nSUMMARY {sum(ok_ for _, ok_ in results)}/{len(results)} checks passed")
sys.exit(0 if all(ok_ for _, ok_ in results) else 1)
