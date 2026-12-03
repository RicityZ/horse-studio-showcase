# 6 · Operations, development process & testing

## 6.1 How the system was built: a coordinated team of AI coding sessions

The migration from one English-only app to a multi-language platform was run as a small
project with parallel workstreams, each an AI coding session with a written brief, owned files,
and a progress file. The owner (me) set the architecture, approved every contract change and merge,
and did the cutover.

```mermaid
flowchart TB
    owner(["Owner<br/>architecture · approvals · merges · restarts"])
    coord["Coordinator<br/>ARCHITECTURE.md · briefs · STATUS<br/>writes no code"]
    t1["T1 core + hub<br/>branch platform"]
    t2["T2 English product<br/>horse-en repo"]
    t3["T3 Chinese product<br/>horse-zh repo"]
    owner <--> coord
    coord -- brief + routing --> t1 & t2 & t3
    t1 & t2 & t3 -- progress reports · contract proposals --> coord
```

```mermaid
timeline
    title From git history
    28 Nov 2026 : first commit of the single-language app (library, render, checks, Whisper, produce job)
    2 Dec 2026  : T1 M0–M7 core package, contract, data migrations, hub, locks, rehearsal on a copy of live data
                : T2 E1–E4 English product folder with parity tests
                : T3 Z0–Z2 Chinese product (decisions, skeleton, lang.py with jieba)
    3 Dec 2026  : T1 M8 cutover — live system now runs on the platform
                : contract v1.1 · YouTube lock · Chinese supervised runs (Z5)
```

Rules that made parallel work safe:

- **Never edit the live folder.** The live system runs from the repo; every change is a branch in its own worktree, tested on test ports against fixture products, reviewed independently, merged by the owner, restarted by the owner.
- **One owner per file area**; a change outside your area goes into your report and the coordinator routes it.
- **Contract first.** Language behaviour changes only through a versioned contract bump, approved by the owner.
- **Parity, byte for byte.** English output after the migration had to be identical: the same `layout()` tuples and the same `.ass` subtitle file, checked by golden-file tests.

## 6.2 Git flow (simplified illustration)

```mermaid
gitGraph
    commit id: "live app"
    branch platform
    checkout platform
    commit id: "T1-M1 core pkg"
    commit id: "T1-M3 data+migrations"
    commit id: "T1-M5 hub"
    branch feat/net-lock
    checkout feat/net-lock
    commit id: "youtube.lock"
    checkout platform
    merge feat/net-lock
    commit id: "T1-M7 rehearsal"
    checkout main
    merge platform tag: "M8 cutover"
    branch hotfix/page-guard
    checkout hotfix/page-guard
    commit id: "fix"
    checkout main
    merge hotfix/page-guard tag: "v1.1.1"
```

## 6.3 Testing

| Layer | What | Example |
|---|---|---|
| unit | pure functions | `lang.norm`, mining buckets, layout widths, schedule `due_jobs(t)` |
| contract | runs against **any** product folder: `pytest tests/contract --product <path>` | every prompt's `{variables}` match `prompt_vars.json`, `lang.py` exposes the full API, `layout.toml` renders the sample content |
| golden | byte-identical output | English `layout()` tuples + `.ass` file identical before/after migration |
| locks | multi-process | stale PID takeover, priority waiters, re-entrancy |
| API | hub proxy | URL rewriting, SSE streaming, `X-Horse` required on writes |
| frontend | Vitest | office sprite engine, stats sorting, CSV export |
| rehearsal | full system on a copy of real data, `--no-tiktok`, posting off | timed migration of the English data before cutover |

The demo in this repo has its own tests: `python -m unittest discover demo/tests`.

## 6.4 Observability

- `events` → live SSE stream → pixel-art "office" where six horses walk work between desks.
- Daily markdown summary (`logs/summary-YYYY-MM-DD.md`) built from SQL, no AI.
- Discord: daily summary image, failures, proposals from departments (never auto-applied).
- Hub overview: per-product health, posts today, tokens today, stopped departments, duplicate page id banner.
