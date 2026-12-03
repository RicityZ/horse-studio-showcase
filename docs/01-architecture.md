# 1 · System architecture

> **One language = one system = one folder = one git repo = one Facebook page.**
> Shared code lives once (the `core` engine + the `hub`), every language plugs into it through a
> small, versioned *product contract*.

## 1.1 Context

```mermaid
flowchart LR
    owner(["👤 Owner<br/>(phone / browser)"])
    subgraph machine["Windows PC · RTX 4060 8 GB · 127.0.0.1 only"]
        hs["🐴 Horse Studio"]
    end
    yt[("YouTube / Bilibili<br/>video + subtitles")]
    claude[["Claude<br/>(CLI, one account)"]]
    fb[("Facebook Page<br/>one per language")]
    tt[("TikTok<br/>optional")]
    discord[["Discord bot"]]

    owner -- "web UI :8765" --> hs
    owner -- "/commands" --> discord --> hs
    hs -- "yt-dlp (one IP, rate-limited)" --> yt
    hs -- "6 department agents<br/>token budget per language" --> claude
    hs -- "Graph API · page guard" --> fb
    hs -.-> tt
```

The system turns real dialogue from videos into short (10–15 s) vertical clips that teach one
phrase — the same phrase spoken in 3–6 different scenes, with a Thai explanation card — and posts
three of them a day, per language page, without anyone touching it.

## 1.2 Containers & processes

```mermaid
flowchart TB
    subgraph hubrepo["hub repo (shared code)"]
        direction TB
        launcher["hub/launcher.py<br/>one-click start / graceful stop"]
        hub["hub/server.py :8765<br/>combined UI + reverse proxy"]
        sched["hub/scheduler.py<br/>asks each product what is due"]
        bot["hub/bot<br/>Discord"]
        core[["core/ (Python package)<br/>pipeline · ai · media · sources · publish · data · ops · web"]]
        fe["frontend/ (React + TS)<br/>pixel-art office of 6 horses"]
        shared[("shared/<br/>gpu.lock · youtube.lock<br/>token_ledger.db · quota.json")]
    end
    subgraph en["horse-en/ (own git repo)"]
        enweb["web :8771<br/>core.run web"]
        endata[("data/studio.db<br/>stock/ posted/ logs/")]
        encfg["product.toml · lang.py<br/>layout.toml · prompts/ · .env"]
    end
    subgraph zh["horse-zh/ (own git repo)"]
        zhweb["web :8772"]
        zhdata[("data/studio.db …")]
        zhcfg["product.toml · lang.py …"]
    end

    launcher --> hub & sched & bot & enweb & zhweb
    hub -- "/api/p/en/v1/* → :8771/api/v1/*" --> enweb
    hub -- "/api/p/zh/v1/* → :8772/api/v1/*" --> zhweb
    sched -- "GET /api/v1/schedule/due" --> enweb & zhweb
    sched -- "spawn: python -m core.run --product horse-en produce" --> core
    enweb & zhweb -. import .-> core
    core --- shared
    enweb --- endata
    zhweb --- zhdata
    hub --> fe
```

| Process | Port | Role |
|---|---|---|
| hub | 8765 | one UI for every language, proxies product APIs, rewrites `/api/v1/` → `/api/p/<id>/v1/`, streams SSE unbuffered |
| product web | 8771, 8772, … | product API + *express lane* worker (one owner request = one clip, jumps the queue) |
| scheduler | — | every minute asks every `enabled + scheduled` product which jobs are due, spawns them with that product's own interpreter (`<product>/.venv` if present) |
| job | — | `python -m core.run --product <folder> <library\|phrases\|produce\|publish\|insights>` — short-lived, one at a time per job name (file lock) |
| Discord bot | — | owner commands, daily summary image, "ask a phrase"; billed to the selected product |

Everything listens on `127.0.0.1`. Write requests need an `X-Horse` header (blocks drive-by browser requests).

## 1.3 Why this shape

| Decision | Reason |
|---|---|
| Product = folder, identified by its **absolute path** | start/stop, roll back, back up and give each language its own git history independently; two copies of the same product never clash |
| Languages are **plugins**, not `if lang == …` | adding Chinese touched zero lines of English behaviour; a contract test suite runs against every product |
| Jobs are **separate short processes** | a crash, a leak or a hung ffmpeg dies with its job; the web UI keeps running; the scheduler can't double-start (PID file lock) |
| **SQLite (WAL)** per product | zero-ops, one file to back up with the SQLite backup API, concurrent readers + one writer is enough |
| **Shared locks** for GPU and network | one GPU and one home IP are shared by all languages — queue, never fail |
| Hub is a **thin proxy** | products stay runnable alone (and testable on their own port); the hub only adds the combined view |

## 1.4 Deployment (single machine)

```mermaid
flowchart LR
    icon["Desktop icon<br/>pythonw hub/launcher.py"] --> L{{launcher}}
    L -->|already running?| skip[do nothing]
    L --> H[hub :8765] & S[scheduler] & B[bot]
    L -->|"for each enabled product"| W["product web<br/>(--no-publish if not scheduled)"]
    L --> browser[open browser]
    stop["launcher --stop --wait-min N"] --> S1[stop scheduler first] --> S2[wait for running jobs] --> S3[stop webs, bot, hub]
```

- Live system and development never share a folder: features are built on branches in separate
  worktrees/clones, tested on test ports (18765, 28771, 38772) against fixture products, reviewed,
  then merged by the owner (see [06-operations](06-operations.md)).
- Daily backup of every product via the SQLite backup API, 7 days kept, skipped with a warning when disk is low.
