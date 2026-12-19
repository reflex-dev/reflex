"""Scheduling of the cyclic garbage collector around app imports and compiles."""

from __future__ import annotations

import contextlib
import gc
import sys
import threading
from collections.abc import Iterator

# Above any count an app import or a compile reaches, so no automatic full
# collection starts.
DEFERRED_FULL_COLLECTION_THRESHOLD = 1 << 30
# CPython 3.14.0 to 3.14.4 collect the old generation incrementally: they ignore
# threshold2 and pace the old generation's increments by threshold1.
_INCREMENTAL_GC = (3, 14) <= sys.version_info[:3] < (3, 14, 5)
# The thresholds are process-wide and imports and compiles can overlap in
# threads, so only the first block to enter defers and only the last to leave
# restores.
_deferral_lock = threading.Lock()
_deferral_depth = 0
_thresholds_before_deferral = gc.get_threshold()


@contextlib.contextmanager
def defer_full_collections() -> Iterator[None]:
    """Hold back the cyclic GC's automatic full collections for the block.

    Importing an app and compiling it keep what they build alive until they
    return (state classes, models, every page's component tree), so each full
    collection during them walks a heap that only grows and frees next to
    nothing. Young collections still free the short-lived cycles, and the first
    full collection after the block walks the heap once.

    Yields:
        None.
    """
    global _deferral_depth, _thresholds_before_deferral

    with _deferral_lock:
        if not _deferral_depth:
            _thresholds_before_deferral = gc.get_threshold()
            threshold0, threshold1, threshold2 = _thresholds_before_deferral
            if _INCREMENTAL_GC:
                gc.set_threshold(
                    threshold0, DEFERRED_FULL_COLLECTION_THRESHOLD, threshold2
                )
            else:
                gc.set_threshold(
                    threshold0, threshold1, DEFERRED_FULL_COLLECTION_THRESHOLD
                )
        _deferral_depth += 1
    try:
        yield
    finally:
        with _deferral_lock:
            _deferral_depth -= 1
            if not _deferral_depth:
                gc.set_threshold(*_thresholds_before_deferral)
