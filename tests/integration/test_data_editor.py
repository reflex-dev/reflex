"""Integration test for DataEditor compile-time callback wiring.

Each DataEditor's ``getCellContent`` prop is a Var that carries the
``useCallback`` hook declaring the function it names. This exercises the full
compile pipeline, which copies frozen components instead of changing them, to
confirm that:

* every editor gets its own callback, even when two editors are identical,
* every ``getCellContent`` prop names a callback that is declared exactly once,
  so no copy drops the hook its Var carries, and
* the resulting bundle is valid JS, so the page actually mounts in a browser.
"""

import re
from collections.abc import Generator

import pytest
from selenium.webdriver.common.by import By

from reflex.testing import AppHarness

CALLBACK = r"getData_[a-z]+"


def DataEditorCallbackApp():
    """Reflex app with identical and distinct DataEditors on one page."""
    import reflex as rx

    columns = [
        {"title": "Name", "type": "str"},
        {"title": "Age", "type": "int"},
    ]
    data_a = [["Alice", 30], ["Bob", 25]]
    data_b = [["Carol", 40]]

    def index() -> rx.Component:
        return rx.box(
            rx.data_editor(columns=columns, data=data_a),
            rx.data_editor(columns=columns, data=data_a),
            rx.data_editor(columns=columns, data=data_b),
            id="editors",
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture
def data_editor_app(tmp_path) -> Generator[AppHarness, None, None]:
    """Start DataEditorCallbackApp at tmp_path via AppHarness.

    Args:
        tmp_path: pytest temporary directory for the app.

    Yields:
        A running AppHarness instance.
    """
    with AppHarness.create(
        root=tmp_path,
        app_source=DataEditorCallbackApp,
    ) as harness:
        yield harness


def test_data_editor_callbacks_compile_and_agree(data_editor_app: AppHarness):
    """Each editor declares the callback its prop names, and the page mounts."""
    assert data_editor_app.app_instance is not None, "app is not running"

    web_sources = "\n".join(
        path.read_text() for path in (data_editor_app.app_path / ".web").rglob("*.jsx")
    )

    referenced = re.findall(rf"getCellContent:({CALLBACK})\b", web_sources)
    declared = re.findall(rf"const ({CALLBACK}) = useCallback\(", web_sources)

    # Three editors, three callbacks, each declared once by the hook its prop
    # Var carries.
    assert len(referenced) == 3
    assert len(set(referenced)) == 3
    assert sorted(declared) == sorted(referenced)

    # The page mounts: an undeclared or duplicate callback would crash the
    # bundle and React would never render the wrapper.
    driver = data_editor_app.frontend()
    assert AppHarness.poll_for_or_raise_timeout(
        lambda: driver.find_element(By.ID, "editors")
    )
