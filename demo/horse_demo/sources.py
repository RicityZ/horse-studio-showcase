"""Source adapters. The real system has `youtube` and `bilibili` modules with this exact surface;
core stores ids as `<PREFIX>_<site id>` and never uses ':' (NTFS alternate data streams).

The demo ships one adapter, `fake`, that builds a synthetic library from the product's
`sources/corpus.txt` — no network, no copyrighted media.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path


@dataclass
class VideoInfo:
    id: str
    duration: float | None
    title: str
    channel: str


@dataclass
class Seg:
    start: float
    end: float
    text: str


class SourceBlocked(RuntimeError):
    """Site refused / rate-limited → the job stops this round (never hammer the site)."""


class FakeAdapter:
    PREFIX = "fake"

    def __init__(self, product_path: Path, seed: int = 11):
        self.lines = [l.strip() for l in (product_path / "sources" / "corpus.txt").read_text(encoding="utf-8")
                      .splitlines() if l.strip() and not l.startswith("#")]
        self.rnd = random.Random(seed)

    def list_channel(self, entry: str, limit: int) -> list[VideoInfo]:
        return [VideoInfo(f"{entry}{i:03d}", self.rnd.uniform(15, 900), f"Episode {i}", entry) for i in range(limit)]

    def fetch_transcripts(self, ids: list[str]) -> dict[str, list[Seg] | str]:
        out: dict[str, list[Seg] | str] = {}
        for vid in ids:
            if self.rnd.random() < 0.08:
                out[vid] = "none"                     # no subtitles → has_subs=0 (or Whisper, if the product says so)
                continue
            t, segs = 0.0, []
            for line in self.rnd.sample(self.lines, k=min(len(self.lines), self.rnd.randint(8, 16))):
                d = 1.2 + len(line) * 0.05
                segs.append(Seg(t, t + d, line))
                t += d + self.rnd.uniform(0.3, 2.0)
            out[vid] = segs
        return out


ADAPTERS = {"fake": FakeAdapter}
