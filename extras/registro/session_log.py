"""Registro local independiente del reloj de pared del juego."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from uuid import uuid4


def _json_default(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"No serializable: {type(value).__name__}")


class SessionLog:
    def __init__(self, root: str | Path, settings):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = root / f"session_{stamp}_{uuid4().hex[:8]}.jsonl"
        self._file = self.path.open("x", encoding="utf-8")
        self.write("session_start", settings=settings, schema_version=1)

    def write(self, kind: str, **data):
        if self._file.closed:
            return
        row = {"kind": kind, "timestamp": time.monotonic(), **data}
        self._file.write(json.dumps(row, ensure_ascii=False, default=_json_default) + "\n")
        self._file.flush()

    def close(self):
        if not self._file.closed:
            self.write("session_end")
            self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()
