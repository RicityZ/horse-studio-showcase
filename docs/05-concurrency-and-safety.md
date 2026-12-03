# 5 · Concurrency, shared resources & safety

Two languages, one machine: one GPU (8 GB), one home IP (YouTube rate-limits per IP), one Claude
account, and pages that must **never** receive the wrong clip.

## 5.1 Locks

```mermaid
flowchart TB
    subgraph perproduct["per product · data/work/locks/"]
        FL["FileLock(job)<br/>PID inside · dead PID = stale<br/>→ never two 'produce' at once"]
        PL["production.lock<br/>express lane vs routine job C"]
    end
    subgraph machine["machine-wide · shared/"]
        GL["gpu.lock<br/>Whisper load+transcribe, NVENC<br/>re-entrant per thread · stale 30 min"]
        NL["youtube.lock<br/>held per request batch, then released<br/>heartbeat · priority 'high' for fresh/express<br/>OS mutex around every lock-file change"]
        Q["quota.json<br/>account quota hit → every product stops AI until 'until'"]
        TL[("token_ledger.db")]
    end
    J1["horse-en job"] --> FL & GL & NL
    J2["horse-zh job"] --> GL & NL
    J1 & J2 --> Q & TL
```

Principles:

- **Queue, never fail.** A job waiting for the GPU says so (`dept_status.state = waiting`) and continues later; it does not error.
- **Hold short.** The network lock is held around one *batch* of requests (one channel listing, one subtitle pass, one download), not the whole job — so a 1-hour library job never blocks the other language's clip that must make the 12:00 slot.
- **Priorities.** A job that must make a post slot (`produce --fresh`, express) registers as *high*; lower-priority waiters — even threads in the process that currently holds the lock — step aside.
- **Windows reality.** A lock file can't be deleted while another process reads it, so release writes `released` and a background thread deletes it later; ownership is a random token, so a process never deletes someone else's lock. (The demo hit exactly this race on its first run — see `demo/horse_demo/locks.py`.)

## 5.2 Cancel without corrupting anything

```mermaid
sequenceDiagram
    participant UI as Owner (UI)
    participant API as product API
    participant DB as control table
    participant W as watcher thread (1 s)
    participant J as job thread
    UI->>API: cancel produce
    API->>DB: cancel_produce = now
    W->>DB: poll
    W->>J: kill child processes of THIS job (claude, yt-dlp, ffmpeg)
    J->>J: next checkpoint (db.say) raises Cancelled(BaseException)
    Note over J: BaseException so `except Exception` inside jobs can't swallow it
    J->>J: shield() around posting: never cancelled mid-upload
```

## 5.3 Token budget

```mermaid
flowchart LR
    call[agent call] --> qb{quota.json<br/>blocked?}
    qb -- yes --> stop[skip AI · dept waiting]
    qb -- no --> lane{lane}
    lane -- regular --> bud{used today + estimate<br/>≤ product daily budget?}
    bud -- no --> keep[keep half-done work<br/>phrases stay 'proposed'/'draft'<br/>continue tomorrow]
    bud -- yes --> run
    lane -- express --> run[Claude CLI]
    run --> log1[(ai_calls)] & log2[(shared ledger)]
    run -- "quota error" --> setq[write quota.json → all products stop]
```

Measured, not guessed: B4 costs ≈ 7 000 tokens per batch of 12, so B1 + B4 + B6 can't all fit into a
9 000-token day — the pipeline stores intermediate states and resumes the next run instead of failing.

## 5.4 Wrong-page protection (four layers)

```mermaid
flowchart TB
    P[publish job] --> G1{"GET /me with token<br/>id == FB_PAGE_ID?<br/>(+ name if FB_PAGE_NAME_EXPECTED set)"}
    G1 -- no / unreachable --> OFF[no post · posting_enabled = 0 · error event]
    G1 -- yes (cached ≤ 1 h) --> G2{posting_enabled and not paused?}
    G2 -- yes --> POST[post]
    HUB[hub] --> G3{two products share a page id?}
    G3 -- yes --> BAN[red banner + no publish job for either]
    UI[web UI] --> G4[enable-posting button shows page name + product colour]
    SETUP[setup tools] --> G5[require --product, write only that product's .env]
```

Other hard rules in code:

- Only `clips.status = 'stock'` can be posted — nothing that skipped a gate.
- Error 190/200 (expired token / missing permission) → posting switched off, owner told.
- 2 clips removed/blocked within 7 days → posting switched off; their source videos blacklisted.
- 3 consecutive job failures → the department stops itself and waits for the owner.
- Secrets are never logged, printed or returned by any API; the hub reads only `FB_PAGE_ID` (for the duplicate check).

## 5.5 Failure modes and what the system does

| Failure | Detection | Response |
|---|---|---|
| job crashes | non-zero exit, `job_runs.ok = 0` | `dept_status.fails += 1`; at 3 the department stops and the owner is told |
| job hangs | owner presses cancel, or the launcher stops | watcher kills the job's child processes; `Cancelled` stops the job at its next checkpoint |
| killed in the middle of a clip | phrase stuck in `producing` | returned to the queue automatically |
| lock holder dies | PID dead, or no heartbeat for 30 min | the next waiter takes the lock over |
| YouTube 403/429 | `SourceBlocked` | job A stops this round with "update yt-dlp"; it never hammers the site |
| no subtitles | adapter returns `"none"` | Whisper transcription if the product allows it, otherwise `has_subs=0` |
| token expired (FB 190/200) | Graph API error code | posting off, owner told |
| clip removed / blocked / muted | job E status check | source videos blacklisted; 2 in 7 days → posting off |
| token budget reached | gateway check before each call | department `waiting`; work resumes next run |
| account quota hit | error text from the CLI | `shared/quota.json` stops every product until the reset time |
| stock empty at a slot | job D | waits up to 50 min if a clip is being produced, otherwise skips the slot with a warning; it never posts unchecked work |
