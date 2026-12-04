from reflex_base.constants.compiler import MemoizationDisposition, MemoizationMode

import reflex as rx


def test_auto_scroll_memoizes_children_when_keyed():
    """A keyed auto scroll memoizes its subtree with it."""
    keyed = rx.auto_scroll(rx.text("a"), key="k")
    unkeyed = rx.auto_scroll(rx.text("a"))

    assert keyed._memoization_mode == MemoizationMode(
        disposition=MemoizationDisposition.ALWAYS, recursive=True
    )
    assert unkeyed._memoization_mode == MemoizationMode(
        disposition=MemoizationDisposition.ALWAYS, recursive=False
    )
