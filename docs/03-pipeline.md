# 3 · Pipeline — five jobs, six departments, seven gates

The system is modelled as a small studio. Each **department** is an AI agent with one job and a
model size that fits it; between departments, **gates** check the work with code first (free) and
AI only where judgement is needed. Work that fails a gate is **sent back** — never silently fixed.

| Dept | Model | Routine work | When something goes wrong |
|---|---|---|---|
| 📚 library | small | — | library grows too slowly 2 rounds in a row → proposes new search queries |
| ✍️ creative | **big** | B1 pick phrases, B4 write content, express lane, rewrites | — |
| 🧐 editor | small | B6 review content + read scene context | — |
| 🎬 editing | small | — | 3 phrases fail for the same reason → proposes a setting change (never changes it itself) |
| 🔍 inspector | small | C4 look at scene frames | — |
| 📮 courier | small | — | unknown posting error → explains cause + what the owner should do |

## 3.1 End to end

```mermaid
flowchart LR
    subgraph A["A · library (Wed/Sun)"]
        A1[list channels] --> A2[search queries] --> A3[filter 20 s–20 min] --> A4[subtitles json3<br/>batches of 25] --> A5[(words · lines)]
    end
    subgraph B["B · phrases (02:00)"]
        B1[mine repeated n-grams<br/>+ creative idioms] --> B2[count scenes<br/>in library] --> B3[mix levels<br/>easy/mid/hard] --> B4[✍️ write content<br/>12 per batch] --> B5{{B5 code<br/>shape · length · width}} --> B6{{B6 🧐 editor<br/>+ scene context}}
    end
    subgraph C["C · produce (every 2 h + before slots)"]
        C1[pick oldest queued<br/>8 candidate scenes] --> C2{{C2 file<br/>A/V · black ≤30% · > −45 dB}} --> C3{{C3 Whisper<br/>hears the phrase · recut}} --> C4{{C4 🔍 frames}} --> C5{{C5 assemble<br/>4–6 scenes ≥10 s}} --> C6{{C6 final<br/>code + Whisper}} --> C7[(stock/)]
    end
    subgraph D["D · publish (06:00 12:00 18:00)"]
        D1{{page guard}} --> D2[post freshest clip] --> D3[(posts)]
    end
    subgraph E["E · insights (23:00)"]
        E1[stats 14 days] --> E2[removed/blocked?<br/>blacklist sources]
    end
    A5 --> B1
    B6 -- queued --> C1
    C7 --> D1
    D3 --> E1
    E2 -. top/bottom phrases .-> B1
    B5 -. rework ≤3 .-> B4
    B6 -. rework ≤3 .-> B4
    C6 -. swap failed scenes ≤8 .-> C5
```

## 3.2 One clip, in detail (job C)

```mermaid
sequenceDiagram
    autonumber
    participant S as scheduler
    participant J as core.run produce
    participant DB as studio.db
    participant N as youtube.lock
    participant G as gpu.lock
    participant AI as 🔍 inspector (AI)
    S->>J: spawn (file lock "produce")
    J->>DB: oldest phrase status=queued → producing
    J->>DB: clip row status=building
    J->>J: library search: token match on words (not FTS)
    J->>AI: screen_context — drop scenes whose subtitles mean something else
    loop each candidate (4 workers)
        J->>N: hold during the download batch
        J->>J: cut [start−1.5, end+1.5] at 720p
        J->>J: C2 ffprobe / blackdetect / volume
        J->>G: Whisper on CUDA float16
        J->>J: C3 phrase heard? recut [first−0.25, last+0.35], stretch ≈2.7 s, no shot cross
        J->>AI: C4 frames OK?
        J->>DB: gate_results, scenes(status)
    end
    J->>J: C5 fewest scenes that reach ≥10 s
    J->>G: ffmpeg + ASS text rows (layout.toml), NVENC
    J->>J: C6 duration, contrast, loudness, Whisper again
    alt pass
        J->>DB: clip status=stock, phrase done
    else scene failed C6
        J->>DB: reworks(round), swap only that scene
    else rounds exhausted
        J->>DB: phrase failed (retry after 24 h, max 3)
    end
    J-->>S: exit 0
```

## 3.3 Gates

| Gate | Checked by | Cost | Sends back to |
|---|---|---|---|
| B5 | code: length in `PHRASE_SIZE`, `norm(join(lines)) == norm(phrase)`, real rendered width via `layout()` | 0 tokens | creative |
| B6 | AI editor + scene-context screen | small model | creative |
| C2 | ffprobe, blackdetect, volumedetect | 0 | (scene dropped) |
| C3 | Whisper word timestamps on GPU | GPU | (scene dropped) |
| C4 | AI looks at sampled frames | small model | (scene dropped) |
| C5 | enough passing scenes & seconds | 0 | editing (find more) |
| C6 | final file: code + Whisper | GPU | editing (swap scene / rework) |

## 3.4 Express lane

The owner can type *"make one about being late, easy"* in the web UI or Discord:

```mermaid
flowchart LR
    R[owner request] --> I[✍️ ideas for the request<br/>+ mined phrases] --> P[pick 5 with content<br/>in ONE call] --> K{library has<br/>enough scenes?}
    K -- yes --> Q[B5 → B6 → full job C]
    K -- no --> L[live search 3×15<br/>source=live] --> Q
    Q -- fails --> ALT[switch to an alternate phrase]
    Q -- passes --> POST[post now<br/>still under posting_enabled + paused]
```

Express jumps the queue (the routine job C finishes its current clip and yields via the production
lock), takes priority on the shared YouTube lock, and its tokens are billed to lane `express`,
outside the daily routine budget.

## 3.5 Numbers that shaped the pipeline

All of these come from comments next to the settings in production, written when each value was tuned:

| Setting | Value | Why |
|---|---|---|
| `CANDIDATE_SCENES` | 8 | spare candidates, because C2–C4 reject some scenes |
| `CUT_WORKERS` / `CUT_TIMEOUT` | 4 / 60 s | a normal scene downloads in 6–12 s; the old 180 s wait was dropped in favour of using another scene |
| `SCENE_SEC` | 2.7 s | 4–5 scenes reach the 10 s minimum without padding |
| `HARD_MIN_SCENES` | 10 | only ~18 % of the scenes for hard phrases pass every gate |
| `EXPRESS_MIN_SCENES` | 5 | very short scenes (~1.2 s) fail C3 almost half the time |
| `SCREEN_MIN_SCENES` | 6 | minimum number of distinct, meaning-matched scenes after the context screen; the threshold was measured on 58 phrases |
| B4 batch | 12 phrases ≈ 7 000 tokens | why routine work is split across days when the budget is tight |
| `RETRY_AFTER_HOURS` / `RETRY_MAX_FAILS` | 24 h / 3 | a phrase that failed for lack of scenes gets another chance after the library grows |

## 3.6 Schedule

```mermaid
gantt
    title A product's day (post slots 06/12/18)
    dateFormat HH:mm
    axisFormat %H:%M
    section A library
    library (Wed, Sun)     :03:00, 2h
    section B phrases
    phrases                :02:00, 1h
    section C produce
    every 2 h              :00:00, 30m
    fresh for 06:00        :03:00, 3h
    fresh for 12:00        :09:00, 3h
    fresh for 18:00        :15:00, 3h
    section D publish
    post                   :milestone, 06:00, 0m
    post                   :milestone, 12:00, 0m
    post                   :milestone, 18:00, 0m
    section E insights
    insights + summary     :23:00, 30m
```

The hub scheduler does not hard-code this: every minute it asks each product
`GET /api/v1/schedule/due`, so slots the owner edits in the UI apply immediately, per language.
