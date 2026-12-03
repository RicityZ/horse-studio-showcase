# 8 · API reference

Production uses FastAPI and listens on `127.0.0.1` only. Every route marked ✍️ changes state and
requires the `X-Horse` header, which stops a web page from driving the system from the owner's browser (CSRF).

## 8.1 Product API — `http://127.0.0.1:<port>/api/v1/…`

Through the hub the same routes are under `/api/p/<id>/v1/…`.

### Read

| Method & path | Returns |
|---|---|
| `GET /health` | `{product, name, path, core_version, color, lang_name_th, ok, paused, posting_enabled, page_id, page_name, phrase_rule, example_phrases}` — `page_name` is the *expected* name from config, never a secret |
| `GET /summary` | phrase queue · stock · library size · posts today · tokens today · stopped departments |
| `GET /state` | all department rows + switches, used for the first paint of the UI |
| `GET /stream` | **SSE**: `event` and `status` messages as they happen |
| `GET /events?after=<id>` | activity log page |
| `GET /dept/{dept}` | one department: state, recent events, failures |
| `GET /stock` | clips ready to post, by lane |
| `GET /clips` · `GET /clips/{id}` | clips with phrase, gates, scenes, rework history |
| `GET /phrases` | phrase queue by status / level / lane |
| `GET /media/{clip_id}` | the MP4 file (supports `Range`) |
| `GET /stats` · `GET /dashboard` · `GET /dashboard/posts/{id}` | Facebook / TikTok stats, per-post history |
| `GET /settings` | the owner-editable settings (layer 5 of the config precedence) |
| `GET /sources/{channels\|queries}` | seed channels / search queries |
| `GET /system/procs` | processes of *this* product grouped as web / job / claude / yt-dlp / ffmpeg … |
| `GET /schedule/due` | jobs due this minute; this is what the hub scheduler asks |

### Write ✍️

| Method & path | Effect |
|---|---|
| `POST /express` | queue an owner request (`{request}` free text or a typed phrase); one request = one clip |
| `POST /control` | `paused`, `posting_enabled`, resume a stopped department |
| `POST /cancel` | `{job: "produce" \| … \| "all"}` stops running jobs within ~1 s; never interrupts an upload |
| `PUT /settings` | update owner settings (validated; post slots apply immediately) |
| `POST /sources/{kind}` | add / remove a channel or query (each adapter checks the entry and adds a prefix when needed) |
| `POST /phrases` | `{action: pick \| add \| drop …}`: the owner adds a phrase or moves it to the front of the queue |
| `POST /clips/{id}/post` | post this stock clip now (still subject to the page guard and `posting_enabled`) |
| `POST /dashboard/refresh` | fetch stats now |
| `POST /bot/{name}` | allow-listed data functions for the Discord bot |
| `POST /system/shutdown` | stop **this** product only |

## 8.2 Hub API — `http://127.0.0.1:8765`

| Method & path | |
|---|---|
| `GET /api/products` | every product from `products.toml` with its `/health`, plus `duplicate_page_ids` (red banner) |
| `GET /api/hub/health` | hub itself |
| `POST /api/system/shutdown` ✍️ | stop everything through the launcher: scheduler first, wait for jobs, then webs, bot, hub |
| `* /api/p/{id}/{rest}` | proxy to the product. Forwards `X-Horse`, streams SSE unbuffered, passes `Range` through, and rewrites `/api/v1/` → `/api/p/{id}/v1/` in JSON and SSE bodies |
| `GET /` | the React frontend |

## 8.3 Example

```http
GET /api/p/horse-en/v1/health
```

```json
{
  "product": "horse-en", "name": "Horse EN", "core_version": "1.1.0", "color": "#e8c27a",
  "lang_name_th": "ภาษาอังกฤษ", "ok": true, "paused": false, "posting_enabled": true,
  "page_id": "…", "page_name": "", "phrase_rule": "วลีอังกฤษ 2–7 คำ",
  "example_phrases": ["break a leg", "piece of cake"]
}
```

## 8.4 Demo API (this repo)

The demo exposes a smaller set on `http://127.0.0.1:8780`:

| | |
|---|---|
| `GET /api/products` | summary of every demo product (departments, phrase states, gate pass rates, tokens) |
| `GET /api/p/{id}/events` | latest 60 events |
| `GET /api/p/{id}/clips` | clip cards |
| `POST /api/p/{id}/run/{job}` | run `library \| phrases \| produce \| publish \| insights` in a thread |
| `GET /media/{id}/{file}.svg` | a clip card |
