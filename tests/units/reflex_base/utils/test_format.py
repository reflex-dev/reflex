"""Unit tests for reflex_base.utils.format."""

from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.utils import format

import reflex as rx


def test_format_queue_events_dispatches_through_add_events():
    """The formatted callback calls addEvents and carries its imports."""
    var = format.format_queue_events(rx.console_log("hello"))
    js = str(var)
    assert js.startswith("() => {addEvents([")
    assert "queueEvents" not in js

    var_data = var._get_all_var_data()
    assert var_data is not None
    imports = dict(var_data.imports)
    context_imports = imports[f"$/{constants.Dirs.CONTEXTS_PATH}"]
    assert any(imp.tag == "addEvents" for imp in context_imports)
    state_imports = imports[f"$/{constants.Dirs.STATE_PATH}"]
    assert any(imp.tag == "ReflexEvent" for imp in state_imports)


def test_format_queue_events_empty():
    """No events formats to a null callback."""
    assert str(format.format_queue_events(None)) == "(() => null)"


def test_format_queue_events_accepts_a_tuple():
    """A tuple of events formats like a list of them."""
    events = (rx.console_log("a"), rx.console_log("b"))
    assert str(format.format_queue_events(events)) == str(
        format.format_queue_events(list(events))
    )


def test_format_queue_events_args_spec():
    """The args spec names the callback parameters."""
    var = format.format_queue_events(
        rx.console_log("hello"),
        args_spec=lambda result: [result],
    )
    assert str(var).startswith("(_result) => {addEvents([")


def test_format_var_key_marks_names_the_resolver_keeps(clean_registration_context):
    """An unrenamed var keeps the field marker; a renamed one is just its id.

    Args:
        clean_registration_context: A fresh, empty registration context.
    """
    from tests.units.name_resolvers import stub_resolver, temporary_resolver

    class FormatKeyState(rx.State):
        count: int = 0

    assert format.format_var_key(FormatKeyState, "count") == (
        "count" + constants.state.FIELD_MARKER
    )
    with temporary_resolver(stub_resolver(var_prefix="v_")):
        # Installing the resolver clears the cache.
        assert format.format_var_key(FormatKeyState, "count") == "v_count"
        assert format.format_state_var(FormatKeyState, "count") == (
            f"{format.format_state_name(FormatKeyState.get_full_name())}.v_count"
        )
    assert format.format_var_key(FormatKeyState, "count") == (
        "count" + constants.state.FIELD_MARKER
    )


def test_var_key_order_breaks_ties_by_key():
    """A renamed var's key can be another var's name; the keys then decide.

    So a state's values come out in one order, whatever order they go in.
    """
    marker = constants.state.FIELD_MARKER
    expected = ["a", "b", "b" + marker, "ba" + marker]
    swapped = ["a", "b" + marker, "b", "ba" + marker]
    assert sorted(expected, key=format.var_key_order) == expected
    assert sorted(swapped, key=format.var_key_order) == expected


def test_format_data_editor_column_deprecated(mocker: MockerFixture):
    """The column formatter still works, but warns that rx.data_editor owns it.

    Args:
        mocker: The pytest mocker fixture.
    """
    deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    assert format.format_data_editor_column("Name") == {
        "title": "Name",
        "id": "name",
        "type": "str",
    }

    deprecate.assert_called_once()
    assert deprecate.call_args.kwargs["feature_name"] == "format_data_editor_column"
