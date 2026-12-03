"""Layered local phrase packs for speech bubbles: offline, instant, user-editable."""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

from .. import paths


def _clean_packs(raw: dict) -> dict[str, list[str]]:
    return {
        k: [s for s in v if isinstance(s, str) and s.strip()]
        for k, v in raw.items()
        if not k.startswith("_") and isinstance(v, list)
    }


def _read_json(path: Path | None) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Phrases:
    def __init__(self, packs: dict[str, list[str]], rand=random.random):
        self.packs = _clean_packs(packs)
        self.rand = rand
        self.last: dict[str, str] = {}

    @classmethod
    def load(cls, path: Path | str | None = None, rand=random.random) -> "Phrases":
        if path is None:
            path = paths.bundled_assets_dir() / "default_phrases_en.json"
        return cls(_read_json(Path(path)), rand)

    @classmethod
    def load_layered(
        cls,
        *,
        language: str = "en",
        skin_phrases_path: Path | None = None,
        user_phrases_path: Path | None = None,
        rand=random.random,
    ) -> "Phrases":
        """Merge built-in language defaults -> skin phrases -> user overrides."""
        lang = (language or "en").strip().lower()
        base_file = paths.bundled_assets_dir() / f"default_phrases_{lang}.json"
        if not base_file.exists():
            base_file = paths.bundled_assets_dir() / "default_phrases_en.json"
        merged: dict[str, list[str]] = {}
        for src in (base_file, skin_phrases_path, user_phrases_path or paths.user_phrases_file()):
            if src is None:
                continue
            cleaned = _clean_packs(_read_json(src))
            for k, lines in cleaned.items():
                if lines:
                    merged[k] = lines
        return cls(merged, rand)

    def pick(self, category: str) -> str | None:
        """Return a random line of the category, avoiding immediate repeats."""
        pool = self.packs.get(category) or []
        if not pool:
            return None
        if len(pool) > 1:
            pool = [s for s in pool if s != self.last.get(category)]
        line = pool[math.floor(self.rand() * len(pool))]
        self.last[category] = line
        return line

    def categories(self) -> list[str]:
        return sorted(self.packs.keys())

    def to_dict(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in sorted(self.packs.items())}

    def save(self, path: Path | None = None) -> None:
        target = path or paths.user_phrases_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
