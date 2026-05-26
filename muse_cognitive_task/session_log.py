"""
session_log.py — Accumulates per-trial data across all phases and writes to JSON.

Phases append rows via log.add(); main.py calls log.save() at session end.
"""

import json
from typing import Any


class SessionLog:
    def __init__(self):
        self._rows: list[dict[str, Any]] = []

    def add(self, row: dict[str, Any]) -> None:
        """Append a trial record.  Any dict shape is accepted."""
        self._rows.append(row)

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self._rows, f, indent=2)
        print(f"[session_log] {len(self._rows)} trial(s) saved to {path}")
