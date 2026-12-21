import json
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.tools.hashing import stable_hash


class DiskCache:
    def __init__(self, namespace: str = "llm_cache") -> None:
        self.root = Path(get_settings().data_dir) / "cache" / namespace
        self.root.mkdir(parents=True, exist_ok=True)

    def key(self, request: dict) -> str:
        return stable_hash(request)

    def get(self, request: dict):
        path = self.root / f"{self.key(request)}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def set(self, request: dict, response: dict) -> str:
        path = self.root / f"{self.key(request)}.json"
        path.write_text(json.dumps(response, indent=2, sort_keys=True), encoding="utf-8")
        return self.key(request)


def disk_cache_get(key: str) -> str | None:
    root = Path(get_settings().data_dir) / "cache" / "llm_responses"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{key}.txt"
    return path.read_text(encoding="utf-8") if path.exists() else None


def disk_cache_set(key: str, content: str) -> None:
    root = Path(get_settings().data_dir) / "cache" / "llm_responses"
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{key}.txt").write_text(content, encoding="utf-8")


def request_hash(payload: dict[str, Any]) -> str:
    return stable_hash(payload)
