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
_original_threshold = 0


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
    global _deferral_depth, _original_threshold

    index = 1 if _INCREMENTAL_GC else 2

    with _deferral_lock:
        if not _deferral_depth:
            thresholds = list(gc.get_threshold())
            _original_threshold = thresholds[index]
            thresholds[index] = DEFERRED_FULL_COLLECTION_THRESHOLD
            gc.set_threshold(*thresholds)
        _deferral_depth += 1
    try:
        yield
    finally:
        with _deferral_lock:
            _deferral_depth -= 1
            if not _deferral_depth:
                # The app may have configured any of the thresholds during import.
                # Undo only the deferral we still own.
                thresholds = list(gc.get_threshold())
                if thresholds[index] == DEFERRED_FULL_COLLECTION_THRESHOLD:
                    thresholds[index] = _original_threshold
                    gc.set_threshold(*thresholds)
