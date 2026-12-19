"""Tests for the scheduling of the cyclic garbage collector."""

import gc

from reflex.utils.garbage_collection import defer_full_collections
from tests.units.conftest import GcThresholds


def test_overlapping_blocks_restore_the_thresholds_once(gc_thresholds: GcThresholds):
    """Blocks that overlap in threads defer once and restore once, when the last leaves."""
    first = defer_full_collections()
    second = defer_full_collections()

    first.__enter__()
    second.__enter__()
    try:
        first.__exit__(None, None, None)
        assert gc_thresholds.calls == [gc_thresholds.deferred]
    finally:
        second.__exit__(None, None, None)

    assert gc_thresholds.calls == [gc_thresholds.deferred, gc_thresholds.original]
    assert gc.get_threshold() == gc_thresholds.original
