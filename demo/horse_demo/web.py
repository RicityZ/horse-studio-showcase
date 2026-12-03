"""Hub + product API in one process (demo). The real system runs one web process per product
(ports 8771, 8772, …) and a hub (8765) that proxies /api/p/<id>/v1/... to them and rewrites URLs.
Same JSON shapes here, minus the proxy hop. Listens on 127.0.0.1 only.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .db import DEPT_TH
from .pipeline import JOBS, Ctx, run_job

STATIC = Path(__file__).resolve().parent / "static"


def summary(cx: Ctx) -> dict:
    db = cx.db
    st = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM phrases GROUP BY status")}
    cl = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM clips GROUP BY status")}
    gates = db.q("SELECT gate, SUM(passed) pass, COUNT(*) n FROM gate_results GROUP BY gate ORDER BY gate")
    return {
        "id": cx.p.id, "name": cx.p.name, "color": cx.p.color, "lang_name_th": cx.L.LANG_NAME_TH,
        "posting_enabled": db.flag("posting_enabled"), "paused": db.flag("paused"),
        "library_videos": db.val("SELECT COUNT(*) FROM videos WHERE has_subs=1", default=0),
        "library_words": db.val("SELECT COUNT(*) FROM words", default=0),
        "phrases": st, "clips": cl, "gates": gates,
        "reworks": db.val("SELECT COUNT(*) FROM reworks", default=0),
        "tokens_today": cx.ai.used_today(), "token_budget": cx.p.daily_tokens,
        "tokens_by_agent": db.q("SELECT agent, model, COUNT(*) calls, SUM(input_tokens+output_tokens) tokens "
                                "FROM ai_calls GROUP BY agent ORDER BY tokens DESC"),
        "plays": db.val("SELECT SUM(plays) FROM insights", default=0),
        "depts": [dict(r, name_th=DEPT_TH[r["dept"]]) for r in db.q("SELECT * FROM dept_status")],
    }


def clips(cx: Ctx) -> list[dict]:
    rows = cx.db.q("SELECT c.id, c.status, c.duration, c.path, ph.phrase, ph.content_json FROM clips c "
                   "JOIN phrases ph ON ph.id=c.phrase_id WHERE c.path IS NOT NULL ORDER BY c.id DESC")
    for r in rows:
        r["url"] = f"/media/{cx.p.id}/{Path(r.pop('path')).name}"
        r["meaning"] = json.loads(r.pop("content_json") or "{}").get("meaning", "")
    return rows


def make_handler(ctxs: dict[str, Ctx]):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):                       # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):                                # noqa: N802
            u = urlparse(self.path)
            parts = [p for p in u.path.split("/") if p]
            if not parts:
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if parts == ["api", "products"]:
                return self._json([summary(cx) for cx in ctxs.values()])
            if len(parts) == 4 and parts[:2] == ["api", "p"] and parts[2] in ctxs:
                cx = ctxs[parts[2]]
                if parts[3] == "events":
                    after = int(parse_qs(u.query).get("after", ["0"])[0])
                    return self._json(cx.db.q("SELECT * FROM events WHERE id>? ORDER BY id DESC LIMIT 60", (after,)))
                if parts[3] == "clips":
                    return self._json(clips(cx))
            if len(parts) == 3 and parts[0] == "media" and parts[1] in ctxs:
                f = ctxs[parts[1]].p.data_dir / "stock" / Path(parts[2]).name
                if f.exists() and f.suffix == ".svg":
                    return self._send(200, f.read_bytes(), "image/svg+xml")
            self._json({"error": "not found"}, 404)

        def do_POST(self):                               # noqa: N802
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            if len(parts) == 5 and parts[:2] == ["api", "p"] and parts[2] in ctxs and parts[3] == "run" \
                    and parts[4] in JOBS:
                cx = ctxs[parts[2]]
                threading.Thread(target=run_job, args=(cx, parts[4]), daemon=True).start()
                return self._json({"started": parts[4]})
            self._json({"error": "not found"}, 404)

    return H


def serve(ctxs: dict[str, Ctx], port: int) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctxs))
    print(f"Horse Studio demo → http://127.0.0.1:{port}")
    srv.serve_forever()
