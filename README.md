# 🐴 Horse Studio

**An autonomous, multi-language studio that turns real video dialogue into short phrase-teaching
clips and publishes them, three a day, one Facebook page per language.**

> ภาษาไทย: [README.th.md](README.th.md)

![architecture](docs/assets/architecture.svg)

This repository is a **portfolio showcase**: the design documents of the production system plus a
small runnable demo of its core engine. The production code runs privately on a single Windows PC
(RTX 4060), and its pages post on their own. The demo re-implements the same design with the AI,
video sources, rendering and publishing **mocked**, so anyone can run it in seconds with plain Python.

![dashboard](docs/assets/dashboard.png)

## What the system does

1. **Builds a scene library.** It lists videos from seed channels and search queries, downloads subtitles, and tokenises every word with timestamps. When a video has no subtitles, it runs Whisper on the GPU instead.
2. **Picks phrases worth teaching.** It mines n-grams that are spoken in many different videos, and an AI "creative" adds idioms. A phrase is accepted only if the library has enough real scenes of it.
3. **Writes the lesson.** The creative agent writes the meaning, explanation, reading and examples. A code gate (B5) checks length and the real rendered width, then an AI editor (B6) reviews the content. Work that fails is sent back, at most 3 rounds.
4. **Produces the clip.** For each phrase it:
   - cuts candidate scenes
   - checks each file (black frames, loudness)
   - uses Whisper to confirm the phrase is actually heard, and recuts around it
   - has an AI inspector look at the frames
   - assembles 4–6 scenes into a 10–15 s vertical video with text rows from `layout.toml`, encoded with NVENC
   - runs a final check on the whole clip
5. **Publishes safely.** Before every post a page guard checks that the token belongs to the expected page. Only clips that passed every gate can be posted.
6. **Watches results.** It collects stats, blacklists the sources of removed or blocked clips, and turns posting off by itself when something looks wrong.

## Engineering highlights

| | |
|---|---|
| **Plugin languages** | core knows a language only through a versioned *product contract* (`product.toml`, `lang.py`, `layout.toml`, 11 prompts). Adding Chinese changed none of the English behaviour, which golden-file tests verify byte for byte. |
| **One product = one folder = one git repo** | each language can be started, stopped, rolled back and backed up on its own. A thin hub proxies all of them into one UI. |
| **Shared-resource locks** | one GPU and one home IP are shared by all languages, so cross-process locks *queue, never fail*. The network lock has a heartbeat and priorities, so a clip that must make the next post slot goes first. |
| **AI with a budget** | six department agents use big or small models as the task needs. There is a per-language daily token budget, a hub-wide ledger, and an account-wide quota stop. Half-done work is stored and resumed the next day. |
| **Quality gates and rework loops** | 7 gates (B5, B6, C2–C6). Code checks run first because they cost nothing; AI is used only where judgement is needed. Every gate result and every rework is recorded. |
| **Safe operations** | wrong-page protection has 4 layers. A department stops itself after 3 failures in a row. Cancel kills only the cancelled job's child processes and never cuts an upload in the middle. The scheduler can't start the same job twice. |
| **Observable** | every state change becomes an `events` row, which feeds the SSE stream, a pixel-art office where six horses carry work between desks, a Discord bot and daily reports. |

## Design documents

| | |
|---|---|
| [1 · Architecture](docs/01-architecture.md) | context, containers & processes, ports, why this shape, deployment |
| [2 · Core design](docs/02-core-design.md) | package map, product contract (class diagram), settings precedence, source adapters |
| [3 · Pipeline](docs/03-pipeline.md) | jobs A–E, departments, gates, sequence of one clip, express lane, daily schedule |
| [4 · Data model](docs/04-data-model.md) | ERDs, state machines for phrase / clip / department |
| [5 · Concurrency & safety](docs/05-concurrency-and-safety.md) | locks, cancel, token budget, wrong-page protection |
| [6 · Operations](docs/06-operations.md) | multi-session AI development process, git flow, testing strategy, observability |

All diagrams are Mermaid, so GitHub renders them directly.

## Run the demo

Requires **Python 3.11+**. Uses the standard library only, so there is nothing to install.

```bash
cd demo
python -m horse_demo cycle            # run jobs A→E once for both demo languages
python -m horse_demo serve --live     # dashboard at http://127.0.0.1:8780, pipeline keeps running slowly
python -m unittest discover -s tests  # 14 tests
```

Other commands: `run demo-en produce` (one job), `snapshot` (writes the static `site/` for GitHub
Pages), `reset`.

| Demo | Production |
|---|---|
| `FakeAdapter` builds videos from `sources/corpus.txt` (synthetic dialogue) | YouTube / Bilibili via yt-dlp |
| deterministic `MockAI`; token accounting is real | Claude CLI with 11 prompt files per language |
| SVG "clip card" drawn from `layout.toml` | ffmpeg + ASS subtitles + NVENC, 1080×1920 MP4 |
| random pass/fail for C2–C4 | ffprobe/blackdetect, Whisper on CUDA, AI frame inspection |
| mock page; page guard compares ids | Facebook Graph API, TikTok |
| hub and products in one process | hub :8765 proxying product processes :8771, :8772 |

```
demo/
├─ horse_demo/          the engine: product · db · pipeline · ai · sources · locks · render · web
├─ products/demo-en/    product.toml · lang.py · layout.toml · sources/corpus.txt
├─ products/demo-zh/    same contract, Chinese tokenizer (one token per character)
└─ tests/
```

## Tech

Python · SQLite (WAL) · ffmpeg / NVENC · faster-whisper (CUDA) · yt-dlp · Claude · React + TypeScript
(frontend) · Discord bot · Windows process management

## Responsible use

The demo contains no third-party media or transcripts; all dialogue is written for this demo.
The production system posts short excerpts with educational commentary, stops itself when a platform
removes or blocks a clip, and blacklists that source.

## Author

Designed and directed by *Kittipit Wongwan*. The implementation was built with AI coding agents
(Claude Code), working as a coordinated team under written briefs, owner-approved contracts and
reviewed merges. The process is described in [docs/06-operations.md](docs/06-operations.md).
