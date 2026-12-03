# 9 · Cutover night: incidents and lessons

The move from the single-language app to the platform was carried out live, overnight from 2 to 3
December 2026, while the English page kept its posting schedule. These are the real problems
from that night and what changed because of them.

## 9.1 Timeline

```mermaid
timeline
    title 2026-12-02 → 03 (local time)
    2 Dec       : T1 M0–M7 core, hub, data migration, rehearsal on a copy of live data
                : T2 English product folder · T3 Chinese product folder
    00.46       : Chinese library → HTTP 429 from YouTube
    01.11       : two library jobs hit YouTube at the same time
    01.29–01.49 : Chinese page goes live · posting switched on for both pages
    01.46       : English posting switched off by a UI misclick
    04.06–05.20 : releases v1.1.1 → v1.1.4 (audio retries, office view, Chinese audio prefetch)
    06.00       : first post of the new system — Facebook 06.00.18, TikTok 06.00.40
```

## 9.2 Incidents

| # | What happened | Root cause | Fix | Lesson |
|---|---|---|---|---|
| 1 | Chinese library job got **HTTP 429** | an empty auto-subtitle language list still made yt-dlp request subtitles | product fix + **core guard**: an empty `subtitle_langs_*` list never runs yt-dlp; new contract key `fetch_subtitles = false` | when a config value is empty, it must mean "do nothing", not "use the default" |
| 2 | Two library jobs (en + zh) downloaded from YouTube **at once** | locks were per product; the IP is per machine | **`shared/youtube.lock`**: per batch, heartbeat, priorities; `library_slots` so languages use different hours | model a shared resource where it is really shared: here the machine, not the product |
| 3 | English **posting switched off by a misclick** | "disable posting" sat next to "cancel job" | button moved; the enable button shows the page name and the product colour | a dangerous control needs both distance and context on screen |
| 4 | Audio download failures were stored as "no subtitles", so those videos were never retried | a transient error was classified as permanent | v1.1.1 / v1.1.3: retry transient errors (including bare "Video unavailable"); throttled rounds don't use up tries; the stall message depends on the kind of error | classify errors as *retry / permanent / throttled* explicitly |
| 5 | Phrases stuck in `producing` for more than 2 h after restarts | a restart killed the job in the middle of a clip | on start, items stuck in `producing` go back to the queue | every state you enter must have a way out after a crash (the demo has the same rule) |
| 6 | A stale `library.lock` after a forced stop | the process was killed while holding the lock | already handled by design: the PID inside the lock is checked, a dead PID makes it stale, and the next run took it over | locks must recover on their own after a crash |
| 7 | Chinese runs were slow: one Whisper `medium` at a time, waiting on downloads | download and transcription ran in sequence | v1.1.4 **prefetch**: 1 download running in parallel with 1 Whisper, under the GPU lock | overlap I/O with GPU work, but keep the GPU itself serialized |

## 9.3 Process lessons

- **Restart only with jobs drained.** `launcher --stop --wait-min N` stops the scheduler first and then waits for running jobs. Each restart that night was timed around running jobs, and the owner had to say "force" before anything was killed.
- **Approvals belong to the owner.** One AI session relaying "the owner said yes" was not allowed to unlock actions that use real tokens in another session. Real-secret actions are approved in the session that runs them.
- **Track what was not verified.** Every progress note has a "not verified" line, for example "the office page was not checked in a browser (the live UI is off-limits to sessions)". That line is how follow-ups were caught.
- **Tag every release.** v1.1.0 (cutover baseline) → v1.1.4 in about 6 hours. The tests on each branch went from 424 to 460, and each tag maps to one master merge.
