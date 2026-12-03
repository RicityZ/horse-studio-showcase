"""The five jobs (A–E). Each job belongs to a department; the hub scheduler starts them by time slot.

A library   build the scene library: list videos → subtitles → words/lines
B phrases   mine phrases → creative writes content → B5 code gate → B6 editor gate (rework ≤3)
C produce   find scenes → C2 file check → C3 "hear" the phrase → C4 inspector → C5 assemble → C6 final
D publish   page guard → post the oldest stock clip
E insights  pull stats, flag removed/blocked clips

Every gate writes gate_results; every failure that goes back to an earlier department writes reworks.
"""
from __future__ import annotations

import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import render
from .ai import BudgetExceeded, Gateway
from .db import DEPT_TH, Db, ts
from .locks import FileLock, shared_lock
from .product import Product
from .sources import ADAPTERS

JOBS = {"library": "library", "phrases": "creative", "produce": "editing", "publish": "courier",
        "insights": "courier"}


class Ctx:
    def __init__(self, p: Product, shared: Path, speed: float = 0.0, seed: int = 3):
        self.p, self.shared, self.speed = p, Path(shared), speed
        self.db = Db(p.data_dir / "studio.db")
        self.ai = Gateway(self.db, p.id, p.daily_tokens, self.shared)
        self.rnd = random.Random(seed)
        self.L = p.lang

    def beat(self, n: float = 1.0) -> None:            # slow down so the dashboard can be watched live
        if self.speed:
            time.sleep(self.speed * n)


# ---------------------------------------------------------------- A library
def job_library(cx: Ctx) -> None:
    db, L = cx.db, cx.L
    adapter = ADAPTERS[cx.p.toml["sources"]["adapters"][0]](cx.p.path)
    db.say("library", "working", "A1 ดึงรายการวิดีโอจากช่องตั้งต้น")
    with shared_lock(cx.shared / "youtube.lock",
                     on_wait=lambda: db.say("library", "waiting", "รอคิวเน็ต (อีกภาษากำลังโหลด)")):
        vids = [v for ch in cx.p.toml["sources"].get("channels", ["demo"]) for v in adapter.list_channel(ch, 12)]
        cx.beat()
        vids = [v for v in vids if 20 <= (v.duration or 0) <= 1200]            # A3 length filter
        new = [v for v in vids if not db.val("SELECT 1 FROM videos WHERE id=?", (f"{adapter.PREFIX}_{v.id}",))]
        db.say("library", "working", f"A4 โหลดคำบรรยาย {len(new)} วิดีโอ")
        subs = adapter.fetch_transcripts([v.id for v in new])
    cx.beat()
    for v in new:
        vid = f"{adapter.PREFIX}_{v.id}"
        segs = subs[v.id]
        db.ex("INSERT INTO videos(id,channel,title,duration,fetched_at,has_subs) VALUES(?,?,?,?,?,?)",
              (vid, v.channel, v.title, v.duration, ts(), int(segs != "none")))
        if segs == "none":
            continue
        words, idx = [], 0
        for s in segs:                                   # A5 core spreads each seg's time over its tokens
            toks = L.norm(s.text)
            step = (s.end - s.start) / max(1, len(toks))
            for k, w in enumerate(toks):
                words.append((vid, idx, w, s.start + k * step, s.start + (k + 1) * step))
                idx += 1
        db.executemany("INSERT INTO words VALUES(?,?,?,?,?)", words)
        db.executemany("INSERT INTO lines(video_id,start,end,text) VALUES(?,?,?,?)",
                       [(vid, s.start, s.end, s.text) for s in segs])
    total = db.val("SELECT COUNT(*) FROM videos WHERE has_subs=1", default=0)
    db.say("library", "idle", f"คลังมี {total} วิดีโอที่มีคำบรรยาย (+{len(new)})")
    db.handoff("library", "creative", "film", "คลังฉากพร้อมให้ขุดวลี")


# ---------------------------------------------------------------- scene search (token match on `words`)
def find_scenes(cx: Ctx, phrase: str) -> list[dict]:
    toks = cx.L.norm(phrase)
    if not toks:
        return []
    hits, seen = [], set()
    for first in cx.db.q("SELECT video_id, idx, start FROM words WHERE word=?", (toks[0],)):
        rest = cx.db.q("SELECT word, end FROM words WHERE video_id=? AND idx BETWEEN ? AND ? ORDER BY idx",
                       (first["video_id"], first["idx"], first["idx"] + len(toks) - 1))
        if [r["word"] for r in rest] == toks and first["video_id"] not in seen:
            seen.add(first["video_id"])                  # one scene per video = distinct moments
            hits.append({"video_id": first["video_id"], "start": first["start"], "end": rest[-1]["end"]})
    return hits


# ---------------------------------------------------------------- B phrases
def _mine(cx: Ctx) -> list[tuple[str, int]]:
    """B1 (easy lane): phrases said in many different videos."""
    L = cx.L
    lo, hi = L.PHRASE_SIZE
    by_video: dict[str, set] = defaultdict(set)
    for r in cx.db.q("SELECT video_id, text FROM lines"):
        units = L.segment(L.norm(r["text"]))
        for n in range(1, min(hi, len(units)) + 1):
            for i in range(len(units) - n + 1):
                g = tuple(units[i:i + n])
                if L.worth_showing(g):
                    by_video[L.join(list(g))].add(r["video_id"])
    cnt = Counter({p: len(v) for p, v in by_video.items() if lo <= L.phrase_size(p) <= hi})
    return cnt.most_common(400)


def _write_content(cx: Ctx, phrase: str, shorten: bool = False) -> dict:
    """Mock of the creative agent (prompts/creative_write.md). Real output is JSON with these fields."""
    L = cx.L
    meaning, explain, ex_src, ex_th = L.GLOSSARY.get(phrase, ("(ความหมาย)", "คำอธิบายสั้น ๆ", phrase, "ตัวอย่าง"))
    units = L.segment(L.norm(phrase))
    fits = render.text_width(phrase, 150) <= 960
    lines = [phrase] if fits or len(units) < 2 else [L.join(units[: len(units) // 2]), L.join(units[len(units) // 2:])]
    if not shorten and cx.rnd.random() < 0.25:
        explain = explain + " " + explain + " " + explain     # a too-long draft, so B5 has something to catch
    return {"phrase": phrase, "phrase_lines": lines, "reading": L.reading(phrase), "meaning": meaning,
            "explain_lines": [explain], L.EXAMPLE_FIELD: ex_src, "example_th": ex_th,
            "caption": f"{phrase} = {meaning} #เรียน{L.LANG_NAME_TH}"}


def _b5(cx: Ctx, c: dict) -> str:
    """Code gate: shape, length, real rendered width. '' = pass."""
    lo, hi = cx.L.PHRASE_SIZE
    n = cx.L.phrase_size(c["phrase"])
    if not lo <= n <= hi:
        return f"วลีต้องยาว {lo}–{hi} {cx.L.PHRASE_UNIT_TH} (ได้ {n})"
    if cx.L.norm(cx.L.join(c["phrase_lines"])) != cx.L.norm(c["phrase"]):
        return "phrase_lines ไม่ตรงกับวลี"
    try:
        render.layout(c, cx.p.layout)
    except render.TextTooWide as e:
        return str(e)
    return ""


def job_phrases(cx: Ctx) -> None:
    db, L = cx.db, cx.L
    db.say("creative", "working", "B1 ขุดวลีที่พูดซ้ำในคลัง")
    mined = _mine(cx)
    cx.beat()
    done = {r["phrase"] for r in db.q("SELECT phrase FROM phrases")}
    pool = [(p, n) for p, n in mined if p not in done and n >= cx.p.get("MIN_LIBRARY_SCENES")]   # B2
    picked = cx.ai.call("creative", "B1 pick", "pick teachable phrases:\n" + "\n".join(p for p, _ in pool[:200]),
                        lambda: [p for p, _ in pool if p in L.GLOSSARY][: cx.p.get("PHRASES_PER_RUN")])
    db.say("creative", "working", f"B3 เลือก {len(picked)} วลี", phrase=", ".join(picked[:3]))
    for p in picked:
        db.ex("INSERT OR IGNORE INTO phrases(phrase,status,scene_count,created_at,updated_at) VALUES(?,?,?,?,?)",
              (p, "proposed", dict(pool)[p], ts(), ts()))
    for row in db.q("SELECT * FROM phrases WHERE status IN ('proposed','draft') ORDER BY id"):
        pid, phrase = row["id"], row["phrase"]
        content, reason = None, ""
        for round_ in range(1, cx.p.get("MAX_REWORK_ROUNDS") + 1):
            db.say("creative", "working", f"B4 เขียนบท (รอบ {round_})", phrase=phrase)
            content = cx.ai.call("creative", "B4 write", f"write content for {phrase} {reason}",
                                 lambda: _write_content(cx, phrase, shorten=round_ > 1))
            db.ex("UPDATE phrases SET status='draft',content_json=?,content_rounds=?,updated_at=? WHERE id=?",
                  (json.dumps(content, ensure_ascii=False), round_, ts(), pid))
            cx.beat(0.5)
            reason = _b5(cx, content)
            if not db.gate("B5", not reason, reason, phrase_id=pid):
                db.rework("creative", "creative", "B5", reason, round_, phrase_id=pid)
                continue
            db.handoff("creative", "editor", "scroll", f"ส่งบท '{phrase}' ให้บรรณาธิการ")
            db.say("editor", "working", "B6 ตรวจความถูกต้องของเนื้อหา", phrase=phrase)
            verdict = cx.ai.call("editor", "B6 review", json.dumps(content, ensure_ascii=False),
                                 lambda: {"ok": cx.rnd.random() > 0.15, "why": "ตัวอย่างไม่เป็นธรรมชาติ"})
            cx.beat(0.5)
            if db.gate("B6", verdict["ok"], "" if verdict["ok"] else verdict["why"], phrase_id=pid):
                db.ex("UPDATE phrases SET status='queued',updated_at=? WHERE id=?", (ts(), pid))
                db.handoff("editor", "editing", "scroll", f"'{phrase}' เข้าคิวผลิต")
                db.say("editor", "idle", "รอบทถัดไป")
                break
            reason = verdict["why"]
            db.rework("editor", "creative", "B6", reason, round_, phrase_id=pid)
        else:
            db.ex("UPDATE phrases SET status='failed',fail_reason=?,updated_at=? WHERE id=?", (reason, ts(), pid))
            db.event("creative", "fail", f"'{phrase}' แก้ครบ 3 รอบยังไม่ผ่าน", level="warn")
    db.say("creative", "idle", "เขียนบทรอบนี้เสร็จ")


# ---------------------------------------------------------------- C produce
def job_produce(cx: Ctx, limit: int = 3) -> None:
    db, p = cx.db, cx.p
    # a previous run that died mid-clip (crash, cancel, budget) leaves 'producing' → put it back in the queue
    db.ex("UPDATE clips SET status='rejected' WHERE status='building'")
    db.ex("UPDATE phrases SET status='queued' WHERE status='producing'")
    for _ in range(limit):
        row = db.q1("SELECT * FROM phrases WHERE status='queued' ORDER BY id LIMIT 1")
        if not row:
            db.say("editing", "idle", "ไม่มีวลีในคิว")
            return
        try:
            _produce_one(cx, row)
        except BaseException:
            db.ex("UPDATE phrases SET status='queued' WHERE id=? AND status='producing'", (row["id"],))
            db.ex("UPDATE clips SET status='rejected' WHERE phrase_id=? AND status='building'", (row["id"],))
            raise
    db.say("editing", "idle", "ผลิตรอบนี้เสร็จ")


def _produce_one(cx: Ctx, row: dict) -> None:
    db, p = cx.db, cx.p
    pid, phrase = row["id"], row["phrase"]
    content = json.loads(row["content_json"])
    db.ex("UPDATE phrases SET status='producing' WHERE id=?", (pid,))
    clip_id = db.ex("INSERT INTO clips(phrase_id,status,created_at) VALUES(?,?,?)", (pid, "building", ts()))
    db.say("editing", "working", "C1 หาฉากในคลัง", phrase=phrase)
    candidates = find_scenes(cx, phrase)
    cx.rnd.shuffle(candidates)
    chosen: list[dict] = []
    for sc in candidates:
        if len(chosen) >= p.get("MAX_SCENES"):
            break
        sid = db.ex("INSERT INTO scenes(phrase_id,clip_id,video_id,start,end,status,created_at) VALUES(?,?,?,?,?,?,?)",
                    (pid, clip_id, sc["video_id"], sc["start"], sc["end"], "candidate", ts()))
        checks = [("C2", cx.rnd.random() > 0.08, "จอดำเกิน 30%"),
                  ("C3", cx.rnd.random() > 0.12, "Whisper ไม่ได้ยินวลี")]
        if checks[1][1]:
            with shared_lock(cx.shared / "gpu.lock",
                             on_wait=lambda: db.say("editing", "waiting", "รอคิว GPU", phrase=phrase)):
                cx.beat(0.2)                                     # Whisper runs here, under the GPU lock
        failed = next(((g, why) for g, ok, why in checks if not db.gate(g, ok, "" if ok else why, pid, clip_id)), None)
        if failed:
            db.ex("UPDATE scenes SET status='rejected',reason=? WHERE id=?", (failed[1], sid))
            continue
        db.say("inspector", "working", "C4 ดูภาพฉาก", phrase=phrase)
        look = cx.ai.call("inspector", "C4 look", f"frames of {sc['video_id']}", lambda: cx.rnd.random() > 0.1)
        if not db.gate("C4", look, "" if look else "ภาพไม่เหมาะ (ข้อความบนจอ)", pid, clip_id):
            db.ex("UPDATE scenes SET status='rejected',reason='C4' WHERE id=?", (sid,))
            continue
        pad = max(0.0, (p.get("SCENE_SEC") - (sc["end"] - sc["start"])) / 2)
        sc = {**sc, "start": max(0, sc["start"] - pad), "end": sc["end"] + pad}
        db.ex("UPDATE scenes SET status='used',start=?,end=? WHERE id=?", (sc["start"], sc["end"], sid))
        chosen.append(sc)
        cx.beat(0.3)
    db.say("inspector", "idle", "ว่าง")
    dur = sum(s["end"] - s["start"] for s in chosen)
    if not db.gate("C5", len(chosen) >= p.get("MIN_SCENES") and dur >= p.get("MIN_CLIP_SEC"),
                   f"ฉากผ่านด่านไม่พอ ({len(chosen)} ฉาก {dur:.1f} วิ)", pid, clip_id):
        db.ex("UPDATE clips SET status='rejected' WHERE id=?", (clip_id,))
        db.ex("UPDATE phrases SET status='failed',fail_reason='ฉากไม่พอ',updated_at=? WHERE id=?", (ts(), pid))
        db.event("editing", "fail", f"'{phrase}' ฉากไม่พอ → วลีถัดไป", level="warn")
        return
    db.say("editing", "working", f"C5 ประกอบ {len(chosen)} ฉาก ({dur:.1f} วิ)", phrase=phrase)
    with shared_lock(cx.shared / "gpu.lock", on_wait=lambda: db.say("editing", "waiting", "รอคิว GPU (NVENC)")):
        svg = render.svg(content, p.layout, chosen, p.color)
        cx.beat()
    stock = p.data_dir / "stock"
    stock.mkdir(parents=True, exist_ok=True)
    out = stock / f"clip_{clip_id:04d}.svg"
    out.write_text(svg, encoding="utf-8")
    (stock / f"clip_{clip_id:04d}.json").write_text(json.dumps(content, ensure_ascii=False, indent=1), "utf-8")
    db.gate("C6", True, "", pid, clip_id)
    db.ex("UPDATE clips SET status='stock',path=?,duration=? WHERE id=?", (str(out), dur, clip_id))
    db.ex("UPDATE phrases SET status='done',updated_at=? WHERE id=?", (ts(), pid))
    for s in chosen:
        db.ex("UPDATE videos SET last_used_at=? WHERE id=?", (ts(), s["video_id"]))
    db.handoff("editing", "courier", "can", f"คลิป #{clip_id} '{phrase}' เข้าสต็อก")


# ---------------------------------------------------------------- D publish / E insights
def page_guard(cx: Ctx) -> bool:
    """Before every post: the token must belong to the expected page (wrong-page protection)."""
    pg = cx.p.toml.get("publish", {})
    return bool(pg.get("page_id")) and pg.get("page_id") == pg.get("token_page_id")


def job_publish(cx: Ctx, slot: str = "manual") -> None:
    db = cx.db
    if not db.flag("posting_enabled") or db.flag("paused"):
        db.event("courier", "info", "ข้ามรอบโพสต์: ปิดการโพสต์อยู่")
        return
    if not page_guard(cx):
        db.set_flag("posting_enabled", False)
        db.say("courier", "error", "token ไม่ใช่เพจที่ตั้งไว้ → ปิดการโพสต์", level="error")
        return
    clip = db.q1("SELECT c.*, ph.phrase FROM clips c JOIN phrases ph ON ph.id=c.phrase_id "
                 "WHERE c.status='stock' ORDER BY c.id LIMIT 1")
    if not clip:
        db.event("courier", "warn", "สต็อกว่าง ข้ามรอบ (ห้ามโพสต์ของที่ไม่ผ่านด่าน)", level="warn")
        return
    db.say("courier", "working", f"โพสต์คลิป #{clip['id']} (เพจจำลอง)", phrase=clip["phrase"])
    cx.beat()
    db.ex("INSERT INTO posts(clip_id,page_video_id,slot,posted_at,status) VALUES(?,?,?,?,?)",
          (clip["id"], f"mock-{clip['id']}", slot, ts(), "posted"))
    db.ex("UPDATE clips SET status='posted' WHERE id=?", (clip["id"],))
    db.say("courier", "idle", f"โพสต์ '{clip['phrase']}' แล้ว")


def job_insights(cx: Ctx) -> None:
    for post in cx.db.q("SELECT id FROM posts WHERE status='posted'"):
        cx.db.ex("DELETE FROM insights WHERE post_id=?", (post["id"],))     # latest snapshot per post
        plays = cx.rnd.randint(800, 25000)
        cx.db.ex("INSERT INTO insights VALUES(?,?,?,?,?,?)",
                 (post["id"], ts(), plays, int(plays * 0.7), plays // 40, plays // 300))
    cx.db.say("courier", "idle", "เก็บสถิติแล้ว")


# ---------------------------------------------------------------- runner (= core.run)
def run_job(cx: Ctx, job: str, **kw) -> int:
    db, dept = cx.db, JOBS[job]
    if db.flag("paused") or db.flag(f"stopped_{dept}"):
        db.event(dept, "info", f"ข้ามงาน {job}: ระบบ/แผนกหยุดอยู่")
        return 0
    lock = FileLock(cx.p.data_dir / "locks" / f"{job}.lock")
    if not lock.acquire():
        db.event(dept, "info", f"ข้ามงาน {job}: รอบก่อนยังรันอยู่")
        return 0
    run_id = db.job_start(job, dept)
    try:
        globals()[f"job_{job}"](cx, **kw)
        db.job_end(run_id, dept, True)
        return 0
    except BudgetExceeded as e:
        db.say(dept, "waiting", f"งบ token หมด: {e}", level="warn")
        db.job_end(run_id, dept, True)
        return 0
    except Exception as e:                                  # noqa: BLE001
        db.say(dept, "error", f"{job} ล้มเหลว: {e}", level="error")
        db.job_end(run_id, dept, False, repr(e))
        return 1
    finally:
        lock.release()
