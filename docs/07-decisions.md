# 7 · Architecture decision records

Each record: the context at the time, the decision, what we gave up, and how it turned out.

---

## ADR-001 · One language = one folder = one git repo = one page

**Context.** The first version was a single English app. A Chinese page was planned, and more
languages were likely. The English page had to keep posting during the migration.

**Decision.** Each language is a *product*: a folder with its own `product.toml`, `lang.py`,
`layout.toml`, prompts, `.env` (page secrets) and `data/` (database, clips, logs). It also has its own git
repository. A product is identified by its **absolute path**, not by its name.

**Alternatives considered.**
- *One app, a `lang` column everywhere.* Every table and query gains a filter. A bug in one language can corrupt another, and you can't roll back one language alone.
- *One process with plugins loaded at runtime.* Simple to start, but one crash or memory leak takes down every page.

**Consequences.**
- ✅ Start, stop, roll back and back up each language on its own. The Chinese repo could move fast while English stayed frozen.
- ✅ A rehearsal copy of a product is just another folder; tests run against fixture folders.
- ❌ Shared resources (GPU, IP, AI quota) need explicit cross-process coordination → ADR-005.
- ❌ More processes to supervise → one launcher (ADR-007).

---

## ADR-002 · Languages plug in through a versioned contract

**Context.** English logic was spread through the code: `.split()` for words, `" ".join`, word counts
for phrase length, English regexes for "not a scene". Chinese has no spaces, counts length in
characters, and needs a word segmenter (jieba).

**Decision.** core talks to a language only through `lang.py` (`norm`, `join`, `segment`,
`phrase_size`, `PHRASE_SIZE`, `worth_showing`, `EXAMPLE_FIELD`, `EXTRA_FIELDS`, `LIMITS`, `PROMPT_TEXT`,
…), `layout.toml` (text rows, fonts, fit mode) and 11 prompt files whose `{variables}` are fixed by
`tests/contract/prompt_vars.json`. Contract version `X.Y` ↔ `core.__version__`. New optional keys bump
Y; when a key is absent, the old behaviour applies.

**Consequences.**
- ✅ Adding Chinese changed none of the English behaviour. Golden tests check that the English `layout()` tuples and `.ass` subtitle file are **byte-identical** before and after the migration.
- ✅ One contract test suite runs against any product: `pytest tests/contract --product <path>`.
- ❌ Every language-specific need must go through a contract change → coordinator + owner approval. That is slower, but it is the point.

---

## ADR-003 · SQLite per product, and an `events` table as the activity log

**Context.** A single machine with a few writers (jobs) and many readers (web UI, bot, SSE). No ops staff.

**Decision.** One SQLite file per product in WAL mode. Each thread has its own connection with
`busy_timeout=30000`, and connections run in autocommit with explicit `BEGIN IMMEDIATE` transactions. Every state change a person might
care about also writes an `events` row (`status`, `handoff`, `rework`, `fail`).

**Consequences.**
- ✅ Backup = the SQLite online backup API, daily, 7 kept. Tools read live data only through such a copy.
- ✅ One log feeds everything: SSE stream, the pixel-office animation (horses carry a scroll/film/can on `handoff`), Discord summaries, daily markdown report.
- ❌ No cross-product SQL → hub-wide numbers come from each product's `/summary` or from `shared/token_ledger.db`.
- Schema changes: `PRAGMA user_version` + idempotent migrations, plus additive `ALTER TABLE` for new columns.

---

## ADR-004 · Jobs are short-lived processes; the scheduler asks products what is due

**Context.** Video work uses ffmpeg, yt-dlp, Whisper and the Claude CLI. These are long subprocess
chains that can hang or leak.

**Decision.** `python -m core.run --product <folder> <job>` is the only entry point. The hub scheduler
does not know any product's timetable: every minute it calls `GET /api/v1/schedule/due` on each product
and spawns what it returns, with that product's interpreter. A file lock (with the PID inside) prevents two runs of the same job.

**Consequences.**
- ✅ A crash dies with its job; the web UI and the other language keep running.
- ✅ Post slots the owner edits in the UI apply on the next minute, per language.
- ✅ 3 consecutive failures stop a department until the owner resumes it, instead of retrying in a loop.
- ❌ Express requests from the UI run *inside* the web process (they must start instantly), so they coordinate with job C through a production lock.

---

## ADR-005 · Machine-wide locks that queue instead of failing

**Context.** One RTX 4060 (8 GB), shared by Whisper and NVENC. One home IP that YouTube rate-limits.
On cutover night, two library jobs hit YouTube at once and got HTTP 429.

**Decision.** `shared/gpu.lock` and `shared/youtube.lock`. A job waits in line and shows
`waiting` in the UI; it does not fail. A lock is stale when its holder's PID is dead or it is older than 30 min.
The network lock is held per *batch* of requests and has a heartbeat. Work that must make a post
slot is *high* priority: lower-priority waiters step aside, including other threads of the process that already holds the lock.
Every change to the lock file happens under an OS mutex (`msvcrt.locking`), and each acquisition
carries a token, so a process never deletes someone else's lock.

**Consequences.**
- ✅ No more 429s from the system fighting itself; a long library run no longer delays the other language's 12:00 clip.
- ❌ Windows file semantics (a file can't be deleted while another process reads it) need special handling: write `released`, and delete the file later in a background thread.

---

## ADR-006 · Code gates first, AI gates second, and send failures back

**Context.** AI calls cost tokens and are non-deterministic. Many failures are mechanical: text too
wide, black frames, a phrase that isn't actually audible.

**Decision.** Seven named gates. Code gates come first:
- B5: length, token match, real rendered width
- C2: ffprobe / blackdetect / volume
- C5: enough scenes and seconds
- C6: final file checks

Whisper (C3) proves the phrase is heard. AI is used only where judgement is needed: B6 editor review, C4 frame inspection, and screening scene context.
A failure is **sent back** to the department that owns the work, with the reason (`reworks` table):
up to 3 content rounds, and up to 8 single-scene swaps before a full rework round is spent.
Only `status='stock'` can ever be posted.

**Consequences.**
- ✅ Every pass rate is measurable per gate (`gate_results`), and tuning is data-driven (e.g. hard phrases: only ~18 % of their scenes pass → require ≥10 distinct scenes up front).
- ❌ More moving parts than "let the AI do it all", but each part is testable on its own.

---

## ADR-007 · The hub is a thin reverse proxy

**Decision.** `hub/server.py` proxies `/api/p/<id>/v1/...` to the product's port. It forwards
`X-Horse`, streams SSE unbuffered, passes through `Range` for media, and rewrites every `/api/v1/` inside JSON
and SSE to `/api/p/<id>/v1/`. It adds only the cross-product views: product list, health, and a
duplicate page-id banner.

**Consequences.**
- ✅ A product runs and is tested on its own port; the frontend works through the hub and directly.
- ✅ Duplicate page id across products → red banner, and no publish job for either.
- ❌ URL rewriting in bodies must be exact; covered by API contract tests.

---

## ADR-008 · Claude via CLI, with budgets per product and a shared quota stop

**Decision.** Six department agents, each with a prompt file and a model size (big for creative, small elsewhere).
Every call is logged in the product's `ai_calls` and in the hub-wide `token_ledger.db`.
Each product has a daily and weekly budget, and lane `express` is billed apart. When the account
quota is hit anywhere, `shared/quota.json` stops AI calls in every product until the reset time.

**Consequences.**
- ✅ A slow day for the budget does not lose work: phrases wait in `proposed` / `draft` and the next run continues them. This was measured: B4 costs ≈ 7 000 tokens per 12 phrases.
- ✅ Agents can *propose* changes (new search queries, setting changes) into a `proposals` table. They never apply them themselves.

---

## ADR-009 · The live system is never edited in place

**Context.** After cutover the master working tree **is** the live system, and the scheduler can spawn
a job from it at any second.

**Decision.** All changes go through the same path: a branch in its own worktree or clone → tests on test ports against fixture
products → independent review → integration branch → the owner merges into `master` and tags →
the owner restarts. Each language repo merges with `--no-ff` so features stay visible. Hotfixes follow the same path, only faster.

**Consequences.**
- ✅ Four releases (v1.1.1 – v1.1.4) shipped the night after cutover. Each one was reviewed and tested on its branch (424 → 460 tests passing), merged and restarted with jobs drained.
- ❌ Even a one-line fix takes several steps. That was accepted, because a broken live job can post to a real page.

---

## ADR-010 · Trust the audio, not the subtitle timestamps

**Context.** Auto-captions are often off by a second, overlap each other, or include words nobody says.

**Decision.** Subtitles are used only to *find* candidate moments. C3 runs Whisper on each downloaded
scene: the phrase must be heard. The scene is then recut to the actual words (first − 0.25 s, last + 0.35 s)
and stretched to about 2.7 s without crossing a shot change or cutting a word. C6 runs Whisper again on the final clip.

**Consequences.**
- ✅ Clips teach what is really said.
- ❌ GPU time per scene, which is why the GPU lock and prefetching exist (Chinese: one download running in parallel with one Whisper).
- Data point: short scenes (~1.2 s) failed C3 almost half the time, so the express lane requires at least 5 library scenes before it commits to a phrase.
