"""Per-stage timing (in-process, local only, no telemetry).

One process-wide profiler: engine code records a stage with ``with PROFILER.stage("name")``
or ``PROFILER.add("name", ms)``. Tools and the Video Lab read ``PROFILER.report()``.
Recording costs ~1 µs per call; it can be switched off with ``PROFILER.enabled = False``.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager

import numpy as np


class Profiler:
    def __init__(self) -> None:
        self.enabled = True
        self._lock = threading.Lock()
        self._samples = defaultdict(lambda: deque(maxlen=4096))
        self._totals = defaultdict(float)
        self._counts = defaultdict(int)

    def add(self, name: str, ms: float) -> None:
        if self.enabled:
            with self._lock:
                self._samples[name].append(float(ms))
                self._totals[name] += ms
                self._counts[name] += 1

    @contextmanager
    def stage(self, name: str):
        if not self.enabled:
            yield
            return
        t = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, (time.perf_counter() - t) * 1000)

    def reset(self) -> None:
        with self._lock:
            self._samples.clear()
            self._counts.clear()
            self._totals.clear()

    def report(self) -> dict[str, dict]:
        """Stage -> n, total, mean, p50, p95, p99, max (milliseconds), sorted by total."""
        with self._lock:
            counts, totals = self._counts.copy(), self._totals.copy()
            items = {k: list(v) for k, v in self._samples.items()}
        out = {}
        for k, v in items.items():
            a = np.asarray(v)
            out[k] = {"n": counts[k], "total": round(totals[k], 1), "mean": round(totals[k]/counts[k], 2),
                      "p50": round(float(np.percentile(a, 50)), 2), "p95": round(float(np.percentile(a, 95)), 2),
                      "p99": round(float(np.percentile(a, 99)), 2), "max": round(float(a.max()), 2)}
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["total"]))


PROFILER = Profiler()
