"""Card layout + render.

Real system: ffmpeg composes the chosen scenes inside the video box, burns the text rows in with an
ASS subtitle file (fonts measured with their own metrics) and encodes with NVENC under the GPU lock.
Demo: the same layout.toml rows drive an SVG poster of the clip, and the same width check is
what gate B5 uses ("text too wide" goes back to the creative department).
"""
from __future__ import annotations

import html
import re
import unicodedata


class TextTooWide(ValueError):
    def __init__(self, field: str, width: int, limit: int):
        super().__init__(f"{field} กว้าง {width}px เกิน {limit}px")
        self.field = field


def text_width(text: str, size: int) -> int:
    """Rough metric: wide (CJK) glyphs = 1 em, Thai combining marks = 0, others ~0.55 em."""
    w = 0.0
    for ch in text:
        if unicodedata.combining(ch) or unicodedata.category(ch) == "Mn":
            continue
        w += 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.55
    return int(w * size)


def _value(content: dict, field: str) -> list[str]:
    m = re.fullmatch(r"(\w+)\[(\d+)\]", field)
    if m:
        v = content.get(m.group(1)) or []
        i = int(m.group(2))
        return [v[i]] if i < len(v) else []
    v = content.get(field, "")
    return [x for x in v if x] if isinstance(v, list) else ([v] if v else [])


def layout(content: dict, spec: dict) -> list[tuple[str, int, int]]:
    """→ [(text, size, y)] ; raises TextTooWide."""
    limit = int(spec["canvas"].get("max_w", 960))
    n_lines = len(content.get("phrase_lines") or [1])
    rows = []
    for r in spec.get("row", []):
        if "when_lines" in r and r["when_lines"] != n_lines:
            continue
        texts = _value(content, r["field"])
        ys = r["y"] if isinstance(r["y"], list) else [r["y"] + i * int(r["size"] * 1.25) for i in range(len(texts))]
        for t, y in zip(texts, ys):
            if r.get("wrap") == "()":
                t = f"({t})"
            w = text_width(t, r["size"])
            if w > limit:
                raise TextTooWide(r["field"].split("[")[0], w, limit)
            rows.append((t, int(r["size"]), int(y)))
    return rows


def svg(content: dict, spec: dict, scenes: list[dict], color: str) -> str:
    c = spec["canvas"]
    W, H = c.get("width", 1080), c.get("height", 1920)
    bx, by, bw, bh = c["box_x"], c["box_y"], c["box_w"], c["box_h"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Itim, Tahoma, '
           f"'Noto Sans SC', sans-serif\">",
           '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
           '<stop offset="0" stop-color="#1f2a44"/><stop offset="1" stop-color="#3b2f4a"/></linearGradient></defs>',
           f'<rect width="{W}" height="{H}" fill="#fbf6ec"/>',
           f'<rect x="0" y="0" width="{W}" height="18" fill="{color}"/>',
           f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="18" fill="url(#g)"/>']
    n = max(1, len(scenes))
    for i, s in enumerate(scenes):                       # scene strip inside the video box
        x = bx + 24 + i * (bw - 48) / n
        out.append(f'<rect x="{x:.0f}" y="{by + bh - 120}" width="{(bw - 48) / n - 10:.0f}" height="90" rx="8" '
                   f'fill="#ffffff22" stroke="#ffffff55"/>')
        out.append(f'<text x="{x + 12:.0f}" y="{by + bh - 68}" font-size="26" fill="#fff">'
                   f'{html.escape(s["video_id"])} @{s["start"]:.1f}s</text>')
    out.append(f'<text x="{W / 2}" y="{by + bh / 2}" font-size="44" fill="#ffffffcc" text-anchor="middle">'
               f'▶ {len(scenes)} scenes · {sum(s["end"] - s["start"] for s in scenes):.1f}s</text>')
    for text, size, y in layout(content, spec):
        out.append(f'<text x="{W / 2}" y="{y}" font-size="{size}" fill="#2b2118" text-anchor="middle" '
                   f'dominant-baseline="middle">{html.escape(text)}</text>')
    out.append("</svg>")
    return "\n".join(out)
