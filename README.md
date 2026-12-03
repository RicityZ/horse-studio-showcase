# 🐴 Horse Studio

[![Demo tests](https://github.com/RicityZ/horse-studio-showcase/actions/workflows/tests.yml/badge.svg)](https://github.com/RicityZ/horse-studio-showcase/actions/workflows/tests.yml) [![Pages](https://github.com/RicityZ/horse-studio-showcase/actions/workflows/pages.yml/badge.svg)](https://ricityz.github.io/horse-studio-showcase/) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

**An autonomous, multi-language studio that turns real video dialogue into short phrase-teaching
clips and publishes them, three a day, one Facebook page per language, with no manual steps.**

> 🇹🇭 ภาษาไทย: [README.th.md](README.th.md) · 🖥️ **[Open the demo dashboard](https://ricityz.github.io/horse-studio-showcase/)** (static snapshot) · or run it live: `python -m horse_demo serve --live`

![architecture](docs/assets/architecture.svg)

---

## Contents

- [The problem](#the-problem)
- [The production UI](#the-production-ui)
- [What it does, end to end](#what-it-does-end-to-end)
- [Architecture in one minute](#architecture-in-one-minute)
- [Engineering highlights](#engineering-highlights)
- [Results](#results)
- [Design documents](#design-documents)
- [Run the demo](#run-the-demo)
- [How it was built (and my role)](#how-it-was-built-and-my-role)
- [What I would do next](#what-i-would-do-next)

---

## The problem

Thai learners love short clips that show **one phrase said by many people in real scenes**. Hearing
*"give me a break"* five times, in five different voices and situations, teaches the meaning faster
than a definition. Making one such clip by hand is slow, careful work: you find scenes that really contain
the phrase, cut them precisely, check the audio, write a correct Thai explanation, lay out the text,
render the video and post it. Doing that **three times a day, for every language, forever** is not
something a person keeps up.

The goal was a system that runs a whole "studio" by itself, can be trusted not to post anything
wrong, and makes adding a new language a configuration job rather than a rewrite.

## The production UI

Screenshots of the **real web UI** (React + TypeScript, served by `core`). They were taken in its built-in demo mode
(`core.run web --demo`): an in-memory database filled with synthetic history, no AI calls, no network, and posting disabled.
So the phrases, view counts and channels below are **sample data**, not the live pages' numbers.

**The office.** Each department is a horse at its own desk. When work moves from one department to the next, the horse
walks a scroll (phrase), a film (scene) or a can (clip) to the next desk, driven by the `events` stream. The chalkboard
shows the next post slot and each department's schedule. The bell is the express lane.

![production UI: pixel-art office, animated](docs/assets/office.gif)

<sub>Recorded from the real UI in demo mode (17 s loop): horses carry work between desks as events arrive.</sub>

**Stats.** The production chart and the top 5 reasons for failing; the pass rate of every gate (B5–C6); tokens
per day split into routine and express, and per agent; the library and stock; Facebook results by slot; and
system health: failed jobs (e.g. a YouTube 429 handled by stopping the round), removed clips, blacklisted videos, and
proposals written by the agents.

![production UI: stats](docs/assets/real-stats.png)

**Dashboard.** Every Facebook and TikTok post with plays, reach, engagement and status. It has filters by period,
type and slot, and a CSV export.

![production UI: dashboard](docs/assets/real-dashboard.png)

## What it does, end to end

![dashboard](docs/assets/dashboard.png)
<sub>The dashboard of the standard-library demo in this repo: six departments per language, phrase pipeline, gate pass rates, token budget, clips and the live event feed.</sub>

| Step | Department | What happens |
|---|---|---|
| **A · Library** | 📚 library | lists videos from seed channels and search queries, filters them by length, downloads subtitles in batches, and stores **every word with a timestamp**. When there are no subtitles, it runs Whisper on the GPU instead. |
| **B · Phrases** | ✍️ creative → 🧐 editor | mines phrases that are spoken in many different videos, and AI adds idioms. A phrase is kept only if the library has enough real scenes of it. The creative agent writes the meaning, reading, explanation and examples. Gate **B5** (code) checks length and the real rendered text width; gate **B6** (AI editor) checks correctness. Work that fails goes back to creative, at most 3 rounds. |
| **C · Produce** | 🎬 editing + 🔍 inspector | takes 8 candidate scenes and checks each one: **C2** file (black frames, loudness), **C3** Whisper must *hear* the phrase (then the scene is recut to the real words), **C4** AI looks at the frames. **C5** assembles 4–6 scenes into a 10–15 s, 1080×1920 clip with ASS text rows, encoded with NVENC. **C6** checks the final file. A failing scene is swapped; a failing clip goes back for rework. |
| **D · Publish** | 📮 courier | at 06:00, 12:00 and 18:00 a **page guard** first checks that the token belongs to the expected page, then the freshest passed clip is posted to Facebook (and TikTok). |
| **E · Insights** | 📮 courier | collects stats. When a clip is removed, blocked or muted, its source videos are blacklisted; 2 such clips in 7 days → posting turns off by itself. |
| **Express** | all | the owner types *"something about being late, easy"* in the UI or on Discord, and one clip is made and posted, jumping the queue. |

## Architecture in one minute

- **1 language = 1 system = 1 folder = 1 git repo = 1 page.** Each product folder holds `product.toml`, `lang.py`, `layout.toml`, 11 prompt files, its own `.env` and its own `data/`. A product is identified by its absolute path.
- **One shared engine, `core/`** (~10 k lines of Python). It knows a language *only* through a versioned **product contract** (v1.1).
- **A thin hub** (`:8765`) shows every language in one UI and proxies `/api/p/<id>/v1/*` to each product's own web process (`:8771`, `:8772`, …).
- **A scheduler** asks each product every minute what is due and spawns short-lived job processes: `python -m core.run --product <folder> <job>`.
- **Shared resources are coordinated across processes**: `gpu.lock`, `youtube.lock`, a token ledger and an account-wide quota stop.

```mermaid
flowchart LR
    subgraph hub["hub repo"]
        H[hub :8765] --- S[scheduler] --- B[Discord bot]
        C[[core engine]]
        SH[(shared/ locks · ledger)]
    end
    EN["horse-en :8771<br/>own repo · own page"]
    ZH["horse-zh :8772<br/>own repo · own page"]
    H -- proxy --> EN & ZH
    S -- "what is due?" --> EN & ZH
    EN & ZH -. use .-> C --- SH
```

The full set of diagrams (context, containers, package map, contract class diagram, sequence of one
clip, ERDs, state machines, locks, git flow) is in [`docs/`](#design-documents).

## Engineering highlights

**Languages are plugins, verified byte for byte.**
`lang.py` defines tokenisation (`norm`), joining, word segmentation, phrase size, what is worth
teaching, extra content fields and limits. English splits on words; Chinese uses one token per character, with jieba for
mining. Adding Chinese changed **none** of the English behaviour: golden tests check that the English
layout tuples and the `.ass` subtitle file are byte-identical before and after the migration. One contract test suite runs against any product folder.
→ [Core design](docs/02-core-design.md) · [ADR-002](docs/07-decisions.md#adr-002--languages-plug-in-through-a-versioned-contract)

**Quality gates instead of trust.**
There are seven named gates. Code checks run first, because they cost nothing. Whisper proves the phrase is actually
heard, and the scene is recut to the real words instead of trusting subtitle timestamps. AI is used only where
judgement is needed. Every gate result and every rework is stored, so the pass rate of each gate can be measured
and the thresholds were tuned from data (e.g. only ~18 % of the scenes for hard phrases pass, so hard phrases now need ≥ 10 scenes).
→ [Pipeline](docs/03-pipeline.md)

**Shared hardware without fights.**
One RTX 4060 and one home IP are shared by every language. Cross-process locks *queue, never fail*. They detect stale
holders by PID and age. The network lock is held per request batch, with a heartbeat and priorities, so a
clip that must make the next post slot goes ahead of a long library crawl. This was built after two languages
downloading at once got HTTP 429 on cutover night.
→ [Concurrency & safety](docs/05-concurrency-and-safety.md)

**AI as a budgeted team.**
There are six department agents. The creative department uses a big model and the others use small ones. Every call is logged per product and in
a hub-wide ledger. Each product has a daily and weekly budget (the express lane is billed apart), and an account-wide quota
stop applies to every product. When the budget runs out, half-done work (`proposed` / `draft`) is resumed the next
run instead of being lost. Agents may *propose* changes (new search queries, settings); they never apply them themselves.

**Safety you can explain.**
- 4-layer wrong-page protection: token/page check before every post, the page name and colour on the enable button, the hub refuses duplicate page ids, and setup tools must be given `--product`.
- Only clips with status `stock` can ever be posted.
- A department stops itself after 3 consecutive failures.
- Cancel kills only the cancelled job's own child processes and never cuts an upload in the middle.
- Secrets are never logged or returned by any API.

**Observable by design.**
Every state change becomes an `events` row. That one log feeds the SSE stream, a pixel-art office in
React where six horses carry scrolls, film and cans between desks, the Discord bot, and a daily markdown report built
with SQL (no AI).

## Results

| | |
|---|---|
| Languages live | **2** (English → Thai, Chinese → Thai), each with its own page, repo and schedule |
| Output | **3 clips a day per page**, Facebook + TikTok, no manual steps |
| Codebase | ~10 k lines of `core`, plus hub and React frontend; **359 Python tests + 38 frontend tests**, plus contract tests that run against any product |
| Migration | from a single-language app to the multi-language platform, cut over **live, overnight**, while English kept posting. The first post of the new system went out at 06:00:18 (Facebook) and 06:00:40 (TikTok) |
| Releases | v1.1.0 (cutover) → v1.1.4 within about 6 hours. Each one was tested on its branch (424 → 460 tests passing), reviewed independently, merged by the owner and restarted with jobs drained |

The real incidents of that night, with root causes and fixes, are in
[docs/09-incidents-and-lessons.md](docs/09-incidents-and-lessons.md).

## Design documents

| # | Document | Diagrams |
|---|---|---|
| 1 | [Architecture](docs/01-architecture.md): context, containers, processes and ports, why this shape, deployment | context · container · deployment flow |
| 2 | [Core design](docs/02-core-design.md): package map, product contract, settings precedence, source adapters, trade-offs | package map · **class diagram** · sequence |
| 3 | [Pipeline](docs/03-pipeline.md): jobs A–E, departments, 7 gates, one clip step by step, express lane, tuning numbers, schedule | flowchart · **sequence** · gantt |
| 4 | [Data model](docs/04-data-model.md): tables, relations, life cycles | **2 ERDs** · **3 state machines** |
| 5 | [Concurrency & safety](docs/05-concurrency-and-safety.md): locks, cancel, token budget, wrong-page guard, failure modes | lock map · sequence · decision flows |
| 6 | [Operations](docs/06-operations.md): multi-session AI development process, git flow, testing strategy, observability | team chart · timeline · **git graph** |
| 7 | [Decision records](docs/07-decisions.md): 10 ADRs, each with context, decision, alternatives and consequences | — |
| 8 | [API reference](docs/08-api.md): product API, hub API, demo API | — |
| 9 | [Incidents & lessons](docs/09-incidents-and-lessons.md): cutover night, root causes, fixes | timeline |

All diagrams are Mermaid, so GitHub renders them directly.

## Run the demo

The demo in [`demo/`](demo) is a ~1 100-line re-implementation of the core design using **only the
Python standard library**. It uses the same contract files, table names, status words, gate names and
locks as production. The AI, video sources, rendering and publishing are mocked, so it runs anywhere in seconds.

Requirements: **Python 3.11+**. There is nothing to install.

```bash
git clone https://github.com/RicityZ/horse-studio-showcase.git
cd horse-studio-showcase/demo

python -m horse_demo cycle            # run jobs A→E once for both demo languages
python -m horse_demo serve --live     # http://127.0.0.1:8780 — watch the six departments work
python -m unittest discover -s tests  # 14 tests: contract, tokenizer, pipeline, page guard, budget, locks
```

| Command | |
|---|---|
| `cycle` | run every job once for every product, in parallel threads (shows the shared locks at work) |
| `run demo-en produce` | one job for one product, the same as `core.run --product … produce` |
| `serve [--live] [--port N]` | dashboard + JSON API; `--live` keeps the pipeline running slowly |
| `snapshot` | writes `site/` (static dashboard + `data.json`) for GitHub Pages |
| `reset` | delete the demo data |

**What is real and what is mocked**

| Demo | Production |
|---|---|
| `product.toml` / `lang.py` / `layout.toml` contract, validated on load, with `core_version` checked | same, plus 11 prompt files and contract tests |
| `FakeAdapter` builds a library from `sources/corpus.txt` (dialogue written for the demo) | YouTube / Bilibili adapters through yt-dlp |
| deterministic `MockAI`; the token accounting, daily budget, shared ledger and quota stop are real | Claude CLI with per-department prompts and models |
| SVG clip card laid out from `layout.toml`; B5 uses the same width check | ffmpeg + ASS + NVENC, 1080×1920 MP4 |
| gates C2–C4 pass or fail at random | ffprobe, blackdetect, volume, Whisper on CUDA, AI frame inspection |
| mock page; the page guard compares ids | Facebook Graph API + TikTok |
| hub and products in one process | hub :8765 proxying product processes :8771 / :8772 |

```
demo/
├─ horse_demo/
│  ├─ product.py     contract loader + settings precedence
│  ├─ db.py          schema, events, department status, gates, reworks, failure counter
│  ├─ pipeline.py    jobs A–E, scene search on the words table, rework loops, job runner
│  ├─ ai.py          budgeted AI gateway (mock answers, real bookkeeping)
│  ├─ sources.py     adapter interface (VideoInfo, Seg, SourceBlocked) + FakeAdapter
│  ├─ locks.py       FileLock + machine-wide shared locks (thread queue → file lock)
│  ├─ render.py      layout rows, width check, SVG card
│  ├─ web.py         JSON API + dashboard server
│  └─ static/index.html
├─ products/demo-en/ English contract (word tokens)
├─ products/demo-zh/ Chinese contract (character tokens, greedy word segmentation)
└─ tests/
```

To add a language to the demo, copy `products/demo-en`, change `id`, `port` and `color`, write `lang.py` and
`sources/corpus.txt`, and run `cycle`. core does not change.

## How it was built (and my role)

I designed the system and directed its implementation. Most of the code was written by **AI coding
agents (Claude Code)** organised like a small engineering team:

- a **coordinator** session that owned the architecture document, task briefs and status board, and wrote no code;
- **T1** on core and hub, **T2** on the English product, **T3** on the Chinese product. Each one owned its files, kept a progress file and reported "what was not verified";
- rules any team would recognise: never edit the live folder; one branch per change; tests on test ports against fixture products; independent review before merge; contract changes only with owner approval.

My part:
- the product, the architecture and the contract;
- every decision that needed a person: thresholds, language choices, what may run against real data;
- every merge into `master` and every live restart;
- running the overnight cutover.

The process is described in [docs/06-operations.md](docs/06-operations.md).

## What I would do next

- **Job priority & pause** across products. This was designed after cutover: a fresh clip for the next slot outranks express, and a "hold" that does not stop publishing.
- **Run without the laptop**: move the scheduler and posting to a small always-on box, and keep GPU work on the PC.
- **More languages** (Korean, Japanese). Under the contract, each one should be a folder, a `lang.py` and a corpus of seed channels.
- **Learning from results**: feed the weekly top and bottom phrases back into phrase selection with weights, not just as a list.

## Tech

Python 3 · FastAPI · SQLite (WAL) · ffmpeg / NVENC · faster-whisper (CUDA) · yt-dlp · jieba · Claude ·
React + TypeScript + Vite + Vitest · Discord bot · Windows process management

## Responsible use

The demo contains no third-party media or transcripts: all dialogue in `demo/products/*/sources/` was
written for this demo. The production system posts short excerpts with educational commentary, stops
itself when a platform removes or blocks a clip, and blacklists that source. The production code,
prompts and page credentials are not part of this repository.

## License

[MIT](LICENSE), for the demo code and documents in this repository.

---

<sub>Designed and directed by Kittipit Wongwan · implementation by AI coding agents under that direction</sub>
