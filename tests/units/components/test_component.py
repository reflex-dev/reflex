import copy
import random
import re
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, ClassVar, TypedDict
from unittest.mock import call, patch

import pytest
from reflex_base.compiler.templates import _render_hooks
from reflex_base.components.component import Component, field
from reflex_base.components.tags import CommonTag, Tag
from reflex_base.constants import EventTriggers
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import (
    EventChain,
    EventHandler,
    JavascriptInputEvent,
    input_event,
    no_args_event_spec,
    parse_args_spec,
    passthrough_event_spec,
)
from reflex_base.style import Style
from reflex_base.utils.exceptions import (
    BackendVarFormatError,
    ChildrenTypeError,
    EventFnArgMismatchError,
    EventHandlerArgTypeMismatchError,
)
from reflex_base.utils.imports import (
    ImportDict,
    ImportVar,
    ParsedImportDict,
    parse_imports,
)
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.fragment import Fragment
from reflex_components_radix.mappings import RADIX_MAPPING
from reflex_components_radix.themes.layout.box import Box

import reflex as rx
from reflex import (
    _COMPONENTS_BASE_MAPPING,  # pyright: ignore[reportAttributeAccessIssue]
    _COMPONENTS_CORE_MAPPING,  # pyright: ignore[reportAttributeAccessIssue]
)
from reflex.state import BaseState
from reflex.utils import imports
from tests.units.field_errors import backend_var_error


@pytest.mark.parametrize("name", ["div", "", None])
def test_plain_tag_render_matches_tag_protocol(name, monkeypatch):
    """Direct rendering preserves names, props, children, and render caching."""
    tag = Tag(name=name).add_props(title="hello")
    component = Component._create(children=[Bare.create("child")])
    monkeypatch.setattr(Component, "_render", lambda self: tag)
    expected = dict(tag.set(children=[child.render() for child in component.children]))
    assert component.render() == expected
    assert component.render() is component.render()
    assert not tag.children


def test_custom_tag_render_uses_subclass_protocol(monkeypatch):
    """A custom tag renders through the generic field protocol."""

    class ChildrenTag(CommonTag):
        """A tag whose iteration depends on its child list."""

        def __iter__(self):
            """Yield a value derived from the child list."""
            yield "child_count", len(self.children)

    component = Component._create(children=[Bare.create("child")])
    monkeypatch.setattr(Component, "_render", lambda self: ChildrenTag())
    assert component.render() == {"child_count": 1}


class TestState(BaseState):
    """A test state with various methods for event handling."""

    num: int

    @rx.event
    def do_something(self):
        """A method with no arguments."""

    @rx.event
    def do_something_arg(self, arg):
        """A method with one unspecfied argument."""

    @rx.event
    def do_something_with_bool(self, arg: bool):
        """A method with a boolean argument."""

    @rx.event
    def do_something_with_int(self, arg: int):
        """A method with an integer argument."""

    @rx.event
    def do_something_with_list_int(self, arg: list[int]):
        """A method with a list of integers argument."""

    @rx.event
    def do_something_with_list_str(self, arg: list[str]):
        """A method with a list of strings argument."""

    @rx.event
    def do_something_required_optional(
        self, required_arg: int, optional_arg: int | None = None
    ):
        """A method with one required and one optional argument."""


@pytest.fixture
def test_state():

    return TestState


@pytest.fixture
def component1() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    class TestComponent1(Component):
        # A test string prop.
        text: Var[str]

        # A test number prop.
        number: Var[int]

        # A test string/number prop.
        text_or_number: Var[int | str]

        def _get_imports(self) -> ParsedImportDict:
            return {"react": [ImportVar(tag="Component")]}

        def _get_custom_code(self) -> str:
            return "console.log('component1')"

    return TestComponent1


@pytest.fixture
def component2() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    def on_prop_event_spec(e0: Any):
        return [e0]

    class TestComponent2(Component):
        # A test list prop.
        arr: Var[list[str]]

        on_prop_event: EventHandler[on_prop_event_spec]

        @classmethod
        def get_event_triggers(cls) -> dict[str, Any]:
            """Test controlled triggers.

            Returns:
                Test controlled triggers.
            """
            return {
                **super().get_event_triggers(),
                "on_open": passthrough_event_spec(bool),
                "on_close": passthrough_event_spec(bool),
                "on_user_visited_count_changed": passthrough_event_spec(int),
                "on_two_args": passthrough_event_spec(int, int),
                "on_user_list_changed": passthrough_event_spec(list[str]),
            }

        def _get_imports(self) -> ParsedImportDict:
            return {"react-redux": [ImportVar(tag="connect")]}

        def _get_custom_code(self) -> str:
            return "console.log('component2')"

    return TestComponent2


@pytest.fixture
def component3() -> type[Component]:
    """A test component with hook defined.

    Returns:
        A test component.
    """

    class TestComponent3(Component):
        def _get_hooks(self) -> str:
            return "const a = () => true"

    return TestComponent3


@pytest.fixture
def component4() -> type[Component]:
    """A test component with hook defined.

    Returns:
        A test component.
    """

    class TestComponent4(Component):
        def _get_hooks(self) -> str:
            return "const b = () => false"

    return TestComponent4


@pytest.fixture
def component5() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    class TestComponent5(Component):
        tag = "RandomComponent"

        _invalid_children: ClassVar[list[str]] = ["Text"]

        _valid_children: ClassVar[list[str]] = ["Text"]

        _valid_parents: ClassVar[list[str]] = ["Text"]

    return TestComponent5


@pytest.fixture
def component6() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    class TestComponent6(Component):
        tag = "RandomComponent"

        _invalid_children: ClassVar[list[str]] = ["Text"]

    return TestComponent6


@pytest.fixture
def component7() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    class TestComponent7(Component):
        tag = "RandomComponent"

        _valid_children: ClassVar[list[str]] = ["Text"]

    return TestComponent7


@pytest.fixture
def on_click1() -> EventHandler:
    """A sample on click function.

    Returns:
        A sample on click function.
    """

    def on_click1():
        pass

    return EventHandler(fn=on_click1)


@pytest.fixture
def on_click2() -> EventHandler:
    """A sample on click function.

    Returns:
        A sample on click function.
    """

    def on_click2():
        pass

    return EventHandler(fn=on_click2)


def test_set_style_attrs(component1):
    """Test that style attributes are set in the dict.

    Args:
        component1: A test component.
    """
    component = component1.create(color="white", text_align="center")
    assert str(component.style["color"]) == '"white"'
    assert str(component.style["textAlign"]) == '"center"'


def test_custom_attrs(component1):
    """Test that custom attributes are set in the dict.

    Args:
        component1: A test component.
    """
    component = component1.create(custom_attrs={"attr1": "1", "attr2": "attr2"})
    assert component.custom_attrs == {"attr1": "1", "attr2": "attr2"}


def test_create_component(component1):
    """Test that the component is created correctly.

    Args:
        component1: A test component.
    """
    children = [component1.create() for _ in range(3)]
    attrs = {"color": "white", "text_align": "center"}
    c = component1.create(*children, **attrs)
    assert isinstance(c, component1)
    assert c.children == tuple(children)
    assert (
        str(LiteralVar.create(c.style))
        == '({ ["color"] : "white", ["textAlign"] : "center" })'
    )


@pytest.mark.parametrize(
    ("prop_name", "var", "expected"),
    [
        pytest.param(
            "text",
            LiteralVar.create("hello"),
            None,
            id="text",
        ),
        pytest.param(
            "text",
            Var(_js_expr="hello", _var_type=str | None),
            None,
            id="text-optional",
        ),
        pytest.param(
            "text",
            Var(_js_expr="hello", _var_type=str | None),
            None,
            id="text-union-str-none",
        ),
        pytest.param(
            "text",
            Var(_js_expr="hello", _var_type=None | str),
            None,
            id="text-union-none-str",
        ),
        pytest.param(
            "text",
            LiteralVar.create(1),
            TypeError,
            id="text-int",
        ),
        pytest.param(
            "number",
            LiteralVar.create(1),
            None,
            id="number",
        ),
        pytest.param(
            "number",
            Var(_js_expr="1", _var_type=int | None),
            None,
            id="number-optional",
        ),
        pytest.param(
            "number",
            Var(_js_expr="1", _var_type=int | None),
            None,
            id="number-union-int-none",
        ),
        pytest.param(
            "number",
            Var(_js_expr="1", _var_type=None | int),
            None,
            id="number-union-none-int",
        ),
        pytest.param(
            "number",
            LiteralVar.create("1"),
            TypeError,
            id="number-str",
        ),
        pytest.param(
            "text_or_number",
            LiteralVar.create("hello"),
            None,
            id="text_or_number-str",
        ),
        pytest.param(
            "text_or_number",
            LiteralVar.create(1),
            None,
            id="text_or_number-int",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="hello", _var_type=str | None),
            None,
            id="text_or_number-optional-str",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="hello", _var_type=str | None),
            None,
            id="text_or_number-union-str-none",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="hello", _var_type=None | str),
            None,
            id="text_or_number-union-none-str",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="1", _var_type=int | None),
            None,
            id="text_or_number-optional-int",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="1", _var_type=int | None),
            None,
            id="text_or_number-union-int-none",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="1", _var_type=None | int),
            None,
            id="text_or_number-union-none-int",
        ),
        pytest.param(
            "text_or_number",
            LiteralVar.create(1.0),
            TypeError,
            id="text_or_number-float",
        ),
        pytest.param(
            "text_or_number",
            Var(_js_expr="hello", _var_type=str | int | None),
            None,
            id="text_or_number-optional-union-str-int",
        ),
    ],
)
def test_create_component_prop_validation(
    component1: type[Component],
    prop_name: str,
    var: Var | str | int,
    expected: type[Exception],
):
    """Test that component props are validated correctly.

    Args:
        component1: A test component.
        prop_name: The name of the prop.
        var: The value of the prop.
        expected: The expected exception.
    """
    ctx = pytest.raises(expected) if expected else nullcontext()
    kwargs = {prop_name: var}
    with ctx:
        c = component1.create(**kwargs)
        assert isinstance(c, component1)
        assert c.children == ()
        assert c.style == {}


def test_add_style(component1, component2):
    """Test adding a style to a component.

    Args:
        component1: A test component.
        component2: A test component.
    """
    style = {
        component1: Style({"color": "white"}),
        component2: Style({"color": "black"}),
    }
    c1 = component1.create()._add_style_recursive(style)
    c2 = component2.create()._add_style_recursive(style)
    assert str(c1.style["color"]) == '"white"'
    assert str(c2.style["color"]) == '"black"'


def test_add_style_create(component1, component2):
    """Test that adding style works with the create method.

    Args:
        component1: A test component.
        component2: A test component.
    """
    style = {
        component1.create: Style({"color": "white"}),
        component2.create: Style({"color": "black"}),
    }
    c1 = component1.create()._add_style_recursive(style)
    c2 = component2.create()._add_style_recursive(style)
    assert str(c1.style["color"]) == '"white"'
    assert str(c2.style["color"]) == '"black"'


def test_get_imports(component1, component2):
    """Test getting the imports of a component.

    Args:
        component1: A test component.
        component2: A test component.
    """
    c1 = component1.create()
    c2 = component2.create(c1)
    assert c1._get_all_imports() == {"react": [ImportVar(tag="Component")]}
    assert c2._get_all_imports() == {
        "react-redux": [ImportVar(tag="connect")],
        "react": [ImportVar(tag="Component")],
    }


def test_get_imports_includes_components_in_props():
    """Test that component-valued props contribute their imports."""

    class PropComponent(Component):
        tag = "PropComponent"
        library = "prop-lib"

    class ParentComponent(Component):
        tag = "ParentComponent"
        library = "parent-lib"

        slot: Component | None = field(default=None)

    imports_ = ParentComponent.create(slot=PropComponent.create())._get_all_imports()

    assert imports_ == parse_imports({
        "parent-lib": ["ParentComponent"],
        "prop-lib": ["PropComponent"],
    })


@pytest.mark.parametrize(
    "bad_library",
    [
        "react-router-dom",
        "react-router-dom@7.18.2",
        "react-router-dom/server",
        "react-router-dom@7.18.2/server",
    ],
)
def test_get_imports_rejects_react_router_dom_library(bad_library: str):
    """Test that a library resolving to react-router-dom raises a pointered error.

    React Router 8 removed the react-router-dom package, so installing it would
    silently pull in a second, unpinned React Router 7 copy that breaks prod builds.

    Args:
        bad_library: A library string that resolves to the removed package.
    """

    class BadDomLink(Component):
        library = bad_library
        tag = "Link"

    with pytest.raises(ValueError, match=r"`BadDomLink`.*react-router-dom"):
        BadDomLink.create()._get_all_imports()


def test_get_imports_rejects_react_router_dom_lib_dependency():
    """Test that a lib_dependencies entry of react-router-dom raises the same error."""

    class BadDepLink(Component):
        library = "react-router"
        tag = "Link"
        lib_dependencies = ["react-router-dom"]

    with pytest.raises(ValueError, match=r"`BadDepLink`.*react-router-dom"):
        BadDepLink.create()._get_all_imports()


@pytest.mark.parametrize(
    "good_library",
    ["react-router", "react-router/dom", "react-router-dom-fork"],
)
def test_get_imports_allows_react_router_libraries(good_library: str):
    """Test that react-router and unrelated similarly named libraries still work.

    Args:
        good_library: A library string that must not be rejected.
    """

    class GoodLink(Component):
        library = good_library
        tag = "Link"

    assert good_library in GoodLink.create()._get_all_imports()


def test_get_custom_code(component1: Component, component2: Component):
    """Test getting the custom code of a component.

    Args:
        component1: A test component.
        component2: A test component.
    """
    # Check that the code gets compiled correctly.
    c1 = component1.create()
    c2 = component2.create()
    assert c1._get_all_custom_code() == {"console.log('component1')": None}
    assert c2._get_all_custom_code() == {"console.log('component2')": None}

    # Check that nesting components compiles both codes.
    c1 = component1.create(c2)
    assert c1._get_all_custom_code() == {
        "console.log('component1')": None,
        "console.log('component2')": None,
    }

    # Check that code is not duplicated.
    c1 = component1.create(c2, c2, c1, c1)
    assert c1._get_all_custom_code() == {
        "console.log('component1')": None,
        "console.log('component2')": None,
    }


def test_get_props(component1, component2):
    """Test that the props are set correctly.

    Args:
        component1: A test component.
        component2: A test component.
    """
    assert set(component1.get_props()) == {"text", "number", "text_or_number"}
    assert set(component2.get_props()) == {"arr", "on_prop_event"}


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("", 0),
        ("test", 1),
        ("hi", -13),
    ],
)
def test_valid_props(component1, text: str, number: int):
    """Test that we can construct a component with valid props.

    Args:
        component1: A test component.
        text: A test string.
        number: A test number.
    """
    c = component1.create(text=text, number=number)
    assert c.text._decode() == text
    assert c.number._decode() == number


@pytest.mark.parametrize(
    ("text", "number"), [("", "bad_string"), (13, 1), ("test", [1, 2, 3])]
)
def test_invalid_prop_type(component1, text: str, number: int):
    """Test that an invalid prop type raises an error.

    Args:
        component1: A test component.
        text: A test string.
        number: A test number.
    """
    # Check that
    with pytest.raises(TypeError):
        component1.create(text=text, number=number)


def test_var_props(component1, test_state: type[TestState]):
    """Test that we can set a Var prop.

    Args:
        component1: A test component.
        test_state: A test state.
    """
    c1 = component1.create(text="hello", number=test_state.num)
    assert c1.number.equals(test_state.num)


def test_get_event_triggers(component1, component2):
    """Test that we can get the triggers of a component.

    Args:
        component1: A test component.
        component2: A test component.
    """
    default_triggers = {
        EventTriggers.ON_FOCUS,
        EventTriggers.ON_BLUR,
        EventTriggers.ON_CLICK,
        EventTriggers.ON_CONTEXT_MENU,
        EventTriggers.ON_DOUBLE_CLICK,
        EventTriggers.ON_MOUSE_DOWN,
        EventTriggers.ON_MOUSE_ENTER,
        EventTriggers.ON_MOUSE_LEAVE,
        EventTriggers.ON_MOUSE_MOVE,
        EventTriggers.ON_MOUSE_OUT,
        EventTriggers.ON_MOUSE_OVER,
        EventTriggers.ON_MOUSE_UP,
        EventTriggers.ON_SCROLL,
        EventTriggers.ON_SCROLL_END,
        EventTriggers.ON_MOUNT,
        EventTriggers.ON_UNMOUNT,
    }
    assert component1.create().get_event_triggers().keys() == default_triggers
    assert (
        component2.create().get_event_triggers().keys()
        == {
            "on_open",
            "on_close",
            "on_prop_event",
            "on_user_visited_count_changed",
            "on_two_args",
            "on_user_list_changed",
        }
        | default_triggers
    )


@pytest.fixture
def test_component() -> type[Component]:
    """A test component.

    Returns:
        A test component.
    """

    class TestComponent(Component):
        pass

    return TestComponent


# Write a test case to check if the create method filters out None props
def test_create_filters_none_props(test_component):
    child1 = test_component.create()
    child2 = test_component.create()
    props = {
        "prop1": "value1",
        "prop2": None,
        "prop3": "value3",
        "prop4": None,
        "style": {"color": "white", "text-align": "center"},  # Adding a style prop
    }

    component = test_component.create(child1, child2, **props)

    # Assert that None props are not present in the component's props
    assert "prop2" not in component.get_props()
    assert "prop4" not in component.get_props()

    # Assert that the style prop is present in the component's props
    assert str(component.style["color"]) == '"white"'
    assert str(component.style["textAlign"]) == '"center"'


@pytest.mark.parametrize(
    "children",
    [
        ({"foo": "bar"},),
    ],
)
def test_component_create_unallowed_types(children, test_component):
    with pytest.raises(ChildrenTypeError):
        test_component.create(*children)


def test_component_create_backend_var_child(test_component):
    """A backend var child raises the backend var format error."""

    class BackendChildState(BaseState):
        _secret: int = 42

    with pytest.raises(BackendVarFormatError) as exc_info:
        test_component.create(BackendChildState._secret)
    assert str(exc_info.value) == backend_var_error("BackendChildState._secret")


class EventChildState(BaseState):
    """State with an event handler to pass as a child."""

    def do_something(self):
        """An event handler."""


@pytest.mark.parametrize(
    ("make_child", "type_name"),
    [
        pytest.param(lambda: rx.redirect("/x"), "EventSpec", id="event_spec"),
        pytest.param(
            lambda: EventChildState.do_something, "EventHandler", id="event_handler"
        ),
        pytest.param(
            lambda: EventChain(
                events=[rx.redirect("/x")], args_spec=no_args_event_spec
            ),
            "EventChain",
            id="event_chain",
        ),
    ],
)
def test_component_create_event_child(make_child, type_name, test_component):
    """An event child names its type and adds a note on how to run the event.

    Args:
        make_child: Builds the event child.
        type_name: The type name the message reports.
        test_component: A test component.
    """
    with pytest.raises(ChildrenTypeError) as exc_info:
        test_component.create(make_child())
    assert str(exc_info.value) == (
        f"Component TestComponent received child of type {type_name}. Accepted types "
        "are other components, state vars, or primitive Python types (dict excluded)."
    )
    assert exc_info.value.__notes__ == [
        (
            "Bind an event to an event trigger such as on_click, or pass it to "
            "on_load in app.add_page to run it when the page loads. "
            "See https://reflex.dev/docs/events/events-overview/"
        )
    ]


class BackendPropState(BaseState):
    """A state with a backend var, for typed prop misuse tests."""

    _size: str = "3"


@pytest.mark.parametrize(
    "create",
    [
        lambda f: rx.heading("x", size=f),
        lambda f: rx.el.div(title=f),
        lambda f: rx.link("x", href=f),
    ],
    ids=["heading_size", "div_title", "link_href"],
)
def test_component_create_backend_var_prop(create: Callable[[Any], Component]):
    """A backend var passed to a typed prop raises the backend var format error.

    Args:
        create: Creates a component with the backend var as a prop.
    """
    with pytest.raises(BackendVarFormatError) as exc_info:
        create(BackendPropState._size)
    assert str(exc_info.value) == backend_var_error("BackendPropState._size")


class BackendSrcState(BaseState):
    """A state with a backend var, for untyped prop misuse tests."""

    _src: str = "a.png"


@pytest.mark.parametrize(
    "create",
    [
        lambda f: rx.image(src=f),
        lambda f: rx.data_table(data=f),
        lambda f: rx.box(id=f),
    ],
    ids=["image_src", "data_table_data", "box_id"],
)
def test_component_render_backend_var_prop_raises_format_error(
    create: Callable[[Any], Component],
):
    """A backend var passed to an untyped prop raises the backend var format error.

    Args:
        create: Creates a component with the backend var as a prop.
    """
    with pytest.raises(
        BackendVarFormatError, match=r"Backend var 'BackendSrcState\._src' exists only"
    ):
        create(BackendSrcState._src).render()


def test_component_create_backend_var_class_name():
    """A backend var in a class_name list raises the backend var format error."""

    class BackendClassNameState(BaseState):
        _cls: str = "a"

    with pytest.raises(
        BackendVarFormatError,
        match=r"Backend var 'BackendClassNameState\._cls' exists only",
    ):
        rx.box(class_name=["b", BackendClassNameState._cls])


@pytest.mark.parametrize(
    ("element", "expected"),
    [
        (
            (rx.text("first_text"),),
            {
                "name": "Fragment",
                "props": [],
                "children": [
                    {
                        "name": "RadixThemesText",
                        "props": ['as:"p"'],
                        "children": [
                            {
                                "contents": '"first_text"',
                            }
                        ],
                    }
                ],
            },
        ),
        (
            (rx.text("first_text"), rx.text("second_text")),
            {
                "children": [
                    {
                        "children": [
                            {
                                "contents": '"first_text"',
                            }
                        ],
                        "name": "RadixThemesText",
                        "props": ['as:"p"'],
                    },
                    {
                        "children": [
                            {
                                "contents": '"second_text"',
                            }
                        ],
                        "name": "RadixThemesText",
                        "props": ['as:"p"'],
                    },
                ],
                "name": "Fragment",
                "props": [],
            },
        ),
        (
            (rx.text("first_text"), rx.box((rx.text("second_text"),))),
            {
                "children": [
                    {
                        "children": [
                            {
                                "contents": '"first_text"',
                            }
                        ],
                        "name": "RadixThemesText",
                        "props": ['as:"p"'],
                    },
                    {
                        "children": [
                            {
                                "children": [
                                    {
                                        "children": [
                                            {
                                                "contents": '"second_text"',
                                            }
                                        ],
                                        "name": "RadixThemesText",
                                        "props": ['as:"p"'],
                                    }
                                ],
                                "name": "Fragment",
                                "props": [],
                            }
                        ],
                        "name": "RadixThemesBox",
                        "props": [],
                    },
                ],
                "name": "Fragment",
                "props": [],
            },
        ),
    ],
)
def test_component_create_unpack_tuple_child(test_component, element, expected):
    """Test that component in tuples are unwrapped into an rx.Fragment.

    Args:
        test_component: Component fixture.
        element: The children to pass to the component.
        expected: The expected render dict.
    """
    comp = test_component.create(element)

    assert len(comp.children) == 1
    fragment_wrapper = comp.children[0]
    assert isinstance(fragment_wrapper, Fragment)
    assert fragment_wrapper.render() == expected


@dataclass
class _Obj:
    custom: int = 0


class C1State(BaseState):
    """State for testing C1 component."""

    def mock_handler(self, _e: JavascriptInputEvent, _bravo: dict, _charlie: _Obj):
        """Mock handler."""


def test_component_event_trigger_arbitrary_args():
    """Test that we can define arbitrary types for the args of an event trigger."""

    def on_foo_spec(
        _e: ObjectVar[JavascriptInputEvent],
        alpha: Var[str],
        bravo: dict[str, Any],
        charlie: ObjectVar[_Obj],
    ):
        return [_e.target.value, bravo["nested"], charlie.custom.to(int) + 42]

    class C1(Component):
        library = "/local"
        tag = "C1"

        @classmethod
        def get_event_triggers(cls) -> dict[str, Any]:
            return {
                **super().get_event_triggers(),
                "on_foo": on_foo_spec,
            }

    C1.create(on_foo=C1State.mock_handler)


def test_non_submit_mapping_events_do_not_accept_typed_dict_handlers():
    """TypedDict relaxation should stay scoped to form submission handlers."""

    class Payload(TypedDict):
        email: str

    class C1State(BaseState):
        def mock_handler(self, payload: Payload):
            """Mock handler."""

    def on_foo_spec(payload: Var[dict[str, int]]) -> tuple[Var[dict[str, int]]]:
        return (payload,)

    class C1(Component):
        library = "/local"
        tag = "C1"

        @classmethod
        def get_event_triggers(cls) -> dict[str, Any]:
            return {
                **super().get_event_triggers(),
                "on_foo": on_foo_spec,
            }

    with pytest.raises(EventHandlerArgTypeMismatchError):
        C1.create(on_foo=C1State.mock_handler)


def test_invalid_event_handler_args(component2, test_state: type[TestState]):
    """Test that an invalid event handler raises an error.

    Args:
        component2: A test component.
        test_state: A test state.
    """
    # EventHandler args must match
    with pytest.raises(EventFnArgMismatchError):
        component2.create(on_blur=test_state.do_something_arg)

    # EventHandler args must have at least as many default args as the spec.
    with pytest.raises(EventFnArgMismatchError):
        component2.create(on_blur=test_state.do_something_required_optional)

    # Multiple EventHandler args: all must match
    with pytest.raises(EventFnArgMismatchError):
        component2.create(
            on_blur=[test_state.do_something_arg, test_state.do_something]
        )

    # # Event Handler types must match
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(
            on_user_visited_count_changed=test_state.do_something_with_bool
        )
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(on_user_list_changed=test_state.do_something_with_int)
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(on_user_list_changed=test_state.do_something_with_list_int)
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(
            on_user_visited_count_changed=test_state.do_something_with_bool()
        )
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(on_user_list_changed=test_state.do_something_with_int())
    with pytest.raises(EventHandlerArgTypeMismatchError):
        component2.create(on_user_list_changed=test_state.do_something_with_list_int())

    component2.create(
        on_user_visited_count_changed=test_state.do_something_with_bool(False)
    )
    component2.create(on_user_list_changed=test_state.do_something_with_int(23))
    component2.create(
        on_user_list_changed=test_state.do_something_with_list_int([2321, 321])
    )

    component2.create(on_open=test_state.do_something_with_int)
    component2.create(on_open=test_state.do_something_with_bool)
    component2.create(on_user_visited_count_changed=test_state.do_something_with_int)
    component2.create(on_user_list_changed=test_state.do_something_with_list_str)

    # lambda cannot return weird values.
    with pytest.raises(ValueError):
        component2.create(on_blur=lambda: 1)
    with pytest.raises(ValueError):
        component2.create(on_blur=lambda: [1])

    # lambda signature must match event trigger.
    with pytest.raises(EventFnArgMismatchError):
        component2.create(on_blur=lambda _: test_state.do_something_arg(1))

    # lambda returning EventHandler must match spec
    with pytest.raises(EventFnArgMismatchError):
        component2.create(on_blur=lambda: test_state.do_something_arg)

    # Mixed EventSpec and EventHandler must match spec.
    with pytest.raises(EventFnArgMismatchError):
        component2.create(
            on_blur=lambda: [
                test_state.do_something_arg(1),
                test_state.do_something_arg,
            ]
        )


def test_valid_event_handler_args(component2, test_state: type[TestState]):
    """Test that an valid event handler args do not raise exception.

    Args:
        component2: A test component.
        test_state: A test state.
    """
    # Uncontrolled event handlers should not take args.
    component2.create(on_blur=test_state.do_something)
    component2.create(on_blur=test_state.do_something_arg(1))

    # Does not raise because event handlers are allowed to have less args than the spec.
    component2.create(on_open=test_state.do_something)
    component2.create(on_prop_event=test_state.do_something)

    # Does not raise because event handlers can have optional args.
    component2.create(
        on_user_visited_count_changed=test_state.do_something_required_optional
    )
    component2.create(on_two_args=test_state.do_something_required_optional)

    # Controlled event handlers should take args.
    component2.create(on_open=test_state.do_something_arg)
    component2.create(on_prop_event=test_state.do_something_arg)

    # Using a partial event spec bypasses arg validation (ignoring the args).
    component2.create(on_open=test_state.do_something())
    component2.create(on_prop_event=test_state.do_something())

    # Multiple EventHandler args: all must match
    component2.create(on_open=[test_state.do_something_arg, test_state.do_something])
    component2.create(
        on_prop_event=[test_state.do_something_arg, test_state.do_something]
    )

    # lambda returning EventHandler is okay if the spec matches.
    component2.create(on_blur=lambda: test_state.do_something)
    component2.create(on_open=lambda _: test_state.do_something_arg)
    component2.create(on_prop_event=lambda _: test_state.do_something_arg)
    component2.create(on_open=lambda: test_state.do_something)
    component2.create(on_prop_event=lambda: test_state.do_something)
    component2.create(on_open=lambda _: test_state.do_something)
    component2.create(on_prop_event=lambda _: test_state.do_something)

    # lambda can always return an EventSpec.
    component2.create(on_blur=lambda: test_state.do_something_arg(1))
    component2.create(on_open=lambda _: test_state.do_something_arg(1))
    component2.create(on_prop_event=lambda _: test_state.do_something_arg(1))

    # Return EventSpec and EventHandler (no arg).
    component2.create(
        on_blur=lambda: [test_state.do_something_arg(1), test_state.do_something]
    )
    component2.create(
        on_blur=lambda: (test_state.do_something_arg(1), test_state.do_something)
    )
    component2.create(
        on_blur=lambda: [test_state.do_something_arg(1), test_state.do_something()]
    )

    # Return 2 EventSpec.
    component2.create(
        on_open=lambda _: [test_state.do_something_arg(1), test_state.do_something()]
    )
    component2.create(
        on_prop_event=lambda _: [
            test_state.do_something_arg(1),
            test_state.do_something(),
        ]
    )

    # Return EventHandler (1 arg) and EventSpec.
    component2.create(
        on_open=lambda _: [test_state.do_something_arg, test_state.do_something()]
    )
    component2.create(
        on_prop_event=lambda _: [test_state.do_something_arg, test_state.do_something()]
    )
    component2.create(
        on_open=lambda _: [test_state.do_something_arg(1), test_state.do_something]
    )
    component2.create(
        on_prop_event=lambda _: [
            test_state.do_something_arg(1),
            test_state.do_something,
        ]
    )


def test_get_hooks_nested(component1, component2, component3):
    """Test that a component returns hooks from child components.

    Args:
        component1: test component.
        component2: another component.
        component3: component with hooks defined.
    """
    c = component1.create(
        component2.create(arr=[]),
        component3.create(),
        component3.create(),
        component3.create(),
        text="a",
        number=1,
    )
    assert c._get_all_hooks() == component3.create()._get_all_hooks()


def test_get_hooks_nested2(component3, component4):
    """Test that a component returns both when parent and child have hooks.

    Args:
        component3: component with hooks defined.
        component4: component with different hooks defined.
    """
    exp_hooks = {
        **component3.create()._get_all_hooks(),
        **component4.create()._get_all_hooks(),
    }
    assert component3.create(component4.create())._get_all_hooks() == exp_hooks
    assert component4.create(component3.create())._get_all_hooks() == exp_hooks
    assert (
        component4.create(
            component3.create(),
            component4.create(),
            component3.create(),
        )._get_all_hooks()
        == exp_hooks
    )


@pytest.mark.parametrize("fixture", ["component5", "component6"])
def test_unsupported_child_components(fixture, request):
    """Test that a value error is raised when an unsupported component (a child component found in the
    component's invalid children list) is provided as a child.

    Args:
        fixture: the test component as a fixture.
        request: Pytest request.
    """
    component = request.getfixturevalue(fixture)
    with pytest.raises(ValueError) as err:
        comp = component.create(rx.text("testing component"))
        comp.render()
    assert (
        err.value.args[0]
        == f"The component `{component.__name__}` cannot have `Text` as a child component"
    )


def test_unsupported_parent_components(component5):
    """Test that a value error is raised when an component is not in _valid_parents of one of its children.

    Args:
        component5: component with valid parent of "Text" only
    """
    with pytest.raises(ValueError) as err:
        rx.box(component5.create())
    assert (
        err.value.args[0]
        == f"The component `{component5.__name__}` can only be a child of the components: `{component5._valid_parents[0]}`. Got `Box` instead."
    )


@pytest.mark.parametrize("fixture", ["component5", "component7"])
def test_component_with_only_valid_children(fixture, request):
    """Test that a value error is raised when an unsupported component (a child component not found in the
    component's valid children list) is provided as a child.

    Args:
        fixture: the test component as a fixture.
        request: Pytest request.
    """
    component = request.getfixturevalue(fixture)
    with pytest.raises(ValueError) as err:
        comp = component.create(rx.box("testing component"))
        comp.render()
    assert (
        err.value.args[0]
        == f"The component `{component.__name__}` only allows the components: `Text` as children. "
        f"Got `Box` instead."
    )


@pytest.mark.parametrize(
    ("component", "rendered"),
    [
        (rx.text("hi"), 'jsx(RadixThemesText,{as:"p"},"hi")'),
        (
            rx.box(rx.heading("test", size="3")),
            'jsx(RadixThemesBox,{},jsx(RadixThemesHeading,{size:"3"},"test"))',
        ),
    ],
)
def test_format_component(component, rendered):
    """Test that a component is formatted correctly.

    Args:
        component: The component to format.
        rendered: The expected rendered component.
    """
    assert str(component) == rendered


TEST_VAR = LiteralVar.create("p")._replace(
    merge_var_data=VarData(
        hooks={"useTest": None},
        imports={"test": [ImportVar(tag="p")]},
        state="Test",
    )
)
FORMATTED_TEST_VAR = LiteralVar.create(f"foo{TEST_VAR}bar")
STYLE_VAR = TEST_VAR._replace(_js_expr="style")
EVENT_CHAIN_VAR = TEST_VAR.to(EventChain)
ARG_VAR = Var(_js_expr="arg")

TEST_VAR_DICT_OF_DICT = LiteralVar.create({"a": {"b": "p"}})._replace(
    merge_var_data=TEST_VAR._var_data
)
FORMATTED_TEST_VAR_DICT_OF_DICT = LiteralVar.create({"a": {"b": "foopbar"}})._replace(
    merge_var_data=TEST_VAR._var_data
)

TEST_VAR_LIST_OF_LIST = LiteralVar.create([["p"]])._replace(
    merge_var_data=TEST_VAR._var_data
)
FORMATTED_TEST_VAR_LIST_OF_LIST = LiteralVar.create([["foopbar"]])._replace(
    merge_var_data=TEST_VAR._var_data
)

TEST_VAR_LIST_OF_LIST_OF_LIST = LiteralVar.create([[["p"]]])._replace(
    merge_var_data=TEST_VAR._var_data
)
FORMATTED_TEST_VAR_LIST_OF_LIST_OF_LIST = LiteralVar.create([[["foopbar"]]])._replace(
    merge_var_data=TEST_VAR._var_data
)

TEST_VAR_LIST_OF_DICT = LiteralVar.create([{"a": "p"}])._replace(
    merge_var_data=TEST_VAR._var_data
)
FORMATTED_TEST_VAR_LIST_OF_DICT = LiteralVar.create([{"a": "foopbar"}])._replace(
    merge_var_data=TEST_VAR._var_data
)


class ComponentNestedVar(Component):
    """A component with nested Var types."""

    dict_of_dict: Var[dict[str, dict[str, str]]]
    list_of_list: Var[list[list[str]]]
    list_of_list_of_list: Var[list[list[list[str]]]]
    list_of_dict: Var[list[dict[str, str]]]


class EventState(rx.State):
    """State for testing event handlers with _get_vars."""

    v: int = 42

    @rx.event
    def handler(self):
        """A handler that does nothing."""

    def handler2(self, arg):
        """A handler that takes an arg.

        Args:
            arg: An arg.
        """


@pytest.mark.parametrize(
    ("component", "exp_vars"),
    [
        pytest.param(
            Bare.create(TEST_VAR),
            [TEST_VAR],
            id="direct-bare",
        ),
        pytest.param(
            Bare.create(f"foo{TEST_VAR}bar"),
            [FORMATTED_TEST_VAR],
            id="fstring-bare",
        ),
        pytest.param(
            rx.text(as_=TEST_VAR),
            [TEST_VAR],
            id="direct-prop",
        ),
        pytest.param(
            rx.heading(as_=f"foo{TEST_VAR}bar"),
            [FORMATTED_TEST_VAR],
            id="fstring-prop",
        ),
        pytest.param(
            rx.fragment(id=TEST_VAR),
            [TEST_VAR],
            id="direct-id",
        ),
        pytest.param(
            rx.fragment(id=f"foo{TEST_VAR}bar"),
            [FORMATTED_TEST_VAR],
            id="fstring-id",
        ),
        pytest.param(
            rx.fragment(key=TEST_VAR),
            [TEST_VAR],
            id="direct-key",
        ),
        pytest.param(
            rx.fragment(key=f"foo{TEST_VAR}bar"),
            [FORMATTED_TEST_VAR],
            id="fstring-key",
        ),
        pytest.param(
            rx.fragment(class_name=TEST_VAR),
            [TEST_VAR],
            id="direct-class_name",
        ),
        pytest.param(
            rx.fragment(class_name=f"foo{TEST_VAR}bar"),
            [FORMATTED_TEST_VAR],
            id="fstring-class_name",
        ),
        pytest.param(
            rx.fragment(class_name=f"foo{TEST_VAR}bar other-class"),
            [LiteralVar.create(f"{FORMATTED_TEST_VAR} other-class")],
            id="fstring-dual-class_name",
        ),
        pytest.param(
            rx.fragment(class_name=[TEST_VAR, "other-class"]),
            [Var.create([TEST_VAR, "other-class"]).join(" ")],
            id="fstring-dual-class_name",
        ),
        pytest.param(
            rx.fragment(special_props=[TEST_VAR]),
            [TEST_VAR],
            id="direct-special_props",
        ),
        pytest.param(
            rx.fragment(special_props=[LiteralVar.create(f"foo{TEST_VAR}bar")]),
            [FORMATTED_TEST_VAR],
            id="fstring-special_props",
        ),
        pytest.param(
            # custom_attrs cannot accept a Var directly as a value
            rx.fragment(custom_attrs={"href": f"{TEST_VAR}"}),
            [TEST_VAR],
            id="fstring-custom_attrs-nofmt",
        ),
        pytest.param(
            rx.fragment(custom_attrs={"href": f"foo{TEST_VAR}bar"}),
            [FORMATTED_TEST_VAR],
            id="fstring-custom_attrs",
        ),
        pytest.param(
            rx.fragment(background_color=TEST_VAR),
            [STYLE_VAR],
            id="direct-background_color",
        ),
        pytest.param(
            rx.fragment(background_color=f"foo{TEST_VAR}bar"),
            [STYLE_VAR],
            id="fstring-background_color",
        ),
        pytest.param(
            rx.fragment(style={"background_color": TEST_VAR}),
            [STYLE_VAR],
            id="direct-style-background_color",
        ),
        pytest.param(
            rx.fragment(style={"background_color": f"foo{TEST_VAR}bar"}),
            [STYLE_VAR],
            id="fstring-style-background_color",
        ),
        pytest.param(
            rx.fragment(on_blur=EVENT_CHAIN_VAR),
            [EVENT_CHAIN_VAR],
            id="direct-event-chain",
        ),
        pytest.param(
            rx.fragment(on_blur=EventState.handler),
            [],
            id="direct-event-handler",
        ),
        pytest.param(
            rx.fragment(on_blur=EventState.handler2(TEST_VAR)),  # pyright: ignore [reportCallIssue]
            [ARG_VAR, TEST_VAR],
            id="direct-event-handler-arg",
        ),
        pytest.param(
            rx.fragment(on_blur=EventState.handler2(EventState.v)),  # pyright: ignore [reportCallIssue]
            [ARG_VAR, EventState.v],
            id="direct-event-handler-arg2",
        ),
        pytest.param(
            rx.fragment(on_blur=lambda: EventState.handler2(TEST_VAR)),  # pyright: ignore [reportCallIssue]
            [ARG_VAR, TEST_VAR],
            id="direct-event-handler-lambda",
        ),
        pytest.param(
            ComponentNestedVar.create(dict_of_dict={"a": {"b": TEST_VAR}}),
            [TEST_VAR_DICT_OF_DICT],
            id="direct-dict_of_dict",
        ),
        pytest.param(
            ComponentNestedVar.create(dict_of_dict={"a": {"b": f"foo{TEST_VAR}bar"}}),
            [FORMATTED_TEST_VAR_DICT_OF_DICT],
            id="fstring-dict_of_dict",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_list=[[TEST_VAR]]),
            [TEST_VAR_LIST_OF_LIST],
            id="direct-list_of_list",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_list=[[f"foo{TEST_VAR}bar"]]),
            [FORMATTED_TEST_VAR_LIST_OF_LIST],
            id="fstring-list_of_list",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_list_of_list=[[[TEST_VAR]]]),
            [TEST_VAR_LIST_OF_LIST_OF_LIST],
            id="direct-list_of_list_of_list",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_list_of_list=[[[f"foo{TEST_VAR}bar"]]]),
            [FORMATTED_TEST_VAR_LIST_OF_LIST_OF_LIST],
            id="fstring-list_of_list_of_list",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_dict=[{"a": TEST_VAR}]),
            [TEST_VAR_LIST_OF_DICT],
            id="direct-list_of_dict",
        ),
        pytest.param(
            ComponentNestedVar.create(list_of_dict=[{"a": f"foo{TEST_VAR}bar"}]),
            [FORMATTED_TEST_VAR_LIST_OF_DICT],
            id="fstring-list_of_dict",
        ),
    ],
)
def test_get_vars(component, exp_vars):
    comp_vars = sorted(component._get_vars(), key=lambda v: v._js_expr)
    assert len(comp_vars) == len(exp_vars)
    print(comp_vars, exp_vars)
    for comp_var, exp_var in zip(
        comp_vars,
        sorted(exp_vars, key=lambda v: v._js_expr),
        strict=True,
    ):
        assert comp_var.equals(exp_var)


def test_instantiate_all_components():
    """Test that all components can be instantiated."""
    # These components all have required arguments and cannot be trivially instantiated.
    untested_components = {
        "Card",
        "Cond",
        "DebounceInput",
        "Foreach",
        "FormControl",
        "Html",
        "Icon",
        "Match",
        "Markdown",
        "MultiSelect",
        "Option",
        "Popover",
        "Radio",
        "Script",
        "Tag",
        "Tfoot",
        "Thead",
    }
    component_nested_list = [
        *RADIX_MAPPING.values(),
        *_COMPONENTS_BASE_MAPPING.values(),
        *_COMPONENTS_CORE_MAPPING.values(),
    ]
    for component_name in [
        comp_name
        for submodule_list in component_nested_list
        for comp_name in submodule_list
    ]:
        if component_name in untested_components:
            continue
        component = getattr(
            rx,
            (
                component_name
                if not isinstance(component_name, tuple)
                else component_name[1]
            ),
        )
        if isinstance(component, type) and issubclass(component, Component):
            component.create()


class InvalidParentComponent(Component):
    """Invalid Parent Component."""


class ValidComponent1(Component):
    """Test valid component."""

    _valid_children = ["ValidComponent2"]


class ValidComponent2(Component):
    """Test valid component."""


class ValidComponent3(Component):
    """Test valid component."""

    _valid_parents = ["ValidComponent2"]


class ValidComponent4(Component):
    """Test valid component."""

    _invalid_children = ["InvalidComponent"]


class InvalidComponent(Component):
    """Test invalid component."""


valid_component1 = ValidComponent1.create
valid_component2 = ValidComponent2.create
invalid_component = InvalidComponent.create
valid_component3 = ValidComponent3.create
invalid_parent = InvalidParentComponent.create
valid_component4 = ValidComponent4.create


def test_validate_valid_children():
    valid_component1(valid_component2())
    valid_component1(
        rx.fragment(valid_component2()),
    )
    valid_component1(
        rx.fragment(
            rx.fragment(
                rx.fragment(valid_component2()),
            ),
        ),
    )

    valid_component1(
        rx.cond(
            True,
            rx.fragment(valid_component2()),
            rx.fragment(
                rx.foreach(LiteralVar.create([1, 2, 3]), lambda x: valid_component2(x))
            ),
        )
    )

    valid_component1(
        rx.cond(
            True,
            valid_component2(),
            rx.fragment(
                rx.match(
                    "condition",
                    ("first", valid_component2()),
                    rx.fragment(valid_component2(rx.text("default"))),
                )
            ),
        )
    )

    valid_component1(
        rx.match(
            "condition",
            ("first", valid_component2()),
            ("second", "third", rx.fragment(valid_component2())),
            (
                "fourth",
                rx.cond(True, valid_component2(), rx.fragment(valid_component2())),
            ),
            (
                "fifth",
                "sixth",
                rx.match(
                    "nested_condition",
                    ("nested_first", valid_component2()),
                    rx.fragment(valid_component2()),
                ),
            ),
        )
    )


def test_validate_valid_parents():
    valid_component2(valid_component3())
    valid_component2(
        rx.fragment(valid_component3()),
    )
    valid_component1(
        rx.fragment(
            valid_component2(
                rx.fragment(valid_component3()),
            ),
        ),
    )

    valid_component2(
        rx.cond(
            True,
            rx.fragment(valid_component3()),
            rx.fragment(
                rx.foreach(
                    LiteralVar.create([1, 2, 3]),
                    lambda x: valid_component2(valid_component3(x)),
                )
            ),
        )
    )

    valid_component2(
        rx.cond(
            True,
            valid_component3(),
            rx.fragment(
                rx.match(
                    "condition",
                    ("first", valid_component3()),
                    rx.fragment(valid_component3(rx.text("default"))),
                )
            ),
        )
    )

    valid_component2(
        rx.match(
            "condition",
            ("first", valid_component3()),
            ("second", "third", rx.fragment(valid_component3())),
            (
                "fourth",
                rx.cond(True, valid_component3(), rx.fragment(valid_component3())),
            ),
            (
                "fifth",
                "sixth",
                rx.match(
                    "nested_condition",
                    ("nested_first", valid_component3()),
                    rx.fragment(valid_component3()),
                ),
            ),
        )
    )


def test_validate_invalid_children():
    with pytest.raises(ValueError):
        valid_component4(invalid_component())

    with pytest.raises(ValueError):
        valid_component4(
            rx.fragment(invalid_component()),
        )

    with pytest.raises(ValueError):
        rx.el.p(rx.el.p("what"))

    with pytest.raises(ValueError):
        rx.el.p(rx.el.div("what"))

    with pytest.raises(ValueError):
        rx.el.button(rx.el.button("what"))

    with pytest.raises(ValueError):
        rx.el.p(rx.el.ol(rx.el.li("what")))

    with pytest.raises(ValueError):
        rx.el.p(rx.el.ul(rx.el.li("what")))

    with pytest.raises(ValueError):
        rx.el.a(rx.el.a("what"))

    with pytest.raises(ValueError):
        valid_component2(
            rx.fragment(
                valid_component4(
                    rx.fragment(invalid_component()),
                ),
            ),
        )

    with pytest.raises(ValueError):
        valid_component4(
            rx.cond(
                True,
                rx.fragment(invalid_component()),
                rx.fragment(
                    rx.foreach(
                        LiteralVar.create([1, 2, 3]), lambda x: invalid_component(x)
                    )
                ),
            )
        )

    with pytest.raises(ValueError):
        valid_component4(
            rx.cond(
                True,
                invalid_component(),
                rx.fragment(
                    rx.match(
                        "condition",
                        ("first", invalid_component()),
                        rx.fragment(invalid_component(rx.text("default"))),
                    )
                ),
            )
        )

    with pytest.raises(ValueError):
        valid_component4(
            rx.match(
                "condition",
                ("first", invalid_component()),
                ("second", "third", rx.fragment(invalid_component())),
                (
                    "fourth",
                    rx.cond(True, invalid_component(), rx.fragment(valid_component2())),
                ),
                (
                    "fifth",
                    rx.match(
                        "nested_condition",
                        ("nested_first", invalid_component()),
                        rx.fragment(invalid_component()),
                    ),
                    invalid_component(),
                ),
            )
        )


def test_rename_props():
    """Test that _rename_props works and is inherited."""

    class C1(Component):
        tag = "C1"

        prop1: Var[str]
        prop2: Var[str]

        _rename_props = {"prop1": "renamed_prop1", "prop2": "renamed_prop2"}

    class C2(C1):
        tag = "C2"

        prop3: Var[str]

        _rename_props = {"prop2": "subclass_prop2", "prop3": "renamed_prop3"}

    c1 = C1.create(prop1="prop1_1", prop2="prop2_1")
    rendered_c1 = c1.render()
    assert 'renamed_prop1:"prop1_1"' in rendered_c1["props"]
    assert 'renamed_prop2:"prop2_1"' in rendered_c1["props"]

    c2 = C2.create(prop1="prop1_2", prop2="prop2_2", prop3="prop3_2")
    rendered_c2 = c2.render()
    assert 'renamed_prop1:"prop1_2"' in rendered_c2["props"]
    assert 'subclass_prop2:"prop2_2"' in rendered_c2["props"]
    assert 'renamed_prop3:"prop3_2"' in rendered_c2["props"]


def test_custom_component_declare_event_handlers_in_fields():
    class ReferenceComponent(Component):
        @classmethod
        def get_event_triggers(cls) -> dict[str, Any]:
            """Test controlled triggers.

            Returns:
                Test controlled triggers.
            """
            return {
                **super().get_event_triggers(),
                "on_b": input_event,
                "on_d": no_args_event_spec,
                "on_e": no_args_event_spec,
            }

    class TestComponent(Component):
        on_b: EventHandler[input_event]
        on_d: EventHandler[no_args_event_spec]
        on_e: EventHandler

    custom_component = ReferenceComponent.create()
    test_component = TestComponent.create()
    custom_triggers = custom_component.get_event_triggers()
    test_triggers = test_component.get_event_triggers()
    assert custom_triggers.keys() == test_triggers.keys()
    for trigger_name in custom_component.get_event_triggers():
        for v1, v2 in zip(
            parse_args_spec(test_triggers[trigger_name])[0],
            parse_args_spec(custom_triggers[trigger_name])[0],
            strict=True,
        ):
            assert v1.equals(v2)


def test_invalid_event_trigger():
    class TriggerComponent(Component):
        on_push: Var[bool]

        @classmethod
        def get_event_triggers(cls) -> dict[str, Any]:
            """Test controlled triggers.

            Returns:
                Test controlled triggers.
            """
            return {
                **super().get_event_triggers(),
                "on_a": no_args_event_spec,
            }

    trigger_comp = TriggerComponent.create

    # test that these do not throw errors.
    trigger_comp(on_push=True)
    trigger_comp(on_a=rx.console_log("log"))

    with pytest.raises(ValueError):
        trigger_comp(on_b=rx.console_log("log"))


@pytest.mark.parametrize(
    "tags",
    [
        ["Component"],
        ["Component", "useState"],
        [ImportVar(tag="Component")],
        [ImportVar(tag="Component"), ImportVar(tag="useState")],
        ["Component", ImportVar(tag="useState")],
    ],
)
def test_component_add_imports(tags):
    class BaseComponent(Component):
        def _get_imports(self) -> ImportDict:  # pyright: ignore [reportIncompatibleMethodOverride]
            return {}

    class Reference(Component):
        def _get_imports(self) -> ParsedImportDict:
            return imports.merge_imports(
                super()._get_imports(),
                parse_imports({"react": tags}),
                {"foo": [ImportVar(tag="bar")]},
            )

    class TestBase(Component):
        def add_imports(  # pyright: ignore [reportIncompatibleMethodOverride]
            self,
        ) -> dict[str, str | ImportVar | list[str] | list[ImportVar]]:
            return {"foo": "bar"}

    class Test(TestBase):
        def add_imports(
            self,
        ) -> dict[str, str | ImportVar | list[str] | list[ImportVar]]:
            return {"react": (tags[0] if len(tags) == 1 else tags)}

    baseline = Reference.create()
    test = Test.create()

    assert baseline._get_all_imports() == parse_imports({
        "react": tags,
        "foo": [ImportVar(tag="bar")],
    })
    assert test._get_all_imports() == baseline._get_all_imports()


def test_component_add_hooks():
    class BaseComponent(Component):
        def _get_hooks(self):
            return "const hook1 = 42"

    class ChildComponent1(BaseComponent):
        pass

    class GrandchildComponent1(ChildComponent1):
        def add_hooks(self):  # pyright: ignore [reportIncompatibleMethodOverride]
            return [
                "const hook2 = 43",
                "const hook3 = 44",
            ]

    class GreatGrandchildComponent1(GrandchildComponent1):
        def add_hooks(self):
            return [
                "const hook4 = 45",
            ]

    class GrandchildComponent2(ChildComponent1):
        def _get_hooks(self):  # pyright: ignore [reportIncompatibleMethodOverride]
            return "const hook5 = 46"

    class GreatGrandchildComponent2(GrandchildComponent2):
        def add_hooks(self):  # pyright: ignore [reportIncompatibleMethodOverride]
            return [
                "const hook2 = 43",
                "const hook6 = 47",
            ]

    assert list(BaseComponent.create()._get_all_hooks()) == ["const hook1 = 42"]
    assert list(ChildComponent1.create()._get_all_hooks()) == ["const hook1 = 42"]
    assert list(GrandchildComponent1.create()._get_all_hooks()) == [
        "const hook1 = 42",
        "const hook2 = 43",
        "const hook3 = 44",
    ]
    assert list(GreatGrandchildComponent1.create()._get_all_hooks()) == [
        "const hook1 = 42",
        "const hook2 = 43",
        "const hook3 = 44",
        "const hook4 = 45",
    ]
    assert list(GrandchildComponent2.create()._get_all_hooks()) == ["const hook5 = 46"]
    assert list(GreatGrandchildComponent2.create()._get_all_hooks()) == [
        "const hook5 = 46",
        "const hook2 = 43",
        "const hook6 = 47",
    ]
    assert list(
        BaseComponent.create(
            GrandchildComponent1.create(GreatGrandchildComponent2.create()),
            GreatGrandchildComponent1.create(),
        )._get_all_hooks(),
    ) == [
        "const hook1 = 42",
        "const hook2 = 43",
        "const hook3 = 44",
        "const hook5 = 46",
        "const hook6 = 47",
        "const hook4 = 45",
    ]
    assert list(
        Fragment.create(
            GreatGrandchildComponent2.create(),
            GreatGrandchildComponent1.create(),
        )._get_all_hooks()
    ) == [
        "const hook5 = 46",
        "const hook2 = 43",
        "const hook6 = 47",
        "const hook1 = 42",
        "const hook3 = 44",
        "const hook4 = 45",
    ]


def test_component_add_custom_code():
    class BaseComponent(Component):
        def _get_custom_code(self):
            return "const custom_code1 = 42"

    class ChildComponent1(BaseComponent):
        pass

    class GrandchildComponent1(ChildComponent1):
        def add_custom_code(self):
            return [
                "const custom_code2 = 43",
                "const custom_code3 = 44",
            ]

    class GreatGrandchildComponent1(GrandchildComponent1):
        def add_custom_code(self):
            return [
                "const custom_code4 = 45",
            ]

    class GrandchildComponent2(ChildComponent1):
        def _get_custom_code(self):  # pyright: ignore [reportIncompatibleMethodOverride]
            return "const custom_code5 = 46"

    class GreatGrandchildComponent2(GrandchildComponent2):
        def add_custom_code(self):
            return [
                "const custom_code2 = 43",
                "const custom_code6 = 47",
            ]

    assert BaseComponent.create()._get_all_custom_code() == {
        "const custom_code1 = 42": None
    }
    assert ChildComponent1.create()._get_all_custom_code() == {
        "const custom_code1 = 42": None
    }
    assert GrandchildComponent1.create()._get_all_custom_code() == {
        "const custom_code1 = 42": None,
        "const custom_code2 = 43": None,
        "const custom_code3 = 44": None,
    }
    assert GreatGrandchildComponent1.create()._get_all_custom_code() == {
        "const custom_code1 = 42": None,
        "const custom_code2 = 43": None,
        "const custom_code3 = 44": None,
        "const custom_code4 = 45": None,
    }
    assert GrandchildComponent2.create()._get_all_custom_code() == {
        "const custom_code5 = 46": None
    }
    assert GreatGrandchildComponent2.create()._get_all_custom_code() == {
        "const custom_code2 = 43": None,
        "const custom_code5 = 46": None,
        "const custom_code6 = 47": None,
    }
    assert BaseComponent.create(
        GrandchildComponent1.create(GreatGrandchildComponent2.create()),
        GreatGrandchildComponent1.create(),
    )._get_all_custom_code() == {
        "const custom_code1 = 42": None,
        "const custom_code2 = 43": None,
        "const custom_code3 = 44": None,
        "const custom_code4 = 45": None,
        "const custom_code5 = 46": None,
        "const custom_code6 = 47": None,
    }
    assert Fragment.create(
        GreatGrandchildComponent2.create(),
        GreatGrandchildComponent1.create(),
    )._get_all_custom_code() == {
        "const custom_code1 = 42": None,
        "const custom_code2 = 43": None,
        "const custom_code3 = 44": None,
        "const custom_code4 = 45": None,
        "const custom_code5 = 46": None,
        "const custom_code6 = 47": None,
    }


def test_component_add_hooks_var():
    class HookComponent(Component):
        def add_hooks(self):
            return [
                "const hook3 = useRef(null)",
                "const hook1 = 42",
                Var(
                    _js_expr="useEffect(() => () => {}, [])",
                    _var_data=VarData(
                        hooks={
                            "const hook2 = 43": None,
                            "const hook3 = useRef(null)": None,
                        },
                        imports={"react": [ImportVar(tag="useEffect")]},
                    ),
                ),
                Var(
                    _js_expr="const hook3 = useRef(null)",
                    _var_data=VarData(imports={"react": [ImportVar(tag="useRef")]}),
                ),
            ]

    assert list(HookComponent.create()._get_all_hooks()) == [
        "const hook3 = useRef(null)",
        "const hook1 = 42",
        "const hook2 = 43",
        "useEffect(() => () => {}, [])",
    ]
    imports = HookComponent.create()._get_all_imports()
    assert len(imports) == 1
    assert "react" in imports
    assert len(imports["react"]) == 2
    assert ImportVar(tag="useRef") in imports["react"]
    assert ImportVar(tag="useEffect") in imports["react"]


class _HookReader(Component):
    """Reads ``value`` through a prop and ``added`` through an ``add_hooks`` Var."""

    tag = "HookReader"

    value: Var[int]

    added: Var[int] = field(default=Var(_js_expr="0"), is_javascript_property=False)

    def add_hooks(self):
        return [Var(f"const read_{self.added!s} = {self.added}")]


def _assert_declared_before_use(rendered: str, names: str):
    """Assert that every name a hook line reads is declared on an earlier line.

    Args:
        rendered: The rendered hooks.
        names: A regex matching the declared names to check.
    """
    declared = set()
    for line in filter(None, (line.strip() for line in rendered.splitlines())):
        target = re.match(r"const (\w+) =", line)
        # A string literal names the state; only an identifier reads it.
        rhs = re.sub(r'"[^"]*"', "", line[target.end() :] if target else line)
        assert set(re.findall(names, rhs)) <= declared, line
        if target:
            declared.add(target.group(1))


def test_hooks_render_after_the_state_hook_they_read(test_state: type[TestState]):
    """A prop hook and an added hook that read one state share its declaration."""
    num = Var.create(test_state.num)
    derived = Var(
        _js_expr="derived",
        _var_data=VarData(
            hooks={f"const derived = {num!s} + 1": num._get_all_var_data()}
        ),
    )

    reader = _HookReader.create(value=derived, added=num)
    _assert_declared_before_use(
        _render_hooks(reader._get_all_hooks()),
        rf"\b{test_state.get_name()}\b|\bderived\b",
    )


@pytest.mark.parametrize("seed", range(25))
def test_hooks_render_after_their_dependencies(seed: int):
    """Random hook graphs, read across a random tree, render dependencies first.

    Args:
        seed: The seed for the random graph and tree.
    """
    rng = random.Random(seed)
    hook_vars: list[Var] = []
    for i in range(8):
        deps = rng.sample(hook_vars, min(len(hook_vars), rng.randint(0, 3)))
        expr = " + ".join(str(dep) for dep in deps) or "0"
        hook_vars.append(
            Var(
                _js_expr=f"h{i}",
                _var_data=VarData(
                    hooks={
                        f"const h{i} = {expr}": VarData.merge(
                            *(dep._get_all_var_data() for dep in deps)
                        )
                    }
                ),
            )
        )

    def tree(depth: int) -> Component:
        children = [tree(depth - 1) for _ in range(rng.randint(0, 2) if depth else 0)]
        return _HookReader.create(
            *children, value=rng.choice(hook_vars), added=rng.choice(hook_vars)
        )

    _assert_declared_before_use(_render_hooks(tree(3)._get_all_hooks()), r"\bh\d+\b")


def test_add_style_embedded_vars(test_state: type[TestState]):
    """Test that add_style works with embedded vars when returning a plain dict.

    Args:
        test_state: A test state.
    """
    v0 = LiteralVar.create("parent")._replace(
        merge_var_data=VarData(hooks={"useParent": None}),
    )
    v1 = rx.color("plum", 10)
    v2 = LiteralVar.create("text")._replace(
        merge_var_data=VarData(hooks={"useText": None}),
    )

    class ParentComponent(Component):
        def add_style(self):
            return Style({
                "fake_parent": v0,
            })

    class StyledComponent(ParentComponent):
        tag = "StyledComponent"

        def add_style(self):  # pyright: ignore [reportIncompatibleMethodOverride]
            return {
                "color": v1,
                "fake": v2,
                "margin": f"{test_state.num}%",
            }

    page = rx.vstack(StyledComponent.create())
    page = page._add_style_recursive(Style())

    assert (
        f'const {test_state.get_name()} = useStateContext("{test_state.get_full_name()}", ["num{FIELD_MARKER}"])'
        in page._get_all_hooks_internal()
    )
    assert any(
        import_var.tag == "useStateContext"
        for import_var in page._get_all_imports()["$/utils/context-registry"]
    )
    assert "useText" in page._get_all_hooks_internal()
    assert "useParent" in page._get_all_hooks_internal()
    assert (
        str(page).count(
            f'css:({{ ["fakeParent"] : "parent", ["color"] : "var(--plum-10)", ["fake"] : "text", ["margin"] : ({test_state.get_name()}.num{FIELD_MARKER}+"%") }})'
        )
        == 1
    )


def test_add_style_foreach():
    class StyledComponent(Component):
        tag = "StyledComponent"
        ix: Var[int]

        def add_style(self):
            return Style({"color": "red"})

    page = rx.vstack(rx.foreach(Var.range(3), lambda i: StyledComponent.create(i)))
    page = page._add_style_recursive(Style())

    # Expect only a single child of the foreach on the python side
    assert len(page.children[0].children) == 1

    # Expect the style to be added to the child of the foreach
    assert 'css:({ ["color"] : "red" })' in str(page.children[0].children[0])

    # Expect only one instance of this CSS dict in the rendered page
    assert str(page).count('css:({ ["color"] : "red" })') == 1


class TriggerState(rx.State):
    """Test state with event handlers."""

    @rx.event
    def do_something(self):
        """Sample event handler."""


@pytest.mark.parametrize(
    ("component", "output"),
    [
        (rx.box(rx.text("random text")), False),
        (
            rx.box(rx.text("random text", on_blur=rx.console_log("log"))),
            False,
        ),
        (
            rx.box(
                rx.text("random text", on_blur=TriggerState.do_something),
                rx.text(
                    "random text",
                    on_blur=Var(_js_expr="toggleColorMode").to(EventChain),
                ),
            ),
            True,
        ),
        (
            rx.box(
                rx.text("random text", on_blur=rx.console_log("log")),
                rx.text(
                    "random text",
                    on_blur=Var(_js_expr="toggleColorMode").to(EventChain),
                ),
            ),
            False,
        ),
        (
            rx.box(rx.text("random text", on_blur=TriggerState.do_something)),
            True,
        ),
        (
            rx.box(
                rx.text(
                    "random text",
                    on_blur=[rx.console_log("log"), rx.window_alert("alert")],
                ),
            ),
            False,
        ),
        (
            rx.box(
                rx.text(
                    "random text",
                    on_blur=[rx.console_log("log"), TriggerState.do_something],
                ),
            ),
            True,
        ),
        (
            rx.box(
                rx.text(
                    "random text",
                    on_blur=lambda: TriggerState.do_something,
                ),
            ),
            True,
        ),
    ],
)
def test_has_state_event_triggers(component, output):
    assert component._has_stateful_event_triggers() == output


class SpecialComponent(Box):
    """A special component with custom attributes."""

    data_prop: Var[str]
    aria_prop: Var[str]


@pytest.mark.parametrize(
    ("component_kwargs", "exp_custom_attrs", "exp_style"),
    [
        (
            {"data_test": "test", "aria_test": "test"},
            {"data-test": "test", "aria-test": "test"},
            {},
        ),
        (
            {"data-test": "test", "aria-test": "test"},
            {"data-test": "test", "aria-test": "test"},
            {},
        ),
        (
            {"data_foo_bar": "test", "data-fooBaz": "test"},
            {"data-foo-bar": "test", "data-foo-baz": "test"},
            {},
        ),
        (
            {"custom_attrs": {"data-existing": "test"}, "data_new": "test"},
            {"data-existing": "test", "data-new": "test"},
            {},
        ),
        (
            {"data_test": "test", "data_prop": "prop"},
            {"data-test": "test"},
            {},
        ),
        (
            {"aria_test": "test", "aria_prop": "prop"},
            {"aria-test": "test"},
            {},
        ),
    ],
)
def test_special_props(component_kwargs, exp_custom_attrs, exp_style):
    """Test that data_ and aria_ special props are correctly added to the component.

    Args:
        component_kwargs: The component kwargs.
        exp_custom_attrs: The expected custom attributes.
        exp_style: The expected style.
    """
    component = SpecialComponent.create(**component_kwargs)
    assert component.custom_attrs == exp_custom_attrs
    assert component.style == exp_style
    for prop in SpecialComponent.get_props():
        if prop in component_kwargs:
            assert getattr(component, prop)._var_value == component_kwargs[prop]


def test_custom_attrs_render_data_and_aria_names_verbatim():
    """Test that data-* and aria-* names with an underscore render as they are."""
    component = rx.el.a(custom_attrs={"data-url_code": "en", "aria-x_y": "z"})
    assert component.render()["props"] == ['"aria-x_y":"z"', '"data-url_code":"en"']


def test_ref():
    """Test that the ref prop is correctly added to the component."""
    custom_ref = Var("custom_ref")
    ref_component = rx.box(ref=custom_ref)
    assert ref_component._render().props["ref"].equals(custom_ref)

    id_component = rx.box(id="custom_id")
    assert id_component._render().props["ref"].equals(Var("ref_custom_id"))

    assert "ref" not in rx.box()._render().props


_SETATTR_DEPRECATION = call(
    feature_name="Setting attributes on a created component",
    reason="Build a modified copy with copy_with() instead",
    deprecation_version="0.11.1",
    removal_version="1.0",
)


def test_setting_attribute_on_created_component_is_deprecated():
    """A write to a created component warns, applies, and drops its render cache."""
    c = rx.box()
    assert c.render()["props"] == []
    with patch("reflex_base.utils.console.deprecate") as deprecate:
        c.id = "changed"
    assert deprecate.call_args_list == [_SETATTR_DEPRECATION]
    assert c.id == "changed"
    assert c.render()["props"] == ['id:"changed"', "ref:ref_changed"]


def test_set_updates_a_created_component_in_place():
    """``set`` keeps its in-place behavior during the deprecation."""
    c = rx.box()
    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert c.set(id="a", class_name="b") is c
    assert deprecate.call_args_list == [_SETATTR_DEPRECATION, _SETATTR_DEPRECATION]
    assert (c.id, c.class_name) == ("a", "b")


def test_children_is_tuple_after_create():
    """Children should be stored as an immutable tuple."""
    c = rx.box(rx.text("a"), rx.text("b"))
    assert isinstance(c.children, tuple)
    assert not hasattr(c.children, "append")


def test_copy_with_returns_new_frozen_instance():
    """``copy_with`` returns a new frozen instance with overrides applied."""
    a = rx.box(rx.text("a"), id="orig")
    b = a.copy_with(id="new")
    assert a is not b
    assert a.id == "orig"
    assert b.id == "new"
    assert a.children is b.children
    assert b._frozen


def test_copy_with_drops_render_caches():
    """``copy_with`` drops render-path caches that may depend on replaced fields."""
    a = rx.box()
    a.render()
    assert "_cached_render_result" in a.__dict__
    b = a.copy_with(id="x")
    assert "_cached_render_result" not in b.__dict__


def test_copy_with_coerces_children_list_to_tuple():
    """``copy_with(children=[...])`` should coerce the iterable to a tuple."""
    a = rx.box()
    b = a.copy_with(children=[rx.text("x")])
    assert isinstance(b.children, tuple)
    assert len(b.children) == 1


def test_set_coerces_children_list_to_tuple():
    """Setting children, through ``set`` or an attribute, stores a tuple."""
    child = rx.text("x")
    c = rx.box()
    with patch("reflex_base.utils.console.deprecate"):
        c.set(children=[child])
        assert c.children == (child,)
        c.children = [child, child]  # pyright: ignore[reportAttributeAccessIssue]
    assert c.children == (child, child)


def test_cache_writes_allowed_on_frozen():
    """Cache attribute writes should bypass the freeze guard."""
    c = rx.box(rx.text("a"))
    # These populate the various caches and would raise if blocked.
    c.render()
    c._get_imports()
    c._get_hooks_internal()
    list(c._get_vars())


def test_cached_property_on_frozen_component():
    """``cached_property`` should work on frozen components via __dict__ writes."""
    c = rx.box(rx.text("a"))
    result1 = c._get_component_prop_property
    result2 = c._get_component_prop_property
    assert result1 is result2
    assert "_get_component_prop_property" in c.__dict__


def test_unsafe_create_returns_frozen():
    """``Bare`` (uses ``_unsafe_create``) returns a frozen instance."""
    assert Bare.create("hello")._frozen


def test_add_hooks_writing_to_its_component_is_deprecated():
    """A hook that writes to its frozen component warns, like any other write."""

    class HookMutator(Component):
        tag = "HookMutator"

        callback: Var[Any] = field(default=LiteralVar.create(None))

        def add_hooks(self):
            self.callback = Var(_js_expr="generatedCallback")
            return ["function generatedCallback(){ return true; }"]

    c = HookMutator.create()
    with patch("reflex_base.utils.console.deprecate") as deprecate:
        c._get_added_hooks()
    assert deprecate.call_args_list == [_SETATTR_DEPRECATION]


def test_add_style_recursive_no_op_returns_self():
    """A recursive style pass with no addition and no child change returns ``self``."""

    class NoStyleComponent(Component):
        tag = "NoStyleComponent"

    parent = NoStyleComponent.create(NoStyleComponent.create())
    result = parent._add_style_recursive({})
    assert result is parent


def test_bare_add_style_recursive_threads_var_components():
    """A styled embedded component reachable via ``Var._var_data.components`` is rethreaded."""

    class StyledEmbedded(Component):
        tag = "StyledEmbedded"

        def add_style(self):
            return Style({"color": "red"})

    embedded = StyledEmbedded.create()
    contents = Var(
        _js_expr="value",
        _var_type=str,
        _var_data=VarData(components=[embedded]),
    )
    bare = Bare.create(contents)
    result = bare._add_style_recursive({})

    assert result is not bare
    assert isinstance(result, Bare)
    assert isinstance(result.contents, Var)
    new_var_data = result.contents._var_data
    assert new_var_data is not None
    new_components = new_var_data.components
    assert new_components
    rebuilt_embedded = new_components[0]
    assert rebuilt_embedded is not embedded
    assert isinstance(rebuilt_embedded, Component)
    assert rebuilt_embedded.render()["props"] == ['css:({ ["color"] : "red" })']
    assert embedded.render()["props"] == []


def test_component_equality_compares_fields():
    """``BaseComponent.__eq__`` must compare field values, not just class identity.

    HTML ``Element`` subclasses (``rx.box`` etc.) override ``__eq__`` to compare by
    tag only, so this test uses a plain ``Component`` subclass to exercise the
    base implementation.
    """

    class EqProbe(Component):
        tag = "EqProbe"
        label: str = ""

    class OtherProbe(Component):
        tag = "OtherProbe"
        label: str = ""

    a = EqProbe.create(label="x")
    b = EqProbe.create(label="x")
    c = EqProbe.create(label="y")

    assert a == b
    assert a != c

    parent_same = EqProbe.create(EqProbe.create(label="leaf"), label="root")
    parent_other = EqProbe.create(EqProbe.create(label="leaf"), label="root")
    parent_diff = EqProbe.create(EqProbe.create(label="other"), label="root")
    assert parent_same == parent_other
    assert parent_same != parent_diff

    assert EqProbe.create() != OtherProbe.create()
    assert EqProbe.create() != "not a component"


def test_component_equality_handles_var_fields():
    """``BaseComponent.__eq__`` must not raise when a field holds a Var.

    ``Var.__eq__`` returns a ``BooleanVar``; bool-ifying that raises
    ``VarTypeError``. Equality has to compare Vars structurally (via
    ``Var.equals``) and walk containers element-wise so list/dict fields that
    hold Vars don't trip up the default container ``__eq__``.
    """

    class VarState(BaseState):
        text: str = "hi"

    class VarProbe(Component):
        tag = "VarProbe"
        label: str = ""
        items: list = []
        meta: dict = {}

    same_a = VarProbe.create(label=VarState.text)
    same_b = VarProbe.create(label=VarState.text)
    different = VarProbe.create(label="literal")
    assert same_a == same_b
    assert same_a != different

    list_a = VarProbe.create(items=[VarState.text])
    list_b = VarProbe.create(items=[VarState.text])
    assert list_a == list_b

    dict_a = VarProbe.create(meta={"k": VarState.text})
    dict_b = VarProbe.create(meta={"k": VarState.text})
    assert dict_a == dict_b


def test_deepcopy_drops_stale_render_cache() -> None:
    """A deep-copied component drops render caches and supports copied children."""
    original = Fragment.create()
    original.render()  # populate _cached_render_result with no children

    clone = copy.deepcopy(original)
    assert "_cached_render_result" not in vars(clone)
    assert clone._frozen
    clone = clone.copy_with(children=(*clone.children, Bare.create("page-content")))

    assert len(clone.render()["children"]) == 1
    # The original must be untouched (independent deep copy).
    assert original.render()["children"] == []


def test_deepcopy_produces_independent_children() -> None:
    """Deep copy produces independent child components and keeps them frozen."""
    original = Fragment.create(Bare.create(contents="a"))
    clone = copy.deepcopy(original)
    assert clone.children[0] is not original.children[0]
    assert clone.children[0]._frozen
    clone = clone.copy_with(children=(*clone.children, Bare.create("b")))

    assert len(original.children) == 1
    assert len(clone.children) == 2


def test_get_all_hooks_internal_does_not_mutate_hooks_cache():
    """Collecting subtree hooks must not pollute each node's own hooks cache."""
    child = Box.create(id="hooks_cache_child")
    parent = Box.create(child, id="hooks_cache_parent")

    parent_own_hooks = dict(parent._get_hooks_internal())
    child_own_hooks = dict(child._get_hooks_internal())
    combined = parent._get_all_hooks_internal()

    # The subtree collection includes both nodes' hooks.
    for hook in (*parent_own_hooks, *child_own_hooks):
        assert hook in combined

    # The parent's per-node cache must not absorb the child's hooks.
    assert dict(parent._get_hooks_internal()) == parent_own_hooks
    # And repeated collection yields the same result.
    assert parent._get_all_hooks_internal() == combined


def test_set_props_iteration_skips_unset_props_and_keeps_defaults():
    """Only set props and class defaults are visited, in declaration order."""

    class DefaultedProps(Component):
        first: Var[str]
        second: Var[str] = LiteralVar.create("second-default")
        third: Var[str]

    component = DefaultedProps._create(children=(), third="set")
    assert [(prop, str(value)) for prop, value in component._iter_set_props()] == [
        ("second", '"second-default"'),
        ("third", '"set"'),
    ]
    assert [str(var) for var in component._get_vars()] == ['"second-default"', '"set"']
    assert {prop: str(value) for prop, value in component._render().props.items()} == {
        "second": '"second-default"',
        "third": '"set"',
    }
    assert "first" not in vars(component)


def test_ref_hook_registers_through_state_helper():
    """Id refs register through a hook instead of writing ``refs`` during render."""
    component = Box.create(id="my-box")

    hook = component._get_ref_hook()

    assert hook is not None
    assert str(hook) == 'const ref_my_box = useRegisteredRef("ref_my_box");'
    hook_imports = component._get_hooks_imports()
    assert list(hook_imports["$/utils/state"]) == [ImportVar(tag="useRegisteredRef")]
    assert "react" not in hook_imports
