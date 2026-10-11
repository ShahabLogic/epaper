# Provider setup — adding a real AI model

**Everything on this page is environment variables. There is no code change.**

The AI pipeline is already built and working against the deterministic offline provider.
Switching to a real language model is configuration, because the provider is abstracted
behind one method:

```python
complete(*, system: str, user: str, temperature: float = 0.7) -> str
```

That is the whole contract. Implement it and you are a provider.

---

## 1. The short version

```bash
# .env at the repo root, or exported in the environment
AI_PROVIDER=openai
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o-mini
AI_JUDGE_MODEL=gpt-4o
OPENAI_API_KEY=sk-...
```

Restart the API. The `/ai` screen's banner changes from amber to neutral and names the
model. Nothing else in the app changes.

---

## 2. The variables

| Variable | Default | What it does |
|---|---|---|
| `AI_PROVIDER` | `offline` | `offline` = deterministic, no network, no key. `openai` = any OpenAI-compatible Chat Completions endpoint. An unrecognised value **degrades to offline** rather than crashing. |
| `AI_BASE_URL` | `https://api.openai.com/v1` | The endpoint. This is what makes one adapter cover many vendors. |
| `AI_MODEL` | `gpt-4o-mini` | The model that **writes** questions. |
| `AI_JUDGE_MODEL` | *(empty)* | The model that **checks** them. **Must be set when `AI_PROVIDER=openai`** — see §4. |
| `OPENAI_API_KEY` | *(empty)* | Read from the environment at call time. Never a field, never logged, never stored in the database. |
| `AI_TIMEOUT_SECONDS` | `60` | Per-request timeout. |
| `AI_TEMPERATURE` | `0.7` | Generation temperature. The judge is always called at `0.0`. |
| `AI_DEDUPE_THRESHOLD` | `0.55` | How similar a generated item may be to an existing question before it is rejected as a duplicate. Raise it to allow closer paraphrases; lower it to be stricter. |

### How the key is handled

The adapter reads `OPENAI_API_KEY` from the environment **when the call is made**. It is
never a constructor argument, never an object attribute, and never a database column —
so no caller can possess it, and there is nothing to accidentally serialise.

Provider errors report the HTTP status plus a bounded 200-character excerpt. They never
echo the response body, which can contain key fragments.

---

## 3. Pointing at different vendors

One adapter covers all of these, because they all speak Chat Completions. Change
`AI_BASE_URL` and the key; nothing else moves.

| Vendor | `AI_BASE_URL` | `AI_MODEL` example | Key env var |
|---|---|---|---|
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` | `OPENAI_API_KEY` |
| **Gemini** (OpenAI-compat gateway) | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.0-flash` | `OPENAI_API_KEY` |
| **Groq** | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` | `OPENAI_API_KEY` |
| **Together** | `https://api.together.xyz/v1` | `meta-llama/Llama-3.3-70B-Instruct-Turbo` | `OPENAI_API_KEY` |
| **Ollama** (self-hosted) | `http://localhost:11434/v1` | `llama3.1` | *(not needed)* |
| **vLLM** (self-hosted) | `http://your-host:8000/v1` | your served model | *(not needed)* |

**Self-hosting is the interesting case for a school deployment.** It keeps the chapter
text — which may be a copyrighted textbook — inside the school's own network, and it
removes the third-party processor from the picture entirely. Set `AI_BASE_URL` at the
school's box and the rest is unchanged.

For a vendor with a genuinely different API shape (Anthropic's native Messages API is
the obvious one), add a class implementing `complete()` and register it in
`app/ai/providers.get_provider`. That is the only code that would need touching.

---

## 4. Generator vs judge — which model for which

This is the one decision that is not purely operational.

The pipeline is **generate → judge with a different model → dedupe**. If the judge is the
same model as the generator, the review step is the author marking its own homework: it
will look like it is working and will catch much less.

| Role | What it does | What to pick |
|---|---|---|
| **Generator** (`AI_MODEL`) | Writes question drafts from the supplied passage | A **fast, cheap, instruction-following** model. This is the high-volume call. `gpt-4o-mini`, `gemini-2.0-flash`, `llama-3.3-70b`. |
| **Judge** (`AI_JUDGE_MODEL`) | Decides whether each draft is grounded in the passage, self-contained, and unambiguous | A **stronger, slower** model from a **different family** if you can. Cross-vendor is better than cross-size: generate with `gpt-4o-mini`, judge with `gemini-2.0-flash` or Claude. |

Concrete starting points:

- **OpenAI only:** generate `gpt-4o-mini`, judge `gpt-4o`.
- **Cross-vendor (preferred):** generate `gpt-4o-mini` (OpenAI), judge
  `gemini-2.0-flash` (Google) — needs two keys, so it needs a second key variable; see
  the note below.
- **Self-hosted:** generate `llama3.1:8b`, judge `llama3.1:70b` — same family but a real
  capability gap, which is the point.

> **Note on two vendors.** `OpenAICompatibleProvider` takes an `api_key_env` argument, so
> a second endpoint with its own key is a constructor argument, not a rewrite. The
> registry in `get_judge_provider` is where you would wire it. Not built, because it is
> not needed until someone actually wants it.

### The judge model is mandatory

If you set `AI_PROVIDER=openai` and leave `AI_JUDGE_MODEL` unset, the app **refuses to
run the pipeline** with an error telling you to set it. It does not silently fall back to
the generator's model.

That was a deliberate change. The original behaviour fell back quietly, which would have
left the judge looking like it worked while being decorative — the failure R-44 exists to
prevent, and invisible.

If you *genuinely* want the same model for both, set `AI_JUDGE_MODEL` to that model's
name explicitly. It is then allowed, warned about in the logs, and the choice is recorded
on every run row so a reviewer can see the check was self-referential.

---

## 5. What changes, and what does not

**Changes:** the quality of the drafts, and the cost per run. Nothing else.

**Does not change, whatever provider you use:**

- Every generated item still lands as a **draft** and is invisible to the bank and to
  paper generation until a teacher approves it. There is no setting that relaxes this.
- Every item is still grounded in the passage you supply, judged, and deduped.
- Every rejection is still recorded with its reason.
- AI content is still disclosed on every page of every export.
- The audit row still records which provider and model answered, and
  `is_real_model` is persisted, so history stays truthful after you change providers.

---

## 6. Verifying it worked

1. `curl localhost:8000/api/ai/providers` — should report `is_real_model: true` with
   your provider and model names.
2. Open `/ai`. The banner should be neutral (not amber) and name the model. If it is
   still amber, the config did not take — the API reads these at startup, so restart it.
3. Generate five drafts. Compare them with what the offline provider produced: a real
   model should produce more varied and more natural questions.
4. Check the run history at the bottom of the page: `kept` and `rejected` counts, and
   the reason for every rejection.

### If the provider is unreachable

You get a **422** with the provider's message, not a 500 and not a silently empty result.
Nothing is written. Common cases:

| Error | Cause |
|---|---|
| `OPENAI_API_KEY is not set` | The key is missing from the environment |
| `could not reach <base_url>` | Wrong URL, DNS, TLS, or a firewall |
| `provider returned HTTP 401` | Bad key |
| `provider returned HTTP 429` | Rate limited — lower the batch size |
| `AI_JUDGE_MODEL is not set` | See §4 |

---

## 7. Cost

The pipeline oversamples by **2×** and stops as soon as it has kept what you asked for,
so a request for 5 questions costs roughly 5–10 generations plus 5–10 judge calls. The
judge is called once per *surviving* candidate, not per generation.

Two cheap levers:

- Use a cheap model for generation and reserve the expensive one for the judge — the
  judge is the call whose mistakes are expensive.
- Tighten `AI_DEDUPE_THRESHOLD` if you are getting too many duplicate rejections, which
  wastes generation calls.

There is no cache and no batching. For a school generating a few dozen questions a week,
this is not worth optimising.

---

## 8. Not wired yet

| Item | Note |
|---|---|
| **A second key for a cross-vendor judge** | Needs a second `api_key_env` in the registry. See §4. |
| **Anthropic's native API** | Reachable today through an OpenAI-compatible gateway, or add a provider class. |
| **Urdu generation (D-10)** | Deferred. Generation is English-only until a model that writes reliable exam Urdu is chosen and evaluated — that is procurement before it is code. |
| **Streaming / progress** | The pipeline is synchronous. Fine at this batch size. |
