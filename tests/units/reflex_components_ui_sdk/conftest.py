"""Fixtures for the tests of reflex-components-ui-sdk."""

from collections.abc import Iterator

import pytest
from reflex_base.config import get_config
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui_sdk.plugin import PRIMITIVES, UISDKPlugin
from reflex_components_ui_sdk.primitive import Primitive


@pytest.fixture(autouse=True)
def primitives() -> Iterator[dict[str, Primitive]]:
    """Give each test an empty registry of primitives.

    Yields:
        The registry.
    """
    saved = dict(PRIMITIVES)
    PRIMITIVES.clear()
    yield PRIMITIVES
    PRIMITIVES.clear()
    PRIMITIVES.update(saved)


@pytest.fixture
def sdk_plugins(monkeypatch: pytest.MonkeyPatch) -> UISDKPlugin:
    """Opt in to UI SDK, as an app does in its rxconfig.py.

    Args:
        monkeypatch: The pytest fixture that undoes the change.

    Returns:
        The configured plugin of UI SDK.
    """
    plugin = UISDKPlugin()
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(), plugin])
    return plugin
