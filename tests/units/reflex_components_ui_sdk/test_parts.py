"""Tests for reflex_components_ui_sdk.parts."""

import pytest
import reflex_components_ui_sdk as sdk
from reflex_base.config import get_config
from reflex_base.utils.exceptions import ConfigError
from reflex_base.vars.base import Var
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui_sdk.parts import change_event, value_event


def test_change_event():
    """An event handler gets the value of a change and its reason and source."""
    value, details = change_event(Var(_js_expr="v"), Var(_js_expr="d"))
    assert str(value) == "v"
    assert str(details) == "({ reason: d?.reason, source: d?.source })"
    assert details._var_type is sdk.ChangeDetails
    assert [str(var) for var in value_event(Var(_js_expr="v"))] == ["v"]


def test_needs_plugin(monkeypatch: pytest.MonkeyPatch):
    """A part in an app that has not opted in to UI SDK is an error."""
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin()])
    with pytest.raises(ConfigError) as error:
        sdk.toggle("Bold").add_imports()
    assert str(error.value) == (
        "UI SDK parts need UISDKPlugin() from reflex_components_ui_sdk in "
        "rxconfig.py plugins."
    )
