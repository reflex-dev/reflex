"""Tests for the scheduling of the cyclic garbage collector."""

import gc
import threading
from concurrent.futures import ThreadPoolExecutor

from reflex.utils.garbage_collection import defer_full_collections
from tests.units.conftest import GcThresholds


def _defer_until(entered: threading.Event, leave: threading.Event) -> None:
    """Defer full collections from setting ``entered`` until ``leave`` is set.

    Raises:
        TimeoutError: If ``leave`` is not set in time.
    """
    with defer_full_collections():
        entered.set()
        if not leave.wait(timeout=5):
            raise TimeoutError


def test_overlapping_blocks_restore_the_thresholds_once(gc_thresholds: GcThresholds):
    """Blocks that overlap in threads defer once and restore once, when the last leaves."""
    first_entered, first_leave = threading.Event(), threading.Event()
    second_entered, second_leave = threading.Event(), threading.Event()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_defer_until, first_entered, first_leave)
        assert first_entered.wait(timeout=5)
        second = pool.submit(_defer_until, second_entered, second_leave)
        assert second_entered.wait(timeout=5)
        assert gc_thresholds.calls == [gc_thresholds.deferred]

        first_leave.set()
        first.result(timeout=5)
        assert gc_thresholds.calls == [gc_thresholds.deferred]

        second_leave.set()
        second.result(timeout=5)

    assert gc_thresholds.calls == [gc_thresholds.deferred, gc_thresholds.original]
    assert gc.get_threshold() == gc_thresholds.original
