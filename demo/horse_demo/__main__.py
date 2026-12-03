"""Horse Studio demo CLI (standard library only, Python 3.11+).

    python -m horse_demo cycle                 run A→E once for every demo product
    python -m horse_demo run demo-en produce   run one job for one product (= core.run --product … produce)
    python -m horse_demo serve [--live]        dashboard on http://127.0.0.1:8780 ; --live keeps the
                                               pipeline running slowly so you can watch the departments work
    python -m horse_demo snapshot              write ../site/data.json + cards for the static GitHub Pages demo
    python -m horse_demo reset                 delete demo data
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import time
from pathlib import Path

from .pipeline import Ctx, run_job
from .product import load
from .web import clips, serve, summary

DEMO = Path(__file__).resolve().parents[1]
PRODUCTS = DEMO / "products"
SHARED = DEMO / "shared"              # = <hub root>/shared : gpu.lock, youtube.lock, token_ledger.db, quota.json
ORDER = ["library", "phrases", "produce", "publish", "insights"]


def contexts(speed: float = 0.0) -> dict[str, Ctx]:
    out = {}
    for i, folder in enumerate(sorted(p for p in PRODUCTS.iterdir() if (p / "product.toml").exists())):
        cx = Ctx(load(folder), SHARED, speed=speed, seed=3 + i)
        out[cx.p.id] = cx
    return out


def cycle(ctxs: dict[str, Ctx], parallel: bool = True) -> None:
    def one(cx: Ctx) -> None:
        for job in ORDER:
            run_job(cx, job)
    ts = [threading.Thread(target=one, args=(cx,)) for cx in ctxs.values()]
    for t in ts:
        t.start()
        if not parallel:
            t.join()
    for t in ts:
        t.join()


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser(prog="horse_demo")
    ap.add_argument("cmd", choices=["cycle", "run", "serve", "snapshot", "reset"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "reset":
        for p in list(PRODUCTS.glob("*/data")) + [SHARED]:
            shutil.rmtree(p, ignore_errors=True)
        print("demo data removed")
        return 0
    if a.cmd == "run":
        pid, job = a.args
        return run_job(contexts()[pid], job)
    if a.cmd == "cycle":
        cycle(contexts())
        for cx in contexts().values():
            s = summary(cx)
            print(f"{s['id']}: {s['library_videos']} videos · phrases {s['phrases']} · clips {s['clips']} · "
                  f"tokens {s['tokens_today']:,}/{s['token_budget']:,}")
        return 0
    if a.cmd == "snapshot":
        site = DEMO.parent / "site"
        (site / "media").mkdir(parents=True, exist_ok=True)
        ctxs = contexts()
        data = {"products": [summary(cx) for cx in ctxs.values()], "events": {}, "clips": {}}
        for pid, cx in ctxs.items():
            data["events"][pid] = cx.db.q("SELECT * FROM events ORDER BY id DESC LIMIT 60")
            cl = clips(cx)
            for c in cl:
                name = Path(c["url"]).name
                shutil.copy(cx.p.data_dir / "stock" / name, site / "media" / f"{pid}_{name}")
                c["url"] = f"media/{pid}_{name}"
            data["clips"][pid] = cl
        (site / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        shutil.copy(Path(__file__).parent / "static" / "index.html", site / "index.html")
        print(f"static demo written to {site}")
        return 0
    # serve
    ctxs = contexts(speed=0.6 if a.live else 0.0)
    if a.live:
        def loop() -> None:
            while True:
                cycle(ctxs)
                time.sleep(5)
        threading.Thread(target=loop, daemon=True).start()
    serve(ctxs, a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
