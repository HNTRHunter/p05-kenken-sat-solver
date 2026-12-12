"""Shared wall-clock and memory accounting for the solvers."""

from __future__ import annotations

from contextlib import contextmanager
import math
from threading import Lock, TIMEOUT_MAX
import time
import tracemalloc
from typing import Iterator, Optional

from .models import SolverStats

_MEMORY_TRACE_LOCK = Lock()


def solver_deadline(t_start: float, timeout: float) -> Optional[float]:
    if not math.isfinite(timeout):
        raise ValueError("Timeout phải là số hữu hạn.")
    return t_start + timeout if timeout > 0 else None


@contextmanager
def measure_solver(
    stats: SolverStats, t_start: float, deadline: Optional[float]
) -> Iterator[None]:
    """Serialize access to process-wide tracemalloc and always release the lock."""
    try:
        if deadline is None:
            acquired = _MEMORY_TRACE_LOCK.acquire()
        else:
            remaining = deadline - time.perf_counter()
            acquired = remaining > 0 and _MEMORY_TRACE_LOCK.acquire(
                timeout=min(remaining, TIMEOUT_MAX)
            )
        if not acquired:
            raise TimeoutError("Quá thời gian chờ lượt giải.")

        try:
            owns_trace = not tracemalloc.is_tracing()
            try:
                if owns_trace:
                    tracemalloc.start()
                yield
            finally:
                if tracemalloc.is_tracing():
                    try:
                        _, peak = tracemalloc.get_traced_memory()
                        stats.peak_ram_kb = round(peak / 1024.0, 2)
                    finally:
                        if owns_trace:
                            tracemalloc.stop()
        finally:
            _MEMORY_TRACE_LOCK.release()
    finally:
        stats.time_ms = round((time.perf_counter() - t_start) * 1000.0, 3)
