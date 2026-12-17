"""In-process login throttle. Single-process deployment keeps this deterministic."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from time import monotonic


@dataclass
class LoginThrottle:
    max_failures: int = 5
    window_seconds: int = 900
    lock_seconds: int = 300
    _failures: dict[str, list[float]] = field(default_factory=dict)
    _locked_until: dict[str, float] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)

    def retry_after(self, key: str) -> int | None:
        now = monotonic()
        with self._lock:
            locked_until = self._locked_until.get(key)
            if locked_until is not None:
                if locked_until > now:
                    return max(1, int(locked_until - now) + 1)
                self._locked_until.pop(key, None)
                self._failures.pop(key, None)
        return None

    def register_failure(self, key: str) -> None:
        now = monotonic()
        with self._lock:
            cutoff = now - self.window_seconds
            failures = [
                timestamp for timestamp in self._failures.get(key, []) if timestamp > cutoff
            ]
            failures.append(now)
            self._failures[key] = failures
            if len(failures) >= self.max_failures:
                self._locked_until[key] = now + self.lock_seconds

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
