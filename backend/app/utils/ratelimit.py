"""Basit kayan pencere (sliding window) hız sınırlayıcı.

IP başına dakikada en fazla N istek. Tek süreçli dağıtım için bellekte tutulur;
çok süreçli/çok sunuculu kurulumda Redis gibi paylaşımlı bir depo gerekir.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    """Anahtar başına (ör. IP) `limit` istek / `window` saniye."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, float]:
        """İsteğe izin verilip verilmediğini ve gerekirse kaç saniye beklenmesi gerektiğini döndürür."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry_after = self.window - (now - hits[0])
                return False, max(retry_after, 0.0)
            hits.append(now)
            return True, 0.0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
