# Takedown procedure

**How a rights-holder asks us to remove content, and what we do when they do.**

This is an operational document, not legal advice. It exists so that a complaint
arriving on a Friday afternoon is handled the same way as one arriving on a Tuesday
morning, and so that the people handling it are not improvising under pressure.

| | |
|---|---|
| **Owner** | TODO — *name the person who owns this before launch* |
| **Contact** | `legal@<yourdomain>.pk` — **TODO: register this mailbox and add it to `/licenses`** |
| **Last reviewed** | 2026-10-08 |
| **Applies to** | Tier A (board-sourced), Tier B (third-party), teacher-imported, and AI-generated content |
| **Mechanism** | `POST /api/super/sources/{id}/purge` — **API only. There is no UI for this** (see §4 and deferred item **D-12**) |

---

## 1. Purpose

PaperDesk holds four kinds of question content. Three of them carry some risk that a
rights-holder — a board, a publisher, a dataset owner, or an MCQ site — will say "that
is ours, take it down". This document is the commitment we make about what happens next.

We publish it because a takedown process that only exists in someone's head is not a
process. It is also the cheapest mitigation we have: a rights-holder who can see a
serious, fast, working procedure is far less likely to escalate.

## 2. How a request reaches us

Any of these counts as a valid request. We do not require a particular form, and we do
not require the sender to be a lawyer.

- Email to `legal@<yourdomain>.pk`
- The takedown contact published on the public **`/licenses`** page
- A notice to any SchoolAdmin, forwarded to the owner the same day

**We do not require:** a court order, a specific legal form, or proof of ownership
before we act. If the claim is plausible we act first and verify as we go. The cost of
removing something we were entitled to keep is small; the cost of leaving something up
after being told to remove it is not.

## 3. The commitment

| Stage | Target | What happens |
|---|---|---|
| **Acknowledge** | **24 hours** | A human reply to the requester, naming the reference number and the person handling it. Not an auto-reply. |
| **Review** | **72 hours** | Identify every affected row, decide, and either purge or explain in writing why not. |
| **Purge** | within the 72 h | Content removed from the live bank (see §4). |
| **Report back** | with the decision | What was removed, how many items, and what remains if anything. |

The 72-hour figure is not arbitrary — it is the number already written into
`DATA_SOURCES.md` and the risk register (R-13), so this document is committing to
something the project has already claimed publicly.

**And every stage above is now backed by a mechanism**, which is the point of §4:
identifying the rows is one dry-run call, purging is one call, and proving what was
removed is one manifest hash. The window is not a hope.

### If we disagree

We say so in writing, with our reasoning, inside the same 72 hours. We do not go quiet.
Silence is the one response that reliably turns a complaint into a dispute.

## 4. Mechanism — what removal actually means

Two endpoints, both `SuperAdmin` only:

```
POST /api/super/sources/{source_id}/purge
POST /api/super/sources/{source_id}/reinstate
GET  /api/super/purges                      # the audit trail
```

**Any takedown request that names a `source_id` can be honoured in under five minutes:**
one dry run to see the blast radius, one purge to execute it, one copy of the manifest
hash to send back to the requester. That is the whole procedure; §4.1–§4.4 below are
each a single call.

> ### ⚠ There is no screen for any of this — it is API-only
>
> Nothing in the web UI exposes a purge. There is no button, no form, no admin panel row.
> Honouring a request today means a SuperAdmin calling the endpoints below with curl or
> an HTTP client, which is why this section is written as copy-pasteable commands rather
> than as a description of a page.
>
> Consequences you must plan around **now**:
>
> * The named owner (header table) has to be someone who can run a curl command, or has
>   someone who can. If that person is on leave, the 24-hour acknowledgement is at risk.
> * Practise this once before you need it. Purge a source you do not care about and
>   reinstate it — the whole round trip is two commands and it is fully reversible.
> * A SuperAdmin UI is logged as deferred item **D-12** in the risk register. It is
>   deliberately not here: a purge is serious, irrevocable-in-effect and restricted to
>   one role, and a half-built screen around it is a worse risk than a documented
>   command. The safety is in the server — dry run by default, reason and requester
>   required, manifest confirmation — not in the surface.

### 4.0 What counts as a `source_id`

The identifier in the URL is matched against the licence registry first
(`backend/seed_data/sources.json`) and then against the values actually stored on
question rows. Matching is forgiving about case, punctuation and spacing — the person
typing it is working from an email, not from our JSON — and unforgiving about meaning:
an identifier that matches nothing is a **404**, never a successful removal of nothing.

| You have | Use | Resolves via |
|---|---|---|
| A registry key | `ustad360` | registry |
| A registry name | `Ustad 360` | registry |
| A dataset | `urdummlu` (→ `MBZUAI/UrduMMLU`) | registry — covers **every** question it wrapped, all 50 Tier A + 12 Tier B |
| A short board name | `fbise` | registry — the question rows store `FBISE`, the registry says "FBISE — Federal Board past papers"; both work |
| Anything else we hold | `Teacher import — Second School` | database — a source does not have to be in the registry to be actionable |

That last row matters. A teacher who imports a bank from a commercial guide gives those
rows a source name of the form `Teacher import — <school>`, and a claim about them has
to be actionable even though no JSON file mentions them.

### 4.1 Dry run — see the blast radius first

`dry_run` **defaults to `true`**. The shortest possible request is the safe one; you
have to say so twice to remove anything.

```bash
TOKEN=<super-admin JWT>

curl -sS -X POST "https://<host>/api/super/sources/ustad360/purge" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "reason": "Rights-holder says the site content is not licensed for redistribution.",
        "requester": "Ustad 360"
      }' | python3 -m json.tool
```

```json
{
  "action": "dry_run",
  "dry_run": true,
  "purge_id": 41,
  "created_at": "2026-10-08T09:14:22.417000+00:00",
  "source_id": "ustad360",
  "resolved_source_name": "Ustad 360",
  "match_basis": "registry",
  "registry_match": true,
  "reason": "Rights-holder says the site content is not licensed for redistribution.",
  "requester": "Ustad 360",
  "affected_count": 12,
  "question_ids": [63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74],
  "by_status": {"quarantined": 12},
  "already_purged": 0,
  "papers_referencing": 3,
  "paper_ids": [12, 18, 21],
  "papers_exported": 2,
  "export_tracking": "last_exported_at — a paper counts once, the first time any format is downloaded; we do not count downloads",
  "slots_marked_source_removed": 0,
  "manifest_hash": "9f2c1b…(64 hex chars)",
  "reversible": true,
  "reverse_with": "POST /api/super/sources/ustad360/reinstate"
}
```

Read it in this order:

1. **`affected_count` / `question_ids`** — exactly what would go.
2. **`by_status`** — how many are `draft`, `active`, `quarantined`. Status is *not*
   overwritten by a purge, so this is also what they will come back as if reinstated.
3. **`papers_referencing` / `paper_ids`** — which teachers are affected, so you can
   tell them before they find out.
4. **`papers_exported`** — how many of those papers have already left the building in
   some format. This is the number a rights-holder actually asks about, and it is the
   reason `papers.last_exported_at` exists. It is a *timestamp*, not a download counter:
   it answers "was this handed out", not "how many times was it printed".
5. **`manifest_hash`** — SHA-256 over the canonical set of question ids and paper ids.
   A dry run and the purge that confirms it produce the **same** hash.

A dry run changes nothing. It is still written to the audit table (§4.5), because an
unanswered request is as much a part of the record as an executed one.

### 4.2 Purge

Add `"dry_run": false`. Pass the manifest hash from the dry run and the endpoint will
refuse (409) if the set has moved in the meantime — so "I removed the twelve items I
previewed" is a fact rather than a belief.

```bash
curl -sS -X POST "https://<host>/api/super/sources/ustad360/purge" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "reason": "Rights-holder says the site content is not licensed for redistribution.",
        "requester": "Ustad 360",
        "dry_run": false,
        "confirm_manifest_hash": "9f2c1b…(64 hex chars from the dry run)"
      }' | python3 -m json.tool
```

The response has the same shape as the dry run, with `action: "purge"`,
`slots_marked_source_removed` set to the number of paper slots that were marked, and
the identical `manifest_hash`.

Refusals, all of them deliberate:

| Status | When |
|---|---|
| 400 / 422 | `reason` or `requester` missing — an unattributed purge is a deletion with paperwork |
| 401 / 403 | not a SuperAdmin. A school cannot purge the shared bank, and cannot purge another school's rows |
| 404 | the `source_id` matches nothing we hold |
| 409 | `confirm_manifest_hash` does not match what is in the database now |

### 4.3 What "removed" means — and what it deliberately does not

**The question row is never deleted.** A purge sets four columns — `purged_at`,
`purged_by`, `purge_reason`, `purge_requester` — and the single visibility gate in
`QuestionRepository.visible_to` does the rest. This is a soft delete by design:

* papers already generated still reference the row, and a teacher does not lose their
  work because a rights-holder wrote to us;
* the audit trail still needs it;
* a claim that is withdrawn has to be reversible.

`status` and `tier` are **not** overwritten on the way out, so reinstating is an exact
undo rather than a guess.

**Papers are never deleted.** Each `paper_questions` slot that pointed at a purged
question is marked `source_removed_at` and records which `purge_id` marked it. The
paper stays viewable. On its next export:

* the question text, its options and its **model answer** are replaced by a single
  notice — in the PDF, in the DOCX, and in the QTI package. The notice is one string in
  `app/export/obligations.py`, so the three formats cannot word it differently, and the
  answer key cannot quietly keep the withdrawn content;
* the "About This Paper" page gains a line: *"N question(s) on this paper were withdrawn
  at the request of a rights-holder and are no longer shown."*;
* the source table still lists the source the paper drew from. **This is a decision, not
  an oversight:** the table is the historical record of what the paper used, and
  dropping the row would make that page less true, not more. What must disappear is the
  text, and it does.

A purged question also drops out of the public licence record — `/licenses` stops
counting it, because going on claiming to hold material we were asked to remove would
be worse than the gap it leaves.

### 4.4 Reinstate

```bash
curl -sS -X POST "https://<host>/api/super/sources/ustad360/reinstate" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"reason": "The rights-holder withdrew the claim — email of 2026-10-14."}'
```

A reason is required, as it was for the purge. Add `"purge_id": 41` to reverse one
specific purge; omit it and every question currently purged for that source comes back.
Slots marked by that purge are cleared, so every affected paper exports normally again.
Slots marked by a *different* purge are left alone.

### 4.5 The audit table — `source_purges`

Every dry run, purge and reinstate writes one row: `source_id`, `resolved_source_name`,
`action`, `actor_user_id`, `actor_email`, `reason`, `requester`, `affected_count`,
`manifest_hash`, `created_at`, plus a `detail` blob holding the counts and id list at
the moment of the action.

It is **append-only in the database, not merely by convention.** The migration installs
`BEFORE UPDATE` and `BEFORE DELETE` triggers on `source_purges` **and** on the existing
`audit_log` table, so the rule holds against a `psql` session or a data-fix script, not
just against code that happened to use our ORM (risk register R-48). `tests/test_
migrations.py::test_append_only_tables_reject_update_and_delete_at_the_database_level`
proves it with raw SQL.

One honest limitation: those are row-level triggers, which is all SQLite and PostgreSQL
offer. They fire on rows that exist. The guard protects the record, not an empty table.

### 4.6 Deliberately not built

| Not built | Why |
|---|---|
| Bulk purge across several sources in one call | One call, one source. The audit trail is clearer and a mistyped compound request cannot remove three times as much as intended. Run it twice. |
| Email to the requester | Needs SMTP, which the project does not have yet. The adapter exists (`app/mailer.py`, `MAIL_ADAPTER=smtp`); wiring it to this endpoint is the natural next step. The 24-hour acknowledgement is a human email today. |
| A public takedown form | The published contact address is enough for now, and a form is a new surface to secure. Listed as future work. |
| "Disable the source so it cannot be re-seeded" | Not part of this slice; use `excluded_sources` in `seed_data/sources.json` (§6 step 3) for the durable refusal. |

## 5. Audit

Every takedown is recorded, whether it ends in removal or in a reasoned refusal. The
record is append-only; nothing in this process is edited after the fact.

| Field | Why |
|---|---|
| Reference number | So the requester and we are talking about the same thing |
| Received at / acknowledged at | Whether the 24-hour commitment was met |
| Requester and claimed right | Who asked, and what they say they own |
| Source and rows identified | What was in scope |
| Decision and reasoning | Removal, or the written explanation if not |
| Actioned at | Whether the 72-hour commitment was met |
| Actor | Who decided |
| Outcome notification sent at | Whether the requester was told |

**Minimum retention: three years.** A takedown we cannot later prove we honoured is
worth very little.

Where the audit lives:

- Legal/complaint handling → this document's log (a table in the ops wiki is fine)
- Technical actions → the `source_purges` table (§4.5): every dry run, purge and
  reinstate, with the actor, the reason, the requester, the counts and the manifest
  hash, append-only **by database trigger**
- Everything else privileged → the existing `audit_log` table, which records user,
  school, timestamp, IP and user-agent, and is now append-only by the same trigger

## 6. After removal

1. Check the licence registry (`GET /api/licenses`). A purged source stops being
   counted automatically, so the public record is already correct — this step is a
   confirmation, not a correction.
2. If the content was Tier A and papers already exist containing it, those papers keep
   their attribution record. **We do not silently rewrite printed artefacts.**
3. Add the source to `excluded_sources` in `backend/seed_data/sources.json` with the
   reason, so it cannot be ingested again and so the refusal is public.
4. Update `DATA_SOURCES.md` §11 to `disabled`.
5. Record what happened in the risk register (R-13, R-47, R-48). The register is only
   useful if incidents feed back into it — and R-47 exists precisely because a
   published commitment with no mechanism behind it is the failure mode to avoid.

## 7. Tier B — the likely case

Most takedown risk sits in Tier B: third-party MCQ sites whose text the dataset
aggregator licensed to us, but who never licensed anything to us themselves.

Tier B is **off by default for every school** and can only be turned on by a
SchoolAdmin accepting a versioned liability disclaimer. That limits the blast radius,
but it does not remove the exposure. On a Tier B complaint:

1. Dry-run the purge with the site's registry key — `ustad360`, `mcqtimes`,
   `testpoint`, `etest`, `examaunty`, `gotest`, `pakmcqs` — or with the site's name as
   the requester wrote it (§4.0, §4.1). `affected_count` and `papers_referencing` are
   exactly the two numbers you need for the reply.
2. Purge across **all** schools — this is global content, and the endpoint is
   SuperAdmin-only precisely so that one call can reach all of it.
3. Add the site to `excluded_sources` in `backend/seed_data/sources.json` (§6 step 3)
   so it cannot be ingested again.
4. If a school has the pool switched on, tell them: their existing papers still work —
   the questions print a withdrawal notice — but the source is gone from the bank.

## 8. What this document does not cover

- **Defamation, privacy, or abuse reports** — different process, different owner.
- ** disputes between a school and its own teachers** — that is the flag/review queue
  (`/admin/review`), not a takedown.
- **AI-generated content** — there is no third-party rights-holder, so a takedown
  request is unlikely. A complaint about *accuracy* goes through the flag/review queue;
  a complaint about *defamation* goes to the general process.

---

## TODOs for the owner

| # | Item | Why it blocks launch |
|---|---|---|
| 1 | Register `legal@<yourdomain>.pk` and add it to `/licenses` | The contact in this document must actually exist |
| 2 | ~~Decide: build §4.2, or amend the published 72-hour window~~ **DONE (2026-10-08, Slice 2.5)** — the endpoint is built and tested; §4 documents it | — |
| 3 | Name the owner of this procedure | Currently "TODO" in the header |
| 4 | Stand up the complaints log (§5) with 3-year retention | The audit requirement has nowhere to live yet |
| 5 | Confirm retention of the audit trail with counsel (see `LEGAL_REVIEW_BRIEF.md`, question (d)) | Data-residency and retention are related |
| 6 | Wire the purge endpoint to the mailer so the requester gets the manifest hash automatically | The acknowledgement is a human email today; SMTP is configured but unused (§4.6) |
| 7 | Decide whether a public takedown form is needed at launch, or a contact address is enough | Listed as future work in §4.6 |
