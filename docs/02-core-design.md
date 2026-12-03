# 2 · Core design

`core` is a plain Python package (~10 k lines). It knows **nothing** about any particular
language: everything language-specific comes in through the product contract.

## 2.1 Package map

```mermaid
flowchart TB
    run["core.run<br/>single entry point · picks product BEFORE config loads"]
    product["core.product<br/>contract loader + validation"]
    config["core.config<br/>layered settings"]
    subgraph pipeline["core.pipeline"]
        A[a_library] --> B[b_phrases] --> C[c_produce] --> D[d_publish] --> E[e_insights]
        X[express] ; SCH[schedule] ; SUM[summary]
    end
    subgraph lib["core.library"]
        library[library · scene search] ; mining[mining · n-grams] ; content[content · B5 rules] ; subs ; ids[ids · safe_name]
    end
    subgraph media["core.media"]
        render[render · layout + ffmpeg/ASS] ; checks[checks · C2/C6] ; whisper[whisper · C3] ; screen[screen · context] ; colors
    end
    subgraph ai["core.ai"]
        aimod[ai · CLI gateway, budget] ; agents[agents · 6 departments]
    end
    subgraph sources["core.sources"]
        base[base · VideoInfo, Seg] ; youtube ; bilibili
    end
    subgraph publish["core.publish"]
        facebook ; page_guard ; tiktok ; metrics
    end
    subgraph data["core.data"]
        db[db · schema, events, status] ; migrations ; settings ; phrasebook ; storage
    end
    subgraph ops["core.ops"]
        locks ; gpu_lock ; net_lock ; cancel ; quota ; token_ledger ; procs ; winproc
    end
    web["core.web<br/>api · views · dashboard · demo"]

    run --> product --> config
    run --> pipeline
    pipeline --> lib & media & ai & sources & publish & data & ops
    web --> pipeline & data
```

Rules that keep it clean:

- `core.run` sets the product **before** `core.config` is imported → every module reads one, already-resolved config.
- `lang.py` is loaded **by file path with a unique module name** — two products in one process never clash, and core never imports a product as a package.
- Every external program (yt-dlp, ffmpeg, claude) goes through `ops.procs` / `ops.winproc` so a *cancel* can kill exactly the children of the cancelled job, and no console window ever pops up.

## 2.2 Product contract (v1.1)

```mermaid
classDiagram
    class Product {
        +Path path  «identity»
        +str id
        +str lang
        +str core_version  ">=1.0,<2.0"
        +int port
        +str color
        +list post_slots
        +list library_slots
        +Budget budget
        +Whisper whisper
        +Sources sources
        +dict overrides
    }
    class LangModule {
        <<lang.py>>
        +CODE
        +norm(text) list~str~
        +join(tokens) str
        +segment(tokens) list~str~
        +phrase_size(phrase) int
        +PHRASE_SIZE (lo, hi)
        +worth_showing(gram) bool
        +clean_owner_phrase(s) str
        +EXAMPLE_FIELD
        +EXTRA_FIELDS
        +LIMITS
        +PROMPT_TEXT
        +RUDE_WORDS
        +LANG_NAME_TH …
    }
    class Layout {
        <<layout.toml>>
        +canvas box_x box_y box_w box_h fit
        +fonts
        +row[] field size y font wrap
    }
    class Prompts {
        <<prompts/*.md — 11 files>>
        creative_write
        editor_review
        inspector_context
        …
    }
    class SourceAdapter {
        <<module>>
        +PREFIX
        +list_channel(entry, limit)
        +search(query, n)
        +fetch_transcripts(ids, workdir, cfg)
        +fetch_audio(id, out, timeout)
        +cut(id, start, end, out, timeout)
    }
    Product *-- LangModule
    Product *-- Layout
    Product *-- Prompts
    Product o-- "1..*" SourceAdapter : sources.adapters
```

| English | Chinese |
|---|---|
| `norm`: lowercase words | one token per Han character; a Latin/digit run = one token |
| `segment`: identity | jieba word units (mining counts words, search matches characters) |
| `phrase_size`: word count, 2–7 | character count |
| Whisper `base.en`, float16 | `medium`/`large-v3`, `int8_float16`, VAD, hallucination `drop_lines` |
| subtitles from YouTube json3 | Bilibili first, no subtitles → download audio → Whisper full transcript |
| layout: `fit = "crop"` | `fit = "pad"` (keeps burned-in subtitles visible) |

Versioning: contract `vX.Y` ↔ `core.__version__ X.Y.z`. New optional keys bump Y; absent = old
behaviour. A product declares `core_version`; the loader rejects a mismatch and rejects unknown values.

## 2.3 Settings — exactly one place per setting

```mermaid
flowchart LR
    d["1 · core defaults<br/>core/config.py"] --> h["2 · hub .env<br/>machine keys only:<br/>WHISPER_DEVICE, VIDEO_ENCODER,<br/>CLAUDE_CMD, MODEL_*"] --> t["3 · product.toml<br/>structured keys + [overrides]"] --> e["4 · product .env<br/>page id/token (secrets)"] --> s["5 · data/settings.json<br/>owner edits in the web UI"]
    style s fill:#e8c27a33
```

- core reads **only whitelisted keys** from the hub `.env` — a stray page token there can never reach a product.
- A legacy key that has a structured home (`POST_SLOTS` → `post_slots`, `WHISPER_MODEL` → `[whisper]`) is **an error** inside `[overrides]`.
- Precedence is resolved in core, never via `os.environ.setdefault` (which silently inverts levels 2 and 4 in child processes).

## 2.4 Source adapters & ids

```mermaid
sequenceDiagram
    participant A as core (job A)
    participant Y as adapter (youtube / bilibili)
    participant W as core.media.whisper
    participant DB as studio.db
    A->>Y: list_channel / search  (site ids, no prefix)
    A->>Y: fetch_transcripts(ids)
    alt subtitles
        Y-->>A: (word_segs, line_segs)
    else "none" and transcribe_missing
        A->>Y: fetch_audio(id)
        A->>W: transcribe_full (under gpu.lock)
        W-->>A: (word_segs, line_segs)
    else "fail"
        Y-->>A: retry next round (sub_tries++)
    end
    A->>A: lang.norm(seg.text) → tokens, time spread evenly, dedup overlaps
    A->>DB: videos(id = "yt_<id>" / "bili_<id>"), words, lines
```

Stored id = `<PREFIX>_<site id>`, split at the first `_`. Never `:` (NTFS alternate data streams);
every filename goes through `safe_name()`.

## 2.5 Trade-offs

| Choice | Gained | Paid |
|---|---|---|
| `lang.py` is Python code, not config | full power: jieba, regexes, custom profanity rules | a product can run arbitrary code → products are trusted, owner-reviewed repos |
| tokens on a `words` table instead of FTS search | the same tokenizer for subtitles, phrases and Whisper; works per character for Chinese | a bigger table (one row per spoken word) → index on `word`, and mining samples at most 4 000 videos so RAM stays bounded |
| per-key settings layers | the owner tunes from the UI without touching files, and nothing is silently overridden | the loader is stricter (unknown or misplaced keys are errors), so a misconfigured product fails loudly at start |
| config resolved once at import | every module sees the same values, and they are simple to read | the product must be chosen *before* `core.config` is imported → `core.run` handles `--product` first |
| CLI-based AI (Claude Code) instead of an SDK | same account and quota as interactive use; prompts are plain files | parsing JSON out of text; timeouts and quota messages are handled in one gateway |

## 2.6 The demo in this repo

[`demo/horse_demo`](../demo/horse_demo) is a ~900-line, standard-library-only re-implementation of
this design: same contract shape (`product.toml`, `lang.py`, `layout.toml`), same table and status
names, same gate names, same locks — with AI, video sources, rendering and publishing mocked.
