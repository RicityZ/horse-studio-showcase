"""AI gateway. In the real system this shells out to the Claude CLI with a per-department prompt
(`prompts/<name>.md`) and model size. Here a deterministic MockAI answers instead, but the
bookkeeping is the real design:

- every call is logged in the product's `ai_calls` AND in the hub-wide `shared/token_ledger.db`
- each product has its own daily budget ([budget] daily_tokens); lane 'express' is billed apart
- `shared/quota.json` = account-wide stop: once one product hits the quota, every product stops calling AI
"""
from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime
from pathlib import Path

from .db import Db, ts

MODELS = {"creative": "big", "editor": "small", "inspector": "small", "editing": "small",
          "library": "small", "courier": "small"}


class BudgetExceeded(RuntimeError):
    pass


class Gateway:
    def __init__(self, db: Db, product_id: str, daily_tokens: int, shared: Path, seed: int = 7):
        self.db, self.product_id, self.daily_tokens, self.shared = db, product_id, daily_tokens, Path(shared)
        self.rnd = random.Random(seed)

    def _ledger(self, agent: str, lane: str, model: str, tin: int, tout: int) -> None:
        self.shared.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.shared / "token_ledger.db", timeout=10)
        c.execute("CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, product TEXT,"
                  " agent TEXT, lane TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER)")
        c.execute("INSERT INTO calls(ts,product,agent,lane,model,input_tokens,output_tokens) VALUES(?,?,?,?,?,?,?)",
                  (ts(), self.product_id, agent, lane, model, tin, tout))
        c.commit()
        c.close()

    def used_today(self, lane: str = "regular") -> int:
        return self.db.val("SELECT SUM(input_tokens+output_tokens) FROM ai_calls WHERE ts LIKE ? AND lane=?",
                           (datetime.now().strftime("%Y-%m-%d") + "%", lane), 0)

    def quota_blocked(self) -> bool:
        p = self.shared / "quota.json"
        if not p.exists():
            return False
        until = json.loads(p.read_text(encoding="utf-8")).get("until", "")
        return until > ts()

    def call(self, agent: str, purpose: str, prompt: str, answer, lane: str = "regular"):
        """`answer` is the mock: a function returning the 'model output'. Real code parses JSON from Claude."""
        if self.quota_blocked():
            raise BudgetExceeded("Claude quota exhausted (shared/quota.json)")
        tin = max(50, len(prompt) // 4)
        if lane == "regular" and self.used_today() + tin > self.daily_tokens:
            raise BudgetExceeded(f"daily budget {self.daily_tokens:,} tokens reached")
        out = answer()
        tout = max(20, len(json.dumps(out, ensure_ascii=False)) // 4)
        model = MODELS.get(agent, "small")
        self.db.ex("INSERT INTO ai_calls(ts,agent,lane,model,input_tokens,output_tokens,ok,purpose) "
                   "VALUES(?,?,?,?,?,?,1,?)", (ts(), agent, lane, model, tin, tout, purpose))
        try:
            self._ledger(agent, lane, model, tin, tout)
        except sqlite3.Error:
            pass                                   # ledger failure must never break the job
        return out
