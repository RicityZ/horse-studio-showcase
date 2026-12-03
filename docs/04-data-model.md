# 4 · Data model

One SQLite file per product (`<product>/data/studio.db`, WAL mode, thread-local connections,
`busy_timeout` 30 s). Schema versioned with `PRAGMA user_version` + idempotent migrations.
Hub-wide data lives apart in `shared/token_ledger.db`.

## 4.1 ERD — production

```mermaid
erDiagram
    VIDEOS ||--o{ WORDS : "tokenised subtitles"
    VIDEOS ||--o{ LINES : "display lines (FTS5)"
    VIDEOS ||--o{ SCENES : "cut from"
    VIDEOS ||--o{ SCENE_SCREEN : "AI context verdicts"
    PHRASES ||--o{ SCENES : "candidates"
    PHRASES ||--o{ CLIPS : "rendered as"
    PHRASES ||--o{ REWORKS : "content rounds"
    PHRASES ||--o{ GATE_RESULTS : "B5 B6"
    CLIPS ||--o{ SCENES : "uses"
    CLIPS ||--o{ REWORKS : "scene swaps"
    CLIPS ||--o{ GATE_RESULTS : "C2–C6"
    CLIPS ||--o{ POSTS : "Facebook"
    CLIPS ||--o{ TIKTOK_POSTS : "TikTok"
    POSTS ||--o{ INSIGHTS : "daily stats"
    TIKTOK_POSTS ||--o{ TIKTOK_INSIGHTS : "stats"
    EXPRESS_REQUESTS }o--o| PHRASES : "chosen phrase"
    EXPRESS_REQUESTS }o--o| CLIPS : "result"

    VIDEOS {
        text id PK "yt_xxx / bili_xxx"
        text channel
        text title
        real duration
        text source "seed | open | live"
        text last_used_at "reuse after 14 days"
        int blacklisted
        int has_subs
        int sub_tries
    }
    WORDS {
        text video_id PK
        int idx PK
        text word "lang.norm token"
        real start
        real end
    }
    LINES {
        text video_id
        real start
        real end
        text text
    }
    PHRASES {
        int id PK
        text phrase
        text content_json "meaning, explain, examples, caption…"
        text status "proposed→draft→queued→producing→done|failed"
        text lane "regular | express"
        text level "easy | mid | hard"
        int picked "owner chose it"
        int scene_count
        int content_rounds
        text fail_reason
    }
    SCENES {
        int id PK
        int phrase_id FK
        int clip_id FK
        text video_id FK
        real start
        real end
        text status "candidate | heard | used | rejected"
        text reason
    }
    SCENE_SCREEN {
        text key PK "phrase"
        text video_id PK
        real start PK
        int keep
        text reason
    }
    CLIPS {
        int id PK
        int phrase_id FK
        text path
        real duration
        text lane
        text status "building→stock→posted | rejected"
        int rework_count
        real min_contrast
        real size_mb
    }
    REWORKS {
        int id PK
        int clip_id FK
        int phrase_id FK
        int round
        text failed_gate
        text sent_to "department"
        text reason
    }
    GATE_RESULTS {
        int id PK
        text gate "B5 B6 C2..C6"
        int passed
        text reason
        int phrase_id FK
        int clip_id FK
    }
    POSTS {
        int id PK
        int clip_id FK
        text fb_video_id
        text slot "06:00 | 12:00 | 18:00 | express"
        text status
        text error
    }
    TIKTOK_POSTS {
        int id PK
        int clip_id FK
        text publish_id
        text mode
        text status
    }
    INSIGHTS {
        int post_id FK
        text fetched_at
        int plays
        int reach
        int likes
        int comments
        int shares
        text fb_status "ok | removed | blocked | muted"
    }
    TIKTOK_INSIGHTS {
        int id PK
        int tt_post_id FK
        int views
        int likes
        int saves
        real completion
    }
    EXPRESS_REQUESTS {
        int id PK
        text request "owner text"
        text status "waiting→working→done|failed|cancelled"
        int phrase_id FK
        text alternates "JSON"
        int clip_id FK
    }
```

## 4.2 ERD — operations & observability

```mermaid
erDiagram
    DEPT_STATUS ||--o{ EVENTS : "status / handoff / rework"
    DEPT_STATUS ||--o{ JOB_RUNS : "runs"
    DEPT_STATUS ||--o{ AI_CALLS : "agent"
    DEPT_STATUS ||--o{ PROPOSALS : "suggests"
    CONTROL {
        text key PK "paused, posting_enabled, stopped_<dept>, cancel_<job>"
        text value
    }
    DEPT_STATUS {
        text dept PK "library creative editor editing inspector courier"
        text state "idle working waiting error stopped"
        text message
        text phrase
        int cur
        int total
        int fails "consecutive"
    }
    EVENTS {
        int id PK
        text ts
        text dept
        text level
        text kind "status handoff rework fail info"
        text message
        text data_json
    }
    JOB_RUNS {
        int id PK
        text job
        text dept
        text started_at
        text ended_at
        int ok
        text error
    }
    AI_CALLS {
        int id PK
        text agent
        text lane "regular | express"
        text model
        int input_tokens
        int output_tokens
        real cost_usd
        int ok
        text purpose
    }
    PROPOSALS {
        int id PK
        text dept
        text kind
        text text
        text status "pending"
    }
    PAGE_STATS {
        int id PK
        text ts
        int followers
        text daily_json
    }
    LEDGER_CALLS {
        int id PK
        text product
        text agent
        text lane
        int input_tokens
        int output_tokens
    }
```

`events` is the single activity log: the web UI's SSE stream, the pixel-office animation
(horses walking a scroll/film/can to the next desk on `handoff`), the Discord daily summary and the
markdown daily report all read it. `LEDGER_CALLS` lives in `shared/token_ledger.db` (all products).

## 4.3 State machines

```mermaid
stateDiagram-v2
    direction LR
    state "Phrase" as P {
        [*] --> proposed: B3 picked
        proposed --> draft: B4 written
        draft --> draft: B5/B6 fail (round ≤ 3)
        draft --> queued: B5 + B6 pass
        draft --> failed: 3 rounds
        queued --> producing: job C
        producing --> done: clip in stock
        producing --> failed: not enough scenes
        failed --> queued: retry after 24 h (≤ 3×)
    }
```

```mermaid
stateDiagram-v2
    direction LR
    [*] --> building
    building --> building: C6 fail → swap scene (≤ 8) / rework (≤ 3)
    building --> stock: C6 pass
    building --> rejected: rounds exhausted
    stock --> posted: slot / express
    posted --> [*]
    note right of stock: only status='stock' can ever be posted
```

```mermaid
stateDiagram-v2
    direction LR
    [*] --> idle
    idle --> working: job starts
    working --> waiting: GPU / network queue, budget
    waiting --> working
    working --> idle: done
    working --> error: job failed
    error --> stopped: 3 consecutive failures
    stopped --> idle: owner presses "resume department"
```

## 4.4 Data rules

- Video ids carry the adapter prefix (`yt_`, `bili_`) in every id column; external ids (`fb_video_id`, TikTok `publish_id`) never do.
- Library search compares tokens on `words` (exact token sequence), not FTS — the same `lang.norm` is used for subtitles, phrases and Whisper output, so Chinese works per character.
- Live data is read by tools only through a copy made with the SQLite backup API (`mode=ro`).
