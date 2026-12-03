"""One SQLite file per product (WAL). Same table names and status words as the real system,
trimmed to what the demo pipeline uses. Every write that matters also becomes an `events` row,
which is what the dashboard (and the real Discord bot / SSE stream) read.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

DEPTS = ["library", "creative", "editor", "editing", "inspector", "courier"]
DEPT_TH = {"library": "คลังฉาก", "creative": "ครีเอทีฟ", "editor": "บรรณาธิการ",
           "editing": "ตัดต่อ", "inspector": "ผู้ตรวจฉาก", "courier": "ส่งของ"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY, channel TEXT, title TEXT, duration REAL, source TEXT NOT NULL DEFAULT 'seed',
  fetched_at TEXT, last_used_at TEXT, blacklisted INTEGER NOT NULL DEFAULT 0,
  has_subs INTEGER NOT NULL DEFAULT 0, sub_tries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT, start REAL, end REAL, text TEXT);
CREATE TABLE IF NOT EXISTS words(
  video_id TEXT, idx INTEGER, word TEXT, start REAL, end REAL, PRIMARY KEY(video_id, idx)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_words_word ON words(word);
CREATE TABLE IF NOT EXISTS phrases(
  id INTEGER PRIMARY KEY AUTOINCREMENT, phrase TEXT NOT NULL UNIQUE, content_json TEXT,
  status TEXT NOT NULL DEFAULT 'proposed', lane TEXT NOT NULL DEFAULT 'regular', level TEXT,
  scene_count INTEGER DEFAULT 0, fail_reason TEXT, content_rounds INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS scenes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, phrase_id INTEGER, clip_id INTEGER, video_id TEXT,
  start REAL, end REAL, status TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS clips(
  id INTEGER PRIMARY KEY AUTOINCREMENT, phrase_id INTEGER, path TEXT, duration REAL,
  lane TEXT NOT NULL DEFAULT 'regular', status TEXT NOT NULL DEFAULT 'building',
  rework_count INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS reworks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, clip_id INTEGER, phrase_id INTEGER, round INTEGER,
  failed_gate TEXT, sent_to TEXT, reason TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS gate_results(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, gate TEXT, passed INTEGER, reason TEXT,
  phrase_id INTEGER, clip_id INTEGER);
CREATE TABLE IF NOT EXISTS posts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, clip_id INTEGER, page_video_id TEXT, slot TEXT,
  posted_at TEXT, status TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS insights(
  post_id INTEGER, fetched_at TEXT, plays INTEGER, reach INTEGER, likes INTEGER, shares INTEGER);
CREATE TABLE IF NOT EXISTS ai_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, agent TEXT, lane TEXT, model TEXT,
  input_tokens INTEGER, output_tokens INTEGER, ok INTEGER, purpose TEXT);
CREATE TABLE IF NOT EXISTS dept_status(
  dept TEXT PRIMARY KEY, state TEXT, message TEXT, phrase TEXT, updated_at TEXT,
  fails INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, dept TEXT, level TEXT, kind TEXT,
  message TEXT, data_json TEXT);
CREATE TABLE IF NOT EXISTS control(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS job_runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT, dept TEXT, started_at TEXT, ended_at TEXT,
  ok INTEGER, error TEXT);
"""

FAIL_STOP_COUNT = 3


def ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Db:
    """Thread-local connections to one product's database."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.init()

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.isolation_level = None
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.c = c
        return c

    def init(self) -> None:
        c = self.conn()
        c.executescript(SCHEMA)
        for k, v in {"paused": "0", "posting_enabled": "1"}.items():
            c.execute("INSERT OR IGNORE INTO control VALUES(?,?)", (k, v))
        for d in DEPTS:
            c.execute("INSERT OR IGNORE INTO dept_status(dept,state,message,updated_at) VALUES(?,?,?,?)",
                      (d, "idle", "พร้อมทำงาน", ts()))

    # ---- query helpers
    def q(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.conn().execute(sql, tuple(args)).fetchall()]

    def q1(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        r = self.conn().execute(sql, tuple(args)).fetchone()
        return dict(r) if r else None

    def val(self, sql: str, args: Iterable[Any] = (), default: Any = None) -> Any:
        r = self.conn().execute(sql, tuple(args)).fetchone()
        return default if r is None or r[0] is None else r[0]

    def ex(self, sql: str, args: Iterable[Any] = ()) -> int:
        cur = self.conn().execute(sql, tuple(args))
        return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount

    def executemany(self, sql: str, rows: list[tuple]) -> None:
        c = self.conn()
        c.execute("BEGIN")
        c.executemany(sql, rows)
        c.execute("COMMIT")

    # ---- switches
    def flag(self, key: str) -> bool:
        return self.val("SELECT value FROM control WHERE key=?", (key,), "0") == "1"

    def set_flag(self, key: str, on: bool) -> None:
        self.ex("INSERT INTO control VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, "1" if on else "0"))

    # ---- events: the system's single activity log
    def event(self, dept: str, kind: str, message: str, level: str = "info", **data: Any) -> int:
        return self.ex("INSERT INTO events(ts,dept,level,kind,message,data_json) VALUES(?,?,?,?,?,?)",
                       (ts(), dept, level, kind, message, json.dumps(data, ensure_ascii=False) if data else None))

    def say(self, dept: str, state: str, message: str, phrase: str | None = None, level: str = "info") -> None:
        """Current state of a department (one row per department) + a status event."""
        self.ex("UPDATE dept_status SET state=?,message=?,phrase=?,updated_at=? WHERE dept=?",
                (state, message, phrase, ts(), dept))
        self.event(dept, "status", message, level=level, state=state, phrase=phrase)

    def handoff(self, src: str, dst: str, item: str, message: str) -> None:
        self.event(src, "handoff", message, src=src, dst=dst, item=item)

    def gate(self, name: str, passed: bool, reason: str = "", phrase_id: int | None = None,
             clip_id: int | None = None) -> bool:
        self.ex("INSERT INTO gate_results(ts,gate,passed,reason,phrase_id,clip_id) VALUES(?,?,?,?,?,?)",
                (ts(), name, int(passed), reason, phrase_id, clip_id))
        return passed

    def rework(self, src: str, dst: str, gate: str, reason: str, round_: int,
               phrase_id: int | None = None, clip_id: int | None = None) -> None:
        self.ex("INSERT INTO reworks(clip_id,phrase_id,round,failed_gate,sent_to,reason,ts) VALUES(?,?,?,?,?,?,?)",
                (clip_id, phrase_id, round_, gate, dst, reason, ts()))
        self.event(src, "rework", f"ด่าน {gate} ไม่ผ่าน → ส่งกลับ{DEPT_TH[dst]} ({reason})", level="warn",
                   src=src, dst=dst, gate=gate, round=round_)

    # ---- job bookkeeping: N consecutive failures stop the department
    def job_start(self, job: str, dept: str) -> int:
        return self.ex("INSERT INTO job_runs(job,dept,started_at) VALUES(?,?,?)", (job, dept, ts()))

    def job_end(self, run_id: int, dept: str, ok: bool, error: str = "") -> None:
        self.ex("UPDATE job_runs SET ended_at=?,ok=?,error=? WHERE id=?", (ts(), int(ok), error[:500], run_id))
        if ok:
            self.ex("UPDATE dept_status SET fails=0 WHERE dept=?", (dept,))
            return
        self.ex("UPDATE dept_status SET fails=fails+1 WHERE dept=?", (dept,))
        if self.val("SELECT fails FROM dept_status WHERE dept=?", (dept,), 0) >= FAIL_STOP_COUNT:
            self.set_flag(f"stopped_{dept}", True)
            self.say(dept, "stopped", f"หยุดแผนก: ล้มเหลวติดกัน {FAIL_STOP_COUNT} รอบ", level="error")
