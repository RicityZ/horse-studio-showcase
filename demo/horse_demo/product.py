"""Product contract: core knows a language ONLY through a product folder.

    <product>/product.toml   identity, schedule, budget, [overrides]
    <product>/lang.py        tokeniser + phrase rules for the source language
    <product>/layout.toml    where each text row goes on the 1080x1920 card
    <product>/sources/       seed corpus for the (fake) source adapter
    <product>/data/          runtime state (gitignored): studio.db, stock/, posted/

Config precedence (later wins): core DEFAULTS → product.toml [overrides] → data/settings.json
"""
from __future__ import annotations

import importlib.util
import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

CORE_VERSION = (1, 1)

DEFAULTS = {
    "MIN_SCENES": 3, "MAX_SCENES": 5, "MIN_CLIP_SEC": 8.0, "SCENE_SEC": 2.7,
    "MAX_REWORK_ROUNDS": 3, "MIN_LIBRARY_SCENES": 3, "PHRASES_PER_RUN": 6, "MIN_STOCK": 2,
}

LANG_REQUIRED = ("CODE", "LANG_NAME_TH", "PHRASE_SIZE", "EXAMPLE_FIELD", "LIMITS",
                 "norm", "join", "segment", "phrase_size", "worth_showing", "GLOSSARY")
# legacy keys that have a structured home: having them in [overrides] is an error (one place per setting)
STRUCTURED = {"POST_SLOTS": "post_slots", "DAILY_TOKEN_BUDGET": "[budget]", "WEB_PORT": "port"}


class ContractError(ValueError):
    pass


@dataclass
class Product:
    path: Path
    toml: dict
    lang: ModuleType
    layout: dict
    settings: dict = field(default_factory=dict)

    id = property(lambda s: s.toml["id"])
    name = property(lambda s: s.toml.get("name", s.toml["id"]))
    color = property(lambda s: s.toml.get("color", "#e8c27a"))
    post_slots = property(lambda s: list(s.toml.get("post_slots", ["06:00", "12:00", "18:00"])))
    daily_tokens = property(lambda s: int(s.toml.get("budget", {}).get("daily_tokens", 9000)))
    data_dir = property(lambda s: s.path / "data")

    def get(self, key: str):
        return self.settings[key]


def _check_version(spec: str) -> None:
    # tiny ">=1.0,<2.0" checker — enough for the demo
    for part in spec.split(","):
        part = part.strip()
        op, ver = (part[:2], part[2:]) if part[:2] in (">=", "<=") else (part[:1], part[1:])
        v = tuple(int(x) for x in ver.split("."))
        ok = {">=": CORE_VERSION >= v, "<=": CORE_VERSION <= v, "<": CORE_VERSION < v, ">": CORE_VERSION > v}[op]
        if not ok:
            raise ContractError(f"product wants core {spec}, this core is {CORE_VERSION}")


def _load_lang(path: Path, pid: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"horse_lang_{pid.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)          # unique name: two products never clash
    spec.loader.exec_module(mod)                         # type: ignore[union-attr]
    missing = [n for n in LANG_REQUIRED if not hasattr(mod, n)]
    if missing:
        raise ContractError(f"{path}: lang.py is missing {missing}")
    return mod


def load(folder: str | Path) -> Product:
    folder = Path(folder).resolve()                      # identity = absolute folder path
    toml = tomllib.loads((folder / "product.toml").read_text(encoding="utf-8"))
    for k in ("id", "lang", "core_version"):
        if k not in toml:
            raise ContractError(f"product.toml needs '{k}'")
    _check_version(toml["core_version"])
    overrides = toml.get("overrides", {})
    bad = [k for k in overrides if k in STRUCTURED]
    if bad:
        raise ContractError(f"[overrides] {bad} belong in {[STRUCTURED[k] for k in bad]}")
    lang = _load_lang(folder / "lang.py", toml["id"])
    layout = tomllib.loads((folder / "layout.toml").read_text(encoding="utf-8"))

    settings = dict(DEFAULTS)
    settings.update({k: type(DEFAULTS.get(k, v))(v) for k, v in overrides.items()})
    owner = folder / "data" / "settings.json"
    if owner.exists():
        settings.update(json.loads(owner.read_text(encoding="utf-8")))
    return Product(folder, toml, lang, layout, settings)
