"""Run state on disk: pause flag, failure streak, one-shot notification keys, and a lock file."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class State:
    path: Path
    paused: str | None = None
    fail_step: str | None = None
    fail_streak: int = 0
    notified: list[str] = field(default_factory=list)
    last_run: str | None = None
    last_status: str | None = None

    @classmethod
    def load(cls, path: Path) -> "State":
        path = Path(path)
        if path.exists():
            data = json.loads(path.read_text() or "{}")
            data.pop("path", None)
            return cls(path=path, **data)
        return cls(path=path)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("path")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(self.path)

    def record_failure(self, step: str) -> int:
        if self.fail_step == step:
            self.fail_streak += 1
        else:
            self.fail_step = step
            self.fail_streak = 1
        return self.fail_streak

    def record_success(self, now: str | None = None) -> None:
        self.fail_step = None
        self.fail_streak = 0
        if now:
            self.last_run = now

    def pause(self, reason: str) -> None:
        self.paused = reason

    def resume(self) -> None:
        self.paused = None
        self.fail_step = None
        self.fail_streak = 0
        self.notified = []

    def should_notify(self, key: str) -> bool:
        if key in self.notified:
            return False
        self.notified.append(key)
        return True


def acquire_lock(path: Path, *, stale_after_s: float = 1800) -> bool:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.exists() and time.time() - path.stat().st_mtime > stale_after_s:
            path.unlink()
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as fh:
        fh.write(str(os.getpid()))
    return True


def release_lock(path: Path) -> None:
    try:
        Path(path).unlink()
    except FileNotFoundError:
        pass
