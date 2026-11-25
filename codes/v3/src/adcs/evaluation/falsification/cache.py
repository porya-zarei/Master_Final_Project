"""Deterministic episode caching and atomic searcher checkpointing for V3-P7."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from adcs.utils.seeding import sha256_canonical


def make_cache_key(
    *,
    fault_sample_id: str,
    arm_id: str,
    policy_hash: str,
    config_hash: str,
) -> str:
    """Return canonical SHA-256 key uniquely identifying one deterministic episode evaluation."""
    return sha256_canonical(
        {
            "fault_sample_id": str(fault_sample_id),
            "arm_id": str(arm_id),
            "policy_hash": str(policy_hash),
            "config_hash": str(config_hash),
        }
    )


class FalsificationCache:
    """Append-only JSONL cache indexed by `(fault_sample_id, arm_id, policy_hash, config_hash)`."""

    def __init__(self, cache_path: str | Path) -> None:
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._store: dict[str, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.cache_path.exists():
            return
        with self.cache_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    # Gracefully ignore a truncated trailing line from an interrupted process
                    continue
                key = obj.get("cache_key")
                payload = obj.get("record")
                if isinstance(key, str) and isinstance(payload, dict):
                    self._store[key] = payload

    @property
    def size(self) -> int:
        return len(self._store)

    def contains(self, cache_key: str) -> bool:
        return cache_key in self._store

    def get(self, cache_key: str, *, count_stat: bool = True) -> dict[str, Any] | None:
        val = self._store.get(cache_key)
        if count_stat:
            if val is not None:
                self.hits += 1
            else:
                self.misses += 1
        return None if val is None else dict(val)

    def put_many(self, items: list[tuple[str, dict[str, Any]]]) -> None:
        new_lines: list[str] = []
        for cache_key, record in items:
            if cache_key in self._store:
                continue
            self._store[cache_key] = dict(record)
            new_lines.append(
                json.dumps(
                    {"cache_key": cache_key, "record": record},
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
        if new_lines:
            with self.cache_path.open("a", encoding="utf-8") as fh:
                fh.write("\n".join(new_lines) + "\n")
                fh.flush()

    def put(self, cache_key: str, record: dict[str, Any]) -> None:
        self.put_many([(cache_key, record)])


def save_checkpoint_atomic(path: str | Path, state: dict[str, Any]) -> None:
    """Persist JSON checkpoint safely via temporary file + atomic rename."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, target)


def load_checkpoint(path: str | Path) -> dict[str, Any] | None:
    """Load JSON checkpoint if present, returning `None` otherwise."""
    target = Path(path)
    if not target.exists():
        return None
    obj = json.loads(target.read_text(encoding="utf-8"))
    return dict(obj) if isinstance(obj, dict) else None
