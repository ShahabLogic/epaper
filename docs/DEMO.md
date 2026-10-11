# Demo walkthrough — verify the product yourself

**How to use this.** Follow it top to bottom on a fresh database. Every step gives the
URL, the exact clicks, and the result you should see. Where a step can vary (random
draws, seeded content), it says what "correct" looks like rather than quoting a number
you won't match.

Screenshot references are files in `docs/evidence/` — open them alongside, but **trust
the live app over the screenshot**: the shots were taken mid-development and the app has
changed since.

---

## 0. Before you start

```bash
# 1. optional: a clean database (the API must be stopped; the old file is kept in backend/backups/)
scripts/reset_dev_db.sh

# 2. API  — http://localhost:8000
cd backend && bash run.sh

# 3. UI   — http://localhost:3000
cd frontend && npm run dev

# 4. sanity check
curl localhost:8000/api/config     # → {"app_env":"development","demo_accounts":[...]}
```

### The four accounts

| Role | Email | Password | Sees |
|---|---|---|---|
| Teacher | `teacher@school.pk` | `physics123` | Generate, Question Bank, Import, AI Drafts |
| SchoolAdmin | `principal@school.pk` | `principal123` | the above **plus** School and Review |
| Student | `student@school.pk` | `student123` | read-only; no Import, no AI Drafts |
| SuperAdmin | `super@paperdesk.pk` | `super123` | platform-wide; no school content |

`teacher@second.pk` / `physics123` is a **second school** — use it to check isolation.
You can also create a third one yourself at §2, which is the stronger test because you
watched it come into existence with nothing in it.

### The three patterns (you will be asked to pick one)

| Code | Marks | Status | Note |
|---|---|---|---|
| `PB-BISE-C9-PHY` | **60** | `verified · 5 secondary sources` | **the default.** The current 2026/27 ALP \| PECTAA scheme |
| `PB-BISE-C9-PHY-SLO` | **65** | `verified · official PDF` | BISE Attock's own SLO scheme — superseded but selectable |
| `CUSTOM-C9-PHY-ALT` | **51** | `custom` | labelled **NOT A BOARD SCHEME** |

The app **never silently picks a pattern for you** — the default comes from the data and
is shown selected, but you can always change it.

---

## 1. Login

**URL** `http://localhost:3000/login`
**Clicks** type email `teacher@school.pk` and password `physics123` → **Sign in**

The fields start **empty**; nothing is pre-filled and nothing signs you in automatically. In
`APP_ENV=development` the page also shows a *demo accounts* block with click-to-fill buttons.
In production that block is absent and no demo accounts exist (`GET /api/config` reports
`"app_env":"production"`, `"demo_accounts":[]`).

**Expected** You land on `/teacher`. The header shows your name, *Demo School*, and a
**TEACHER** role chip. The nav offers Generate, Question Bank, Import, AI Drafts.

**Try this** → log in as `student@school.pk` and confirm **Import** and **AI Drafts are
absent** from the nav. That is the read-only role.

**Screenshot** `docs/evidence/slice-02-01-login-four-roles.png`

---

## 2. Create a school and invite its SchoolAdmin

**URL** `http://localhost:3000/super` — log in as `super@paperdesk.pk` / `super123`.

> The page is **`/super`**, not `/super/schools`. There is no index at `/super/schools`
> — that path 404s. Only the per-school detail page at `/super/schools/{id}` exists.

**Read the banner first.** It says this account deliberately has **no access to school
content** — no questions, papers or patterns. It creates schools and issues the first
SchoolAdmin invitation; from there, each school runs itself.

**Clicks**

1. **Create a school** → name only, e.g. `Walkthrough High School`. The slug is derived
   automatically (`walkthrough-high-school`). Leave the SchoolAdmin email blank for now.
2. The new school appears in the **Schools** table. Its name links to
   `/super/schools/{id}`.
3. **Invite admin** on that row → a browser prompt asks for the email, e.g.
   `head@walkthrough.pk`.

**Expected**

- The school is created with **`enable_tier_b_pool: false`** — a brand-new school starts
  with the third-party pool **off**, and never inherits it from anywhere.
- An amber panel appears, headed **Invitation for head@walkthrough.pk — Walkthrough High
  School**, containing:
  - the note *"Copy this link now — it is shown only once. Regenerating it invalidates
    the old one."*;
  - the link itself, in a box, with a copy button;
  - the expiry — **72 hours** from issue;
  - a line saying it is **stored hashed**, so it cannot be shown again.
- The link is `http://localhost:3000/invite/<token>` — a 43-character token on the **UI**
  host, not the API host. The server builds the URL from the browser's `Origin`, so the
  same code yields the right host behind a real domain later.

> Calling the API from `curl` with no `Origin` header returns
> `http://127.0.0.1:8000/invite/<token>` — the API's own host, which a browser cannot
> use. Copy the link the UI shows you.

**Accept the invite.** Open the link. The page asks the server what the token is for and
shows exactly that and nothing else:

> You have been invited as **a school administrator account** at
> **Walkthrough High School**.

It lists the email and the expiry, then asks for your name and a password of **at least
8 characters**, typed twice. Passwords shorter than 8 are refused, as are mismatched
confirmations. On success it pauses a moment and sends you to `/login`.

**Log in as the new SchoolAdmin.** You land on a school with no questions of its own and
no papers. The shared bank (137 questions on a fresh seed) is visible; Demo School's
content is not.

**Then check isolation from the school you just made** — the same check as §14, but with
a tenant you created yourself rather than one the seed handed you:

| Do | Expect |
|---|---|
| Open `/question-bank` | 137 rows — none of them Demo School's authored or imported questions |
| Open `/papers` | empty |
| Generate a paper as `teacher@school.pk` (§4), then open that `/paper/{id}` while logged in as the new SchoolAdmin | **404 `Paper not found`** — never 403. The app does not confirm another school's row exists |
| Open the used invite link again | the page still renders, then says *"This invitation has already been used, cancelled, or has expired. Ask your school admin for a new link."* — underneath, the API returned **410** *"This invitation was already used"* |

**If you lose the link** — click **Invite admin** again. A new invite supersedes the
pending one and the old link stops working immediately. That is the recovery path,
because only the hash was ever stored.

---

## 3. CSV import

**URL** `http://localhost:3000/question-bank/import`

**Clicks**
1. **Download template** — a CSV with one worked example row per item type.
2. Fill in 2–3 MCQ rows, or use this, saved as `demo.csv`:

```csv
stem_en,option_a,option_b,option_c,option_d,correct,item_type,chapter_no,marks,difficulty,bloom_level
"Which unit measures force?",joule,newton,watt,pascal,B,mcq,3,1,easy,1
"What is momentum?",mass times velocity,mass times acceleration,force times time,energy per second,A,mcq,3,1,medium,2
```

3. **Choose file** → select `demo.csv`.
4. Map any column the importer did not auto-detect → **Preview**.
5. Read the preview: per-row errors and warnings. **Nothing is written yet.**
6. **Confirm import**.

**Expected**
- Preview shows a row-by-row table; bad rows are marked rather than silently dropped.
- After confirming: "Imported N questions".
- Go to `/question-bank` and find them. Each carries the badge
  **`Teacher-imported · Demo School`**.
- Deliberately break a row (leave `correct` as `Z`) and re-preview: it is flagged, not
  guessed at.

**Screenshots** `slice-03-01-import-empty.png` · `slice-03-02-import-errors.png` ·
`slice-03-03-import-ready.png` · `slice-03-04-import-done.png` ·
`slice-03-05-question-bank-badge.png` · `slice-03-10-xlsx-import.png`

---

## 4. Paper generation — all three patterns

**URL** `http://localhost:3000/teacher`

For **each** of the three patterns:

**Clicks**
1. Select the pattern card. Read its basis: source document name, year, whether it is
   current or superseded, and a clickable citation.
2. Session label, school name and watermark are pre-filled — change them if you like.
3. Leave **Show answer key** on.
4. **Generate paper →**

**Expected per pattern**

| Pattern | Marks | Sections | Correct looks like |
|---|---|---|---|
| `PB-BISE-C9-PHY` | 60 | A: 12 MCQ · B: 15 short (5 of 8, ×3) · C: 3 long (2 of 3) | 39 questions total |
| `PB-BISE-C9-PHY-SLO` | 65 | SLO scheme | 65 marks; badge says `verified · official PDF` |
| `CUSTOM-C9-PHY-ALT` | 51 | alternate split | 51 marks; card warns **NOT A BOARD SCHEME** |

On the paper page, confirm:
- the **pattern basis** is shown with its citation;
- **Variants A–Z** panel is present and says the paper has no variants yet;
- **⬇ Download PDF**, **⬇ DOCX**, **⬇ QTI** are all present;
- the last page is **About This Paper**.

**Screenshot** `slice-02-08-teacher-pattern-basis.png` · `slice-02-09-teacher-paper-preview.png`

---

## 5. Bloom meter

**URL** `http://localhost:3000/question-bank`

**Clicks** look at the header of the bank — the meter is there, no click needed. Then
filter: set **Bloom level = 3** and watch the list.

**Expected on a fresh seed** (137 questions). If you imported rows at §3, your total
is 137 plus however many you added — the **shape** of the distribution is what
matters, not the exact counts:

| Level | Count | Share |
|---|---|---|
| 1 Remember | 70 | 51% |
| 2 Understand | 34 | 25% |
| 3 Apply | 25 | 18% |
| 4 Analyse | 8 | 6% |

The verdict reads roughly: *"Understanding is under-represented by 34% against the board's
Table 2 mix — the bank needs rebalancing."*

The important part: the meter compares the bank against **the board's own Table 2
cognitive mix**, not an invented ideal. It is meant to say the bank is unbalanced —
that is the point, not a bug.

**Screenshots** `slice-04-01-bloom-meter.png` · `slice-04-04-filter-bloom.png`

---

## 6. SLO tagging

**URL** `http://localhost:3000/question-bank` — as `teacher@school.pk`.

**What the SLOs are.** 36 of them: four per chapter for chapters 1–9, split
9 knowledge / 18 understanding / 9 application. Each carries the **Authored** badge,
because the BISE Attock Table of Specifications we hold states the paper draws on 120
SLOs but does not list them — so this set is ours and is labelled as ours.

**On a fresh seed, coverage is 0 of 36.** No seeded question carries an SLO tag, so the
bank header reads `SLO coverage 0/36` until you add one. That is the starting state, not
a broken seed.

### Tag one

1. **Edit** any question — one you imported at §3 is a good subject.
2. In the editor, the **SLO** list shows that chapter's SLOs as checkboxes, each with
   its code, its text and its cognitive level, e.g.
   `PHY9-3.2` *Explain the relation between force, mass and acceleration.*
   (understanding).
3. Tick one or more → **Save**.

Changing the chapter **clears the ticked SLOs**. SLOs are chapter-scoped, so a tag that
no longer matches the chapter is dropped rather than silently kept.

### Where coverage surfaces

| Where | What you see |
|---|---|
| `/question-bank` header | `SLO coverage N/36` — counts SLOs with at least one question |
| the **SLO** filter | "Any SLO", then `PHY9-1.1 — State the base quantities…`; composes with chapter, type, Bloom and source |
| each row in the bank | its SLO codes as chips |
| `/admin/review` | the same chips on flagged questions |

### What the tag now does — read this before you test it

**Tags drive generation, but only when you turn matching on, and only for one pattern.**

- On `/dashboard`, select **PB-BISE-C9-PHY-SLO**. The toggle **Match cognitive quotas (SLO)**
  becomes available. Patterns with no published cognitive spec (`PB-BISE-C9-PHY`,
  `CUSTOM-C9-PHY-ALT`) show it disabled, with the tooltip *"This pattern has no published
  cognitive spec — using chapter-only selection."*
- Turn it on and choose a mode:
  - **Inclusive** (default): board, authored and inferred tags count.
  - **Strict**: only board and authored tags count. Section A will show a shortfall until
    its questions are reviewed, and the report says so.
- The split is the BISE Attock TOS, not an apportionment: Section A **K3 / U7 / A2**,
  Section B **K3 / U6 / A2**, Section C **K1 / U2 / A1**. The balance bar beside the toggle
  shows the requested split.
- Chapter quotas are never changed. Matching only changes *which* question fills a slot,
  and only with a question from the same chapter. If the pool cannot meet the split, the
  generator fills as many as it can at the requested level, falls back to any level in the
  chapter, and **says so**: `Section A: requested K=3/U=7/A=2, delivered K=3/U=5/A=2, 2 items fell back to any-level`.
- A chapter-restricted paper does not apply the split. The report says *"Cognitive quotas
  not applied: this paper is restricted to chapters …"*.

**Tag provenance is shown on every tag.** A tag can be `board` (a board document maps it;
none does today), `authored` (we tagged our own question), or `inferred` (our classifier
tagged someone else's question, and the source does not certify the level). An inferred tag
shows an amber **Inferred SLO · not board-certified** badge. The question's own provenance
(UrduMMLU, authored, board past paper) is a separate badge and is not changed by the tag.

**School certification (Slice 8).** A SchoolAdmin can certify an *inferred* tag for their own
school only. On `/question-bank` the inferred badge has a **Certify** button; certifying turns
the badge green: **School-certified SLO · <school name>**. **Undo** reverts it to inferred. Teachers
in that school see the green badge with no controls; teachers in other schools still see the
inferred badge, because the certification is stored per school and the shared bank row is not
changed. A certified tag counts as *non-inferred* in the disclosure. Every certify and undo
writes an audit row (`slo.certified` / `slo.decertified`).

**Where the disclosure appears.** `/paper/{id}` shows a *Cognitive split* panel with requested
against delivered K/U/A per section. The PDF, DOCX and About This Paper page carry the same
words:

| Inferred share of the classified items | What the About block says |
|---|---|
| 0% | nothing about inference |
| 1–50% | *Some items carry inferred cognitive tags — see report.* |
| 51–99% | *N of M items classified using inferred tags; the source does not certify their level.* |
| 100% | the caveat *leads* the page, the N-of-M line follows, and every section gets an inline note |

**Tagging is a review step, not a seed change.** Tier A MCQs and authored questions are
*proposed* a level by a heuristic that uses the TOS definitions. Proposals land on
`/admin/review` under **Cognitive-tag proposals (SLO)**. You confirm, override or skip each one;
ambiguous questions stay untagged and are listed at the bottom. Nothing enters the bank until
you sign off, and the commit step is separate. On a fresh seed, `slo_tag_proposals` is
populated and `question_slos` is empty, so generation with matching on will show every
section as a shortfall until tags are committed. That is the honest starting state.

**Coverage** (`SLO coverage N/36`) still counts only committed tags.

### And the SLO pattern

`PB-BISE-C9-PHY-SLO` (65 marks) is the SLO-based scheme: 12 MCQ + 8 of 11 short × 4 + 3 of 4
long × 7 = 65, taken from BISE Attock's own Table of Specifications. It is the only one of the
three patterns carrying chapter weightage (ch. 1–9: 12 / 12 / 14 / 12 / 10 / 10 / 10 / 14 / 6 %),
shown on the pattern card and **not used to pick questions**. It is also the only pattern with a
cognitive (K/U/A) spec, so it is the only one where the toggle above is enabled.

---

## 7. DOCX export

**URL** open any generated paper → `/paper/{id}`

**Clicks** **⬇ DOCX**

**Expected** A `.docx` downloads (~45 KB for a 60-mark paper). Open it in Word or
LibreOffice and confirm:

- title block, instructions, questions, and an answer key at the end;
- an **About This Paper** page with a source table;
- a **real Word footer** on every page reading:
  `Contains questions from UrduMMLU (CC-BY-4.0). See /licenses/urdummlu.`
- the paper code, and `VARIANT B` if it is a variant;
- the text is editable — that is the point of this format.

**Try this** → delete the footer in Word. It can be done. That trade is deliberate and
logged as risk **R-36**: an un-editable export is one schools retype, which loses the
attribution *and* the provenance.

**Screenshot / artefact** `docs/evidence/slice-05-paper-B.docx`

---

## 8. QTI export

**URL** same paper page

**Clicks** **⬇ QTI**

**Expected** A `.zip` (~37 KB). Unzip it and confirm:

- `imsmanifest.xml`, `assessment_test.xml`, and one file per question under `items/`;
- `ATTRIBUTION.txt` naming every source and its licence;
- open an MCQ item's XML: it has a `<correctResponse>` and standard `match_correct`
  response processing, so an LMS can auto-mark it;
- open a written item's XML: it carries the model answer but **no response processing**,
  so an LMS will *not* try to mark prose — it goes to a human.

**Try this** → import the zip into Moodle 4.x (Question bank → Import → IMS QTI 2.1).

**Artefact** `docs/evidence/slice-05-paper-B.qti.zip`

---

## 9. AI generation — offline provider

**URL** `http://localhost:3000/ai`

**Clicks**
1. Read the **amber banner** at the top. It must say a real language model is **not**
   configured, name the provider (`offline:offline-deterministic-v1`), name the judge
   (`offline-judge-v1`), and explain what the offline provider is.
2. Leave **Paste chapter text** selected → click **use the sample passage** (Newton's
   second law).
3. Chapter 3 · MCQ · How many **5** · topic `force momentum friction`.
4. **Generate drafts →**

**Expected**
- A run report: *requested 5 · produced N · kept N · rejected N*. Numbers vary — the
  passage has a limited number of sentences worth asking about. **Producing fewer than
  you asked for is correct behaviour, not a failure.**
- Each draft shows its options with the key marked ✓, the **judge's** verdict, the
  **sentence in your text it came from**, and its similarity to the nearest question you
  already hold.
- If anything was rejected, an amber box lists each one **with the reason**.

**Screenshots** `slice-06-01-provider-banner.png` · `slice-06-02-generate-form.png` ·
`slice-06-03-run-report.png` · `slice-06-04b-rejections-with-reasons.png`

---

## 10. Draft approval

**URL** same page, the **Awaiting your approval** panel

**Clicks** **✓ Approve** on one → then **✕ Discard** on another

**Expected**
- Approving: green notice, the item leaves the queue, and it appears in
  `/question-bank` carrying a permanent **`AI-generated`** badge.
- Discarding: the item disappears. It was never in the bank and never reached a paper.

### The three checks that matter

1. **A draft cannot reach a paper.** Before approving anything, go to `/teacher` and
   generate a paper. None of the unapproved drafts appear on it. This is structural —
   there is no setting to relax it.
2. **Approval does not launder provenance.** The approved question keeps its
   `AI-generated` badge for life, in the bank and on any paper it is printed on.
3. **Dedupe works.** Approve everything, then generate again from the same passage.
   The second run should keep **0** and reject all of them as duplicates of the bank —
   visible in `slice-06-04b-rejections-with-reasons.png`.

### And a printed paper says so

Generate papers until one draws an approved AI item, then open the PDF:

- footer of **every page**: `Contains AI-generated item(s), reviewed and approved by a
  teacher at this school.`
- About This Paper: a full paragraph stating they were drafted by a model, checked
  against the source text, approved by a teacher, and **are not board questions and
  carry no board endorsement**.

**Artefact** `docs/evidence/slice-06-paper-with-ai-item.pdf`

**Screenshots** `slice-06-05-approval-queue.png` · `slice-06-06-approved.png` ·
`slice-06-08-discarded.png`

---

## 11. Tier B — a legal safety check, not a cosmetic one

**Why this one is not optional.** Tier B is third-party question text from MCQ websites
that have granted us **no licence**; the dataset's CC-BY-4.0 covers the compilation, not
the underlying text. **Off** is both the default state and the state our published
`/licenses` page and takedown SLA describe. So if Tier B could ever be on by default, or
switched on without a recorded acceptance, the gap would be between what we told the
public and what the code does — the exact class of bug **R-47** exists to prevent.

Verify the gate. Don't just glance at the toggle.

### 1. Confirm it is OFF for both schools on a fresh seed

**URL** `http://localhost:3000/admin` as `principal@school.pk`.

- The toggle reads **off**, labelled **Enable Tier B question pool**.
- `GET /api/admin/tier-b` returns `enabled: false · active: false ·
  accepted_version: null · question_count: 12 · uses_recorded: 0`.
- Log in as `principal@second.pk` and confirm the same — and note that a school you
  created yourself at §2 also starts off.

### 2. Try to enable it without acknowledging

```bash
PRINCIPAL=$(curl -sS -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"principal@school.pk","password":"principal123"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -sS -X POST localhost:8000/api/admin/tier-b/enable \
  -H "Authorization: Bearer $PRINCIPAL" -H "Content-Type: application/json" \
  -d '{"disclaimer_version":"1.0","acknowledged":false}'
```

→ **400** *"The liability disclaimer must be acknowledged before Tier B can be enabled."*

### 3. Try it with a stale disclaimer version

The same call with `"disclaimer_version":"0.9"` and `"acknowledged":true`
→ **409** *"The disclaimer has been updated. Reload the page and read the current
version."* A school that accepted an old version cannot keep running on it after the
wording changes.

### 4. Enable it properly, and see what gets recorded

Read the disclaimer. It is four numbered acceptances, including that questions from the
pool are marked third-party **wherever they appear, including on printed papers**. Then
enable.

The response records `accepted_version: 1.0`, `accepted_at` and `accepted_by`, and a
`tier_b_consents` row is written with your **user id, school, time, IP address and
browser string**.

**Do this one next** → after enabling, open `/admin/sources`. Ustad 360 now reads
**12 questions, enabled**. That is the third-party pool you just accepted
responsibility for, named on screen.

### 5. Confirm the effect is real, and per-school

| Check | Expect |
|---|---|
| `teacher@school.pk` → `/question-bank`, Tier B **off** | **137** questions, **0** Tier B |
| the same teacher, Tier B **on** | **149** questions, **12** marked Tier B |
| `teacher@second.pk` at that same moment | **137**, 0 Tier B — the toggle never crosses tenants |
| `/api/admin/tier-b` → `uses_recorded` | counts every draw from the pool |

### 6. Turn it back OFF before you go on

Disable it, then confirm `enabled: false` and that the teacher's count returns to 137.
The consent row **stays** — disabling removes access, it does not erase who accepted
what, when, and from which IP. Leave the demo in its default state.

**Screenshots** `slice-03-08-admin-tier-b-off.png` · `slice-03-09-admin-tier-b-on.png`

---

## 12. `/licenses` page

**URL** `http://localhost:3000/licenses`

**Clicks** none — it is public. Log out first if you want proof.

**Expected**
- Every source we hold, with licence, licence URL, and the exact required attribution
  string.
- A statement of limitation for UrduMMLU: CC-BY-4.0 covers the dataset's compilation
  and metadata, and **may not clear the underlying question text**.
- The **excluded** sources with reasons — PCTB (hard blocker) and `model-paper.com`
  (wrong jurisdiction).
- A takedown contact.

All of it is generated from `backend/seed_data/sources.json` merged with **live counts
from the database** — nothing is hardcoded, so the page cannot drift from the data.

**The counts to expect on a fresh seed** — these are live numbers, which makes them a
regression test as well as a checklist:

| Source | Questions | Quarantined |
|---|---|---|
| `urdummlu` | 62 | 12 |
| `fbise` | **50** | 0 |
| `ustad360` | 12 | 12 |
| `mcqtimes`, `testpoint`, `etest`, `examaunty`, `gotest`, `pakmcqs` | 0 | 0 |

FBISE reading **50** is the one to look at. It read **0** until the counting matched on
the source key stored on each row instead of the registry's display name — the same
single-matcher fix that drives the purge counts at §16. The six zero rows are correct,
not empty by accident: we hold nothing from those sites, and a purge aimed at one of
them returns 404 naming what we do hold, rather than silently succeeding.

**Screenshot** `slice-03-07-licenses-public.png`

---

## 13. PDF download from every pattern

**For each** of the three patterns: generate a paper (§4) → **⬇ Download PDF** → **open
it**. Don't check the filename and move on; open all three.

**Expected in all three** — each renders 8–9 pages:

| Check | Where | What it should say |
|---|---|---|
| **Cover** | page 1 | school name, session · *Academic Session 2026–2027*, the paper title, class / subject / time, and a roll-number block |
| **Watermark** | **every page** | the school name, faint, at the top — including on the OMR sheet, the answer key and the About page. On page 1 it appears **twice**: once as the watermark, once as the institution heading |
| Section instructions | each section | e.g. *Attempt any FIVE parts from each of Q.2, Q.3 and Q.4* |
| Urdu | Tier A rows | Nastaliq, right-to-left, no clipping or overlap |
| **OMR sheet** | its own page | **OMR ANSWER SHEET — Physics (Class 9)**, then *Use a blue or black ballpoint. Fill the bubble completely. One bubble per question.*, over a numbered grid of A/B/C/D bubbles |
| **Answer key** | last pages | **ANSWER KEY — TEACHER COPY (NOT FOR DISTRIBUTION)** — MCQs as a compact grid, then a *Q# / Question / Model answer* table for the written items |
| **About This Paper** | last page | see below |
| **Footer** | **every page** | `Contains questions from UrduMMLU (CC-BY-4.0). See /licenses/urdummlu.` alongside `Page N of M` |
| `VARIANT B` | page 1 | if it is a variant |

A verified page map, from the 60-mark pattern on a fresh seed (9 pages):

`1 cover · 2 Section A · 3 Section B · 4 Section C · 5 OMR · 6 answer key · 7–8 model
answers · 9 About This Paper`

Your page count will shift by a page between patterns — the **order** is what should
hold.

**The About This Paper page, in full.** It is the page most worth reading closely. It
carries the paper code, the board pattern with its verification badge, the `Generated`
timestamp, the randomisation seed, the total question count, and a **source table** of
every dataset the paper actually drew from with a per-source question count — on a fresh
bank that is `Authored content (this project) 27` and `MBZUAI/UrduMMLU (FBISE) 12`,
totalling the 39 questions. Then the attribution line, and the Tier B line:

> Tier B pools (third-party sources) are disabled for this school. No question on this
> paper comes from a third-party pool.

**And the one thing worth checking carefully** → that page must match what the paper
actually contains. If the paper has AI items, it says so; if Tier B is enabled but
unused, it says that too. A footer that says "all items are original, authored works" on
a paper containing model output is a **bug** — it happened once (see risk **R-41**) and
there is now a test that fails the build if it comes back.

**Artefacts** `slice-05-variant-B.pdf` · `slice-06-paper-with-ai-item.pdf` ·
`sample-official-slo-pattern-65.pdf` (the 65-mark SLO pattern) ·
`slice-03-sample-with-imported-questions.pdf` (with imported rows)

---

## 14. Cross-tenant isolation (worth two minutes)

Do this with any two of the accounts above — or with the school you created yourself at
§2, which is the version worth doing once.

| Check | Expected |
|---|---|
| Log in as `teacher@second.pk` → `/question-bank` | none of Demo School's authored or imported questions |
| Import a question as `teacher@school.pk`, then look as `teacher@second.pk` | invisible |
| Generate a paper in one school, open its `/paper/{id}` URL while logged into the other | **404**, never 403 — the app never confirms another school's row exists |
| Try `/api/ai/drafts` as the other school | empty list; approving or rejecting our draft id returns **404** |

**Screenshot** `slice-03-06-other-school-cannot-see.png`

---

## 15. If something looks wrong

| Symptom | Most likely cause |
|---|---|
| `no such column: papers.variant_code` | the API is running old code against a new DB, or vice versa. Stop the API, `rm -f backend/slice1.db`, restart |
| Numbers in this guide don't match | you are not on a fresh DB, or the bank has grown. Counts are live; structure is not |
| The AI page says a real model is answering | it should not — `AI_PROVIDER` is unset, so it uses the offline provider. See `PROVIDER_SETUP.md` |
| Footer missing on the PDF | a test should have failed. Run `cd backend && python3 -m pytest tests/ -q` |
| A question shows as *content removed* | someone ran a purge. Check `GET /api/super/purges` and reinstate (§16) |

**Full test suite** — `cd backend && python3 -m pytest tests/ -q` → **176 passed**.

---

## 16. Takedown — purge a source (Slice 2.5)

**There is no UI for this, deliberately.** Removing every question from a source is a
platform action with no undo button in a browser, so it is SuperAdmin-only and reached
through the API. That also makes it the one section here you run from a terminal.

Every step below is reversible, and the first one changes nothing at all.

```bash
# 0. a SuperAdmin token
SUPER=$(curl -sS -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"super@paperdesk.pk","password":"super123"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
```

| # | Do | Expect |
|---|---|---|
| 1 | `curl -sS -X POST "localhost:8000/api/super/sources/ustad360/purge" -H "Authorization: Bearer $SUPER" -H "Content-Type: application/json" -d '{"reason":"dry run","requester":"Ustad 360"}'` | `action: "dry_run"`, `affected_count: 12`, `by_status: {"quarantined": 12}`, `papers_referencing: 0`. **Nothing changed** — check `/question-bank` if you like |
| 2 | The same call with `"dry_run": false` and `"confirm_manifest_hash": "<hash from step 1>"` | `action: "purge"`, `affected_count: 12`, `slots_marked_source_removed: 0` (no paper used it yet), and the **same** `manifest_hash` |
| 3 | `curl -sS "localhost:8000/api/licenses"` | Ustad 360 is gone from the counts — a purged source is not one we still claim to hold |
| 4 | `curl -sS -X POST "localhost:8000/api/super/sources/ustad360/reinstate" -H "Authorization: Bearer $SUPER" -H "Content-Type: application/json" -d '{"reason":"dry run finished"}'` | `action: "reinstate"`, `affected_count: 12`, `by_status: {"quarantined": 12}` — **the original status came back**, because a purge never overwrites it |
| 5 | `curl -sS "localhost:8000/api/super/purges" -H "Authorization: Bearer $SUPER"` | three rows: `dry_run`, `purge`, `reinstate`, newest first, all with the same 64-character manifest hash |
| 6 | As `teacher@school.pk`, try step 2 | **403** — a school cannot purge the bank |
| 7 | `curl -sS -X POST "localhost:8000/api/super/sources/no-such-source-xyz/purge" …` | **404** naming the sources we do hold, not a silent success |

**The interesting case is a purge that hits a paper.** Generate a paper first (§4),
download its PDF once (§13), then purge a source the paper actually drew from — `fbise`
is the 50-question Tier A slice, so on a fresh bank it will hit all 12 Section A
questions:

| Check | Expected |
|---|---|
| `GET /api/papers/{id}` | still **200** — the paper is not deleted. 12 items come back with `content_removed: true` and empty `stem_en` / `options` / `answer_en` |
| `GET /api/papers/{id}/pdf` | `Content removed. This question was withdrawn at the request of the rights-holder and is no longer shown.` in place of each of the 12 — and the **answer key** shows `— (content removed)`, not the answer |
| Same for `/docx` and `/qti` | the notice replaces the stem; the QTI item carries `content_removed: true` and no `correctResponse` |
| About This Paper page | *"12 question(s) on this paper were withdrawn at the request of a rights-holder and are no longer shown."* |
| Generate another paper on the same pattern | **422**, `Section A: need 1 from chapter 1, only 0 in the visible bank` — all 50 Tier A MCQs are gone and Tier B is quarantined, so the pattern cannot be filled. It fails loudly rather than printing a paper with holes |
| Reinstate, then re-download the PDF | every question is back, every notice is gone — the paper reads as it did before (only the `Generated` timestamp on the About page changes) |

**Artefacts** `slice-2_5-paper-before-purge.pdf` vs
`slice-2_5-paper-with-withdrawn-content.pdf` (the same 9-page paper, before and after),
and the page renders `slice-2_5-page1-withdrawn-notices.png` /
`slice-2_5-page9-about-withdrawal.png`.

**The full procedure, with the curl commands written out and the reasoning behind each
refusal, is [`docs/TAKEDOWN.md`](TAKEDOWN.md) §4.**
