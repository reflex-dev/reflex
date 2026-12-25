"""Tests for the table component."""

from reflex_base.components.memoize_helpers import (
    MemoizationStrategy,
    get_memoization_strategy,
)
from reflex_base.utils.imports import ImportVar
from reflex_components_radix.themes.components.table import table


def test_virtual_body():
    """The virtual body is rendered by Reflex's own module, with its rows in it."""
    body = table.virtual_body(
        table.row(table.cell("a")), row_height=30, overscan=5, id="rows"
    )
    rendered = body.render()
    assert rendered["name"] == "RadixThemesVirtualTableBody"
    assert sorted(rendered["props"]) == [
        'id:"rows"',
        "overscan:5",
        "ref:ref_rows",
        "rowHeight:30",
    ]
    assert [child["name"] for child in rendered["children"]] == ["RadixThemesTable.Row"]
    assert body._get_imports()["$/components/reflex/virtual_table_body"] == [
        ImportVar(
            tag="VirtualTableBody",
            is_default=True,
            alias="RadixThemesVirtualTableBody",
        )
    ]
    # Its rows stay in the same component: it has to choose among them.
    assert get_memoization_strategy(body) is MemoizationStrategy.SNAPSHOT
