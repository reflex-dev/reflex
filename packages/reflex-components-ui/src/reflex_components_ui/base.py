"""The base class of the rx.ui components."""

from __future__ import annotations

import dataclasses
import functools
import json
import types
import typing
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base import breakpoints
from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.dynamic import is_rendering_dynamic_component
from reflex_base.components.tags import CommonTag
from reflex_base.constants.base import Dirs
from reflex_base.constants.compiler import SPECIAL_ATTRS
from reflex_base.plugins import get_plugin
from reflex_base.style import media_query
from reflex_base.utils import format
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.imports import ImportDict, ImportVar, ParsedImportDict
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.object import ObjectVar
from reflex_base.vars.sequence import ArrayVar, LiteralStringVar
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.cond import Cond
from reflex_components_core.core.foreach import Foreach

from reflex_components_ui._ui_sdk_parts import SDK_PARTS
from reflex_components_ui.constants import UI_SDK_REACT, WEB_DIR
from reflex_components_ui.event import value_only
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.props import literal_value
from reflex_components_ui.style import (
    LAYOUT_PROPS,
    ComponentStyles,
    Merged,
    StyleError,
    merge,
)
from reflex_components_ui.style.emit import Emitted, emit, inline
from reflex_components_ui.style.lower import EMPTY, explains, suggest
from reflex_components_ui.style.merge import over, spread
from reflex_components_ui.themes import (
    Theme,
    ThemeStyles,
    check_option,
    color_scheme_styles,
    radius_styles,
)
from reflex_components_ui.ui_sdk_theme import theme_tokens

MISSING_PLUGIN_ERROR = (
    "rx.ui components need rx.plugins.UIPlugin() in rxconfig.py plugins."
)

# What starts a keyword argument that is never a style: an event trigger, or
# an attribute that is passed to the element as it is.
_NOT_A_STYLE = ("on_", *SPECIAL_ATTRS)


# What renders an element with the ids its scope gives it, and its module.
SCOPED = "ReflexUIScoped"
SCOPED_ID = f"$/{WEB_DIR}/scoped-id.js"


def scope_ids(component: Component, ids: Mapping[str, str]) -> None:
    """Set props of an element from the id of the scope it is rendered in.

    The id comes from React's ``useId`` in the component that owns the
    scope: the same on the server and in the browser, and one of its own for
    each instance a page renders, each row of a list included, whichever
    component renders the element.

    Args:
        component: The element. An rx.ui component renders through the
            scope when it renders; another component, such as the native
            input of a form control, is made to now.
        ids: Each prop to set, and what follows the id in it.
    """
    if isinstance(component, UIComponent):
        component._scoped_ids = {**component._scoped_ids, **ids}
        return
    attrs = component.custom_attrs
    if "rxAs" not in attrs:
        imports = (
            {component.library: [component.import_var]}
            if component.library is not None
            else None
        )
        attrs["rxAs"] = Var(
            _js_expr=component._render().name, _var_data=VarData(imports=imports)
        )
        component.tag, component.library, component.alias = SCOPED, SCOPED_ID, None
        # The original import stays on rxAs; the scope is a named export.
        component.is_default = False
    attrs["rxIds"] = {**typing.cast(Mapping[str, str], attrs.get("rxIds", {})), **ids}


def own_scope(component: UIComponent) -> None:
    """Give an element a scope of its own, which what it renders reads.

    Args:
        component: The element.
    """
    component._owns_scope = True


def _consulted(styles: Mapping[str, Any]) -> dict[str, None]:
    """Find the props a style table reads.

    Args:
        styles: The style table of a component, or of one of its parts.

    Returns:
        The names of the props, as the keys of a dict to keep their order.
    """
    props: dict[str, None] = dict.fromkeys(styles.get("variants", ()))
    for compound in styles.get("compound", ()):
        props.update(dict.fromkeys(compound["props"]))
    for part in styles.get("parts", {}).values():
        props.update(_consulted(part))
    return props


def _choices(annotation: Any) -> tuple[str, ...] | None:
    """Find the values a prop takes when its type is a literal of strings.

    Args:
        annotation: The type of the prop, such as ``Var[Responsive[Literal[...]]]``.

    Returns:
        The values, or None when the prop takes anything else too.
    """
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is Literal:
        return args if all(arg.__class__ is str for arg in args) else None
    if origin is Var:
        return _choices(args[0])
    if origin in (typing.Union, types.UnionType):
        # A value per breakpoint is a dict of the same values.
        found = None
        for arg in args:
            if typing.get_origin(arg) is breakpoints.Breakpoints:
                continue
            choices = _choices(arg)
            if choices is None:
                return None
            found = choices if found is None else (*found, *choices)
        return found
    return None


def _join_class_names(first: Any, second: Any) -> Any:
    """Join the class names of two elements that render as one.

    Args:
        first: The class names of one, or None.
        second: The class names of the other, or None.

    Returns:
        Both, separated by a space.
    """
    if first is None:
        return second
    if second is None:
        return first
    first, second = LiteralVar.create(first), LiteralVar.create(second)
    if isinstance(first, LiteralStringVar) and isinstance(second, LiteralStringVar):
        return LiteralVar.create(f"{first._var_value} {second._var_value}".strip())
    return Var(
        f'({first!s}) + " " + ({second!s})',
        _var_type=str,
        _var_data=VarData.merge(first._get_all_var_data(), second._get_all_var_data()),
    )


def _chain_handlers(first: Any, second: Any) -> Var:
    """Run two handlers of one event of two elements that render as one.

    As Radix's Slot does, the first runs before the second, and its result is
    the result of both.

    Args:
        first: The handler that runs first.
        second: The handler that runs after it.

    Returns:
        A handler that runs both.
    """
    first, second = LiteralVar.create(first), LiteralVar.create(second)
    return Var(
        f"((...args) => {{ const result = ({first!s})(...args); "
        f"({second!s})(...args); return result; }})",
        _var_data=VarData.merge(first._get_all_var_data(), second._get_all_var_data()),
    )


def _renders_ref(component: Component) -> bool:
    """Whether a component renders a ref, given as a prop or made for its id.

    An element with ``as_child`` renders the ref of the child it is rendered
    as, and that child may be one too.

    Args:
        component: The component.

    Returns:
        Whether its tag has a ref.
    """
    while component.ref is None and component.get_ref() is None:
        if not isinstance(component, UIComponent) or component._slot is None:
            return False
        component = component._slot
    return True


def _responsive(style: breakpoints.Breakpoints) -> dict[str, Any]:
    """Read a whole style given per breakpoint as blocks under media queries.

    Args:
        style: The styles of each breakpoint.

    Returns:
        One style: what applies everywhere, then a block per breakpoint.
    """
    names = breakpoints.breakpoint_names
    blocks: dict[str, Any] = {}
    for breakpoint, block in style.items():
        if breakpoint == "initial":
            blocks = {**block, **blocks}
        else:
            width = (
                breakpoints.breakpoints_values[names.index(breakpoint)]
                if breakpoint in names
                else breakpoint
            )
            blocks[media_query(width)] = block
    return blocks


def _combine(styles: list[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Write the styles of an element over each other, in the order given.

    A key replaces the same key, as it does in the ``style`` of any Reflex
    component, and moves to the end: what is written last wins over a
    shorthand or a longhand written before it.

    Args:
        styles: The styles as written, at least one.

    Returns:
        One style holding them all.
    """
    if len(styles) == 1:
        return styles[0]
    combined = dict(styles[0])
    for style in styles[1:]:
        for key, value in style.items():
            combined.pop(key, None)
            combined[key] = value
    return combined


@functools.cache
def _public_names() -> dict[type, str]:
    """Name each component class as an app creates it, in rx.ui.

    A class an app creates by several names, such as ``text_field`` and
    ``text_field.root``, is named by the one that spells its class name, else
    by the shortest.

    Returns:
        The name, such as ``rx.ui.text.em``, by class.
    """
    import reflex_components_ui

    names: dict[type, list[str]] = {}
    for name in reflex_components_ui.__all__:
        value = getattr(reflex_components_ui, name)
        factories: list[tuple[str, Any]] = []
        if isinstance(value, types.MethodType):
            factories.append((name, value))
        elif isinstance(value, ComponentNamespace):
            if callable(value):
                factories.append((name, value.__call__))
            factories.extend(
                (f"{name}.{member}", getattr(value, member))
                for member in dir(value)
                if not member.startswith("_")
                and isinstance(getattr(value, member), types.MethodType)
            )
        for public, factory in factories:
            owner = getattr(factory, "__self__", None)
            if isinstance(owner, type):
                names.setdefault(owner, []).append(public)
    return {
        cls: "rx.ui." + _preferred(format.to_snake_case(cls.__name__), candidates)
        for cls, candidates in names.items()
    }


def _preferred(snake: str, candidates: list[str]) -> str:
    """Choose the name of a class among those an app creates it by.

    Args:
        snake: The class name in snake_case.
        candidates: The names, such as ``text_field.root``.

    Returns:
        The one that spells the class name, else the shortest.
    """
    return min(
        candidates,
        key=lambda public: (public.replace(".", "_") != snake, len(public), public),
    )


class UIComponent(Component):
    """A component that renders a plain element styled through StyleX.

    No library is imported: the element's styles are declared in the module
    that renders it, where the StyleX compiler folds them into class names.

    A subclass declares its props as fields. A prop its style table reads
    selects a variant, and a prop named after a layout prop, such as ``gap``,
    is lowered to styles: neither reaches the element as an attribute. Any
    other keyword argument is a CSS property.

    A subclass that renders one HTML element lists the element class of
    ``reflex_components_core.el`` after this one, which gives it the
    attributes of its tag as props. Two fields change the element itself:
    ``as_`` names the tag, and ``as_child`` renders the only child in place of
    the element, with the styles, attributes and event handlers of both.
    """

    tag = "div"

    _is_tag_in_global_scope: ClassVar[bool] = True

    # The component's own look: the look of Radix Themes.
    styles: ClassVar[ComponentStyles] = {}

    # The component's look under UI SDK's look, where UI SDK's stylesheet has
    # none for its element: a native control, or a component UI SDK lacks.
    # Without it, the element has the look of its `data-slot` there.
    ui_sdk_styles: ClassVar[ComponentStyles | None] = None

    # Whether the table is no look but what the element is, such as the
    # layout of a flex: it applies under every look.
    _look_free: ClassVar[bool] = False

    # What the element does whatever its look, under another look than
    # Radix's, whose table has it already: such as an indicator as wide as
    # the value of a progress bar. The table of the look goes over it.
    _structure: ClassVar[ComponentStyles | None] = None

    # The `data-slot` UI SDK's stylesheet and an app's own styles select the
    # element by, under a look other than Radix's. A part of UI SDK says its
    # own.
    _ui_slot: ClassVar[str | None] = None

    # The tags the `as_` prop renders. Any other value renders the tag of the
    # component, as Radix Themes falls back to its default.
    _as_tags: ClassVar[frozenset[str]] = frozenset()

    # The name an app creates an element by that it does not create alone,
    # such as the textarea of ``text_area``, for its errors.
    _named_as: ClassVar[str | None] = None

    # Whether an rx.ui child rendered in place of the element has its styles
    # merged into the ones of the element. Otherwise each declares its own,
    # and the child has the class names of both.
    _merges_slot: ClassVar[bool] = True

    # Whether a `radius` field is the radius of the element itself, applied
    # as a theme. A theme element has the option for what is inside it.
    _own_radius: ClassVar[bool] = True

    # The values the element is controlled by, which a change it reports asks
    # to change. Each is the field, the props of the value and of the
    # callback as rendered, and the event trigger of the change. Bound to
    # state and given a handler of its change, the element is shown the value
    # it last reported until the state sends one back, each value on its own:
    # see `scoped-id.js`. Without a handler, it shows the state's value alone.
    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = ()

    # The kind of native control the element is to UI SDK's agent bridge,
    # which sees only the components UI SDK gives a behaviour: with the
    # bridge on, the element is rendered as a part of a primitive of that
    # kind, which an agent reads and changes. See `agent-controls.js`.
    _agent_control: ClassVar[str | None] = None

    slots: Var[Mapping[str, Any]] = field(
        is_javascript_property=False,
        doc=(
            "The style of the elements inside this one, by their slot, such as "
            '{"select-item": {"background_color": {"[data-highlighted]": "teal"}}}: '
            "over the style the app gives a slot, under an element's own."
        ),
    )

    # How the stubs type the style: the properties and keywords of CSS.
    _pyi_overwrite_types: ClassVar[dict[str, str]] = {
        "style": (
            "Sequence[StyleProps] | StyleProps | Var[Mapping[str, Any]] "
            "| Breakpoints | None"
        ),
        "slots": "Mapping[str, StyleProps] | None",
    }
    _pyi_imports: ClassVar[dict[str, list[str]]] = {
        "reflex_components_ui.event": ["ChangeDetails"],
        "reflex_components_ui.style": ["StyleProps"],
    }

    @classmethod
    @functools.cache
    def _display_name(cls) -> str:
        """Get the name an app refers to the component by.

        Returns:
            The name, such as ``rx.ui.box`` or ``rx.ui.text.em``. The rx
            component of the same name drops ``.ui``. An element an app
            does not create by name is named after the component it is part
            of, or else after its class.
        """
        public = _public_names().get(cls)
        if public is not None:
            return public
        return f"rx.ui.{cls._named_as or format.to_snake_case(cls.__name__)}"

    @classmethod
    @functools.cache
    def _style_props(cls) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Get the props that are read as styles rather than rendered.

        Returns:
            The fields that are layout props, and the props the style table
            selects variants by.
        """
        variants = _consulted(cls.styles)
        # A prop the style table reads is a variant whatever its name: the
        # `align` of text is not the `align` of a flex container.
        layout_props = LAYOUT_PROPS.intersection(cls.get_fields()).difference(variants)
        return tuple(sorted(layout_props)), tuple(variants)

    @classmethod
    @functools.cache
    def _literal_props(cls) -> dict[str, tuple[str, ...]]:
        """Get the props read as styles, or as the tag, that take listed values.

        Returns:
            The values of each such prop. The accent color is not one: its
            error is the one of a theme.
        """
        layout_props, variants = cls._style_props()
        fields = cls.get_fields()
        literals = {}
        for prop in (*layout_props, *variants, "as_"):
            if prop in fields and prop != "color_scheme":
                choices = _choices(fields[prop].annotated_type)
                if choices is not None:
                    literals[prop] = choices
        return literals

    @classmethod
    @functools.cache
    def _layout_defaults(cls) -> dict[str, Any]:
        """Get the layout props an element has without being given them.

        Returns:
            The default of each layout prop whose field has one.
        """
        layout_props, _ = cls._style_props()
        fields = cls.get_fields()
        return {
            prop: fields[prop].default_value()
            for prop in layout_props
            if prop in cls._get_defaulted_props()
        }

    @classmethod
    def _given_or_default(cls, prop: str, kwargs: Mapping[str, Any]) -> Any:
        """Read a prop that is a theme of the element, as given or by default.

        Args:
            prop: The prop.
            kwargs: The keyword arguments the component is created with.

        Returns:
            The value the element is given, else the default of the field,
            else None: so is the value of a prop the component does not have.
        """
        fields = cls.get_fields()
        if prop not in fields:
            return None
        value = kwargs.get(prop)
        if value is None and prop in cls._get_defaulted_props():
            return fields[prop].default_value()
        return value

    def _check_literals(self, kwargs: Mapping[str, Any]) -> None:
        """Fail on a value a prop does not take, naming the ones it does.

        Args:
            kwargs: The keyword arguments the component is created with.

        Raises:
            StyleError: If a prop is given a string it does not take.
        """
        for prop, choices in self._literal_props().items():
            if prop not in kwargs:
                continue
            value = literal_value(kwargs[prop])
            for item in value.values() if isinstance(value, Mapping) else (value,):
                if item.__class__ is str and item not in choices:
                    values = ", ".join([f'"{choice}"' for choice in choices])
                    msg = (
                        f'{self._display_name()}: unknown {prop} "{item}".'
                        f"{suggest(item, choices)} The values are {values}."
                    )
                    raise StyleError(msg)

    def _post_init(self, *args, **kwargs):
        """Initialize the component, taking its styles out of its props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.

        Raises:
            StyleError: If the style is not a dict of styles, a list of them or
                a Var, or cannot be compiled, if a prop is given a value it
                does not take, or if ``as_child`` has no single element to
                render.
            ThemeError: If the ``color_scheme`` is not an accent color, or the
                ``radius`` not one a theme takes.
        """
        # The props the element sets from the id of its scope, and whether it
        # owns a scope: see `scope_ids`.
        self._scoped_ids: dict[str, str] = {}
        self._owns_scope = False
        # The styles the slot of the element takes from `slots` of elements
        # around it, the outermost first: see `_style_slots`.
        self._from_slots: list[Mapping[str, Any]] = []
        self._slot_key = type(self)._slot_name()
        slots = kwargs.pop("slots", None)
        fields = self.get_fields()
        triggers = self.get_event_triggers()
        layout_props, _ = self._style_props()
        self._check_literals(kwargs)
        # A handler whose parameter after the value is its own, with a
        # default, is given the value of a change without its details.
        for key, given in kwargs.items():
            if hasattr(triggers.get(key), "sends_details"):
                kwargs[key] = value_only(given)
        written: list[Mapping[str, Any]] = []
        inline = None
        style = kwargs.pop("style", None)
        if style is not None:
            for item in style if isinstance(style, (list, tuple)) else (style,):
                if isinstance(item, Var):
                    inline = spread(inline, item)
                elif isinstance(item, breakpoints.Breakpoints):
                    written.append(_responsive(item))
                elif isinstance(item, Mapping):
                    written.append(item)
                else:
                    msg = (
                        f"{self._display_name()}: style must be a dict of styles, "
                        f"a list of them or a Var, not {type(item).__name__}."
                    )
                    raise StyleError(msg)
        # Keyword arguments that are not props are CSS properties.
        css = [
            key
            for key in kwargs
            if key not in fields
            and key not in triggers
            and not key.startswith(_NOT_A_STYLE)
        ]
        if css:
            for key in css:
                if not key.startswith("_") and not explains(key):
                    _check_not_a_prop(self._display_name(), key)
            written.append({key: kwargs.pop(key) for key in css})
        self._styles: list[Any] = [_combine(written)] if written else []
        if inline is not None:
            self._styles.append(inline)
        self._layout = (
            {
                **self._layout_defaults(),
                **{prop: kwargs.pop(prop) for prop in layout_props if prop in kwargs},
            }
            if layout_props
            else None
        )
        # The theme of the app, read once: its look, and the styles it gives
        # the element's slot.
        self._theme = _app_theme()
        look = self._app_look = "radix" if self._theme is None else self._theme.look
        # Before the props are checked against their types: the error of an
        # unknown color lists the accent colors and suggests the closest. The
        # same for a radius of its own.
        color_scheme = self._given_or_default("color_scheme", kwargs)
        radius = self._given_or_default("radius", kwargs) if self._own_radius else None
        self._accent = self._radius = None
        self._take_look(color_scheme, radius)
        if (tokens := self._theme_tokens(look, kwargs)) is not None:
            self._styles.insert(0, tokens)
        # Whether a parent with `as_child` renders as this element, and
        # whether this element renders as its only child.
        self._slotted = False
        self._as_child = False
        # The merged styles the emitted source was made from.
        self._emitted_for: Merged | None = None
        super()._post_init(*args, **kwargs)
        # The events the app gave handlers of, before a subclass takes one
        # to call from a callback of its own.
        self._given_triggers = frozenset(self.event_triggers)
        self._as: Var | None = None
        if "as_" in fields:
            self._set_tag()
        if "as_child" in fields:
            self._set_slot()
        self._merge_styles()
        if slots is not None:
            self._style_slots(check_slots(self._display_name(), slots))

    def _set_tag(self) -> None:
        """Render the element the ``as_`` prop names."""
        as_ = literal_value(getattr(self, "as_", None))
        if isinstance(as_, Var):
            # The tag is then an expression, evaluated in the browser.
            self._as = as_
        elif as_ in self._as_tags:
            self.tag = as_

    def _set_slot(self) -> None:
        """Find the child an element with ``as_child`` is rendered as.

        Raises:
            StyleError: If ``as_child`` is bound to state, or the component
                does not have exactly one child that renders an element.
        """
        as_child = literal_value(getattr(self, "as_child", None))
        name = self._display_name()
        if isinstance(as_child, Var):
            msg = (
                f"{name}: as_child is bound to state, but the element is "
                "chosen at compile time. Give it True or False, and choose "
                "between two components with rx.cond."
            )
            raise StyleError(msg)
        if not as_child:
            return
        children = self.children
        if (
            len(children) != 1
            or not isinstance(children[0], Component)
            or type(children[0]).render not in (Component.render, UIComponent.render)
        ):
            msg = (
                f"{name}: as_child renders the only child in place of the "
                f"element, so it needs exactly one child that is an element, "
                f"not {_describe(children)}."
            )
            raise StyleError(msg)
        self._as_child = True
        # The child has to stay the child: a compile would otherwise move
        # one that is bound to state into a component of its own.
        self._memoization_mode = dataclasses.replace(
            self._memoization_mode, recursive=False
        )
        child = children[0]
        if isinstance(child, UIComponent):
            # This element declares the styles of both, the child's over its
            # own: two sets of class names cannot say which one wins.
            child._slotted = True

    @property
    def _slot(self) -> Component | None:
        """The child the element is rendered as.

        Returns:
            The only child of an element with ``as_child``, as the tree has
            it now: a compile works on copies.
        """
        return self.children[0] if self._as_child else None  # pyright: ignore[reportReturnType]

    def _get_tag_name(self) -> str:
        """Get the JS expression of the element's tag.

        Returns:
            The tag, or the expression an ``as_`` bound to state holds.
        """
        if self._as is not None:
            return str(self._as)
        return super()._get_tag_name()

    def _merge_styles(self) -> None:
        """Merge the style table with the styles of this element.

        The styles apply in this order: the table, the layout props, the
        styles of the app for the component, the styles of the element's
        slot, the app theme's then those of the elements around it, and the
        element's own.
        """
        cls = type(self)
        name = cls._display_name()
        _, variants = cls._style_props()
        styles = self._styles
        slotted = self._slot_styles_given()
        if slotted:
            styles = [*slotted, *styles]
        if self.style:
            styles = [self.style, *styles]
        props = None
        if variants:
            props = {prop: getattr(self, prop, None) for prop in variants}
            if self._accent is not None and "color_scheme" in props:
                # A style table reads whether the element has an accent of
                # its own, not which one: the tokens resolve against it.
                props["color_scheme"] = "true"
        table = cls.styles if cls._look_free else look_table(cls, self._app_look)
        merged = self._merged = merge(name, table, props, styles or None, self._layout)
        # A compile gives a copy of the component its styles of the app and
        # of `add_style` by assigning `style`: the merge follows it.
        self._merged_for = self.style
        if merged.parts:
            _bind_parts(self.children, merged.parts, name, self._slot_key)

    def _take_look(self, color_scheme: Any, radius: Any) -> None:
        """Give the element an accent color and a radius, as the look of the app draws them.

        Under Radix's look they are themes of Radix Themes. Another look loads
        no scale of Radix Themes: under UI SDK's look the element sets UI
        SDK's tokens of them, under its own styles, and under none nothing.

        Args:
            color_scheme: The accent color, or None to leave it.
            radius: The radius, or None to leave it.
        """
        name = self._display_name()
        if self._app_look == "radix":
            if color_scheme is not None:
                self._accent = color_scheme_styles(name, color_scheme)
            if radius is not None:
                self._radius = radius_styles(name, radius)
            return
        if color_scheme is not None:
            check_option(name, "color_scheme", color_scheme, "accent_color")
        if radius is not None:
            check_option(name, "radius", radius)
        if self._app_look == "ui-sdk" and (
            color_scheme is not None or radius is not None
        ):
            self._styles.insert(
                0, theme_tokens(accent_color=color_scheme, radius=radius)
            )

    def _theme_tokens(
        self, look: str, props: Mapping[str, Any]
    ) -> Mapping[str, Any] | None:
        """Get the custom properties an element sets of the options of its theme.

        Args:
            look: The look of the app.
            props: The props the element is created with.

        Returns:
            None: an element sets the tokens of its color and radius alone. A
            theme sets those of each option it is given.
        """
        return None

    @classmethod
    @functools.cache
    def _slot_name(cls) -> str | None:
        """Get the slot the element is styled by from ``slots``.

        Returns:
            The `data-slot` UI SDK or its look gives the element, else the
            name an app creates it by, in kebab case, as ``data-list-item``
            for ``rx.ui.data_list.item``; None for an element an app does
            not create by name, such as a part, which its component names.
        """
        if cls._ui_slot is not None:
            return cls._ui_slot
        fields = cls.get_fields()
        library = fields["library"].default_value()
        if library is not None and library.startswith(UI_SDK_REACT):
            part = SDK_PARTS.get(fields["tag"].default_value())
            if part is not None and part[0] is not None:
                return part[0]
        name = _public_names().get(cls)
        if name is None:
            return None
        return name.removeprefix("rx.ui.").replace(".", "-").replace("_", "-")

    def _slot_styles_given(self) -> list[Mapping[str, Any]]:
        """Get the styles the slot of the element is given.

        Returns:
            The style the app's theme gives it, then those of the elements
            around it, the nearest last.
        """
        name = self._slot_key
        if name is None:
            return self._from_slots
        app = app_slots(self._theme).get(name)
        return self._from_slots if app is None else [app, *self._from_slots]

    def _style_slots(self, slots: Mapping[str, Mapping[str, Any]]) -> None:
        """Give the elements inside this one the styles of their slots.

        The elements are created before the one around them, so the styles
        of an element further out go under the ones already given.

        Args:
            slots: The style of each slot, checked.
        """
        for component in _inside(self):
            if (
                isinstance(component, UIComponent)
                and component._slot_key is not None
                and (style := slots.get(component._slot_key)) is not None
            ):
                component._from_slots.insert(0, style)
                component._merge_styles()

    def _add_style_recursive(self, style: Any, theme: Component | None = None):
        """Add the styles of the app to the component and its children.

        Args:
            style: A dict from component to styling.
            theme: The theme to apply.

        Returns:
            The component with the additional style.
        """
        result = super()._add_style_recursive(style, theme)
        if self.style is not self._merged_for:
            self._merge_styles()
        return result

    def _emit(self) -> Emitted:
        """Get the StyleX source of the element's styles.

        Returns:
            What the module that renders the element declares for it.
        """
        merged = self._element_styles()
        if merged is not self._emitted_for:
            self._emitted_for = merged
            self._emitted_styles = emit(merged)
        return self._emitted_styles

    def _element_styles(self) -> Merged:
        """Get the styles the element declares.

        Returns:
            The styles of the element, or nothing when a parent with
            ``as_child`` declares them with its own.
        """
        return _NO_STYLES if self._slotted else self._slot_styles()

    def _slot_styles(self) -> Merged:
        """Get the merged styles of the element and of what it renders as.

        Returns:
            The style table merged with the styles of this element, under
            the styles of an rx.ui child that is rendered in its place.
        """
        if self.style is not self._merged_for:
            self._merge_styles()
        merged = self._merged
        slot = self._slot
        if self._merges_slot and isinstance(slot, UIComponent):
            merged = over(merged, slot._slot_styles())
        return merged

    @property
    def _themes(self) -> tuple[ThemeStyles, ...]:
        """The themes the element carries beside its styles.

        Returns:
            The themes of its accent color and of its radius, for a
            component that is given one.
        """
        accent, radius = self._accent, self._radius
        if accent is None:
            return () if radius is None else (radius,)
        return (accent,) if radius is None else (accent, radius)

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in this component, those of its styles included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield from self._emit().vars
        for theme in self._themes:
            yield from theme.vars

    def _get_imports(self) -> ParsedImportDict:
        """Get the imports of the element, for the kind of code it renders in.

        A page imports StyleX and the modules of the tokens, and code that is
        evaluated in the browser imports neither. A component held in state
        is asked for both, so what one kind of code imports is not kept for
        the other.

        Returns:
            The imports needed by the component.
        """
        dynamic = is_rendering_dynamic_component()
        if self.__dict__.get("_imports_for") is not dynamic:
            self._imports_cache = None
            self._imports_for = dynamic
        return super()._get_imports()

    def add_imports(self) -> ImportDict | list[ImportDict]:
        """Import StyleX, which the build compiles away, the CSS of tokens, the scope the element reads, and what joins refs.

        Returns:
            The imports, or only the one that joins the refs of an element
            both it and its child give a ref, for code that never reaches the
            build.
        """
        imports: ImportDict = {}
        slot = self._slot
        if slot is not None and _renders_ref(self) and _renders_ref(slot):
            # For the element both give a ref: see _render_styled.
            imports[f"$/{Dirs.REFS_PATH}"] = ImportVar(tag="joinRefs")
        if is_rendering_dynamic_component():
            return imports
        emitted = self._emit()
        if (
            self._scoped_ids
            or self._owns_scope
            or self._bound()
            or self._agent() is not None
        ):
            imports[SCOPED_ID] = ImportVar(tag=SCOPED)
        if emitted.declaration is not None:
            # The plugin installs it as a development dependency.
            imports["@stylexjs/stylex"] = ImportVar(
                tag="*", alias="stylex", is_default=True, install=False
            )
        if emitted.imports:
            # Imported for the CSS that defines the custom properties.
            imports[""] = [
                ImportVar(tag=module, install=False) for module in emitted.imports
            ]
        themes = self._themes
        if themes:
            return [imports, *[theme.import_dict() for theme in themes]]
        return imports

    def add_custom_code(self) -> list[str]:
        """Declare the element's style in the module that renders it.

        Returns:
            The ``stylex.create`` declaration, or nothing for code that never
            reaches the build.

        Raises:
            ConfigError: If the plugin that compiles the styles is not configured.
        """
        if is_rendering_dynamic_component():
            return []
        if get_plugin(UIPlugin) is None:
            raise ConfigError(MISSING_PLUGIN_ERROR)
        declaration = self._emit().declaration
        code = [] if declaration is None else [declaration]
        for theme in self._themes:
            code.extend(theme.declarations)
        return code

    def _get_style(self) -> dict:
        """Get the props that carry the style: none, as ``_render`` adds them.

        Returns:
            An empty dictionary: an rx.ui component never has a ``css`` prop.
        """
        return {}

    def _exclude_props(self) -> list[str]:
        """Keep the props that are read as styles off the element.

        Returns:
            The layout props, the props that select a variant, and the accent
            color and the radius of the component: an attribute of that name
            is nothing to an element.
        """
        layout_props, variants = self._style_props()
        return [
            *layout_props,
            *variants,
            "color_scheme",
            "radius",
            "as",
            "as_child",
        ]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the element with its style, through its scope when it reads one.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the class names of its style, or with an inline
            style in code that never reaches the build.
        """
        tag = self._render_styled(props)
        if self._app_look != "radix":
            tag = tag.add_props(**self._look_attributes())
        bound = self._bound()
        control = self._agent()
        if (
            not self._scoped_ids
            and not self._owns_scope
            and not bound
            and control is None
        ) or is_rendering_dynamic_component():
            # Code evaluated in the browser imports no module: an element
            # rendered from state is rendered as it is.
            return tag
        scoped: dict[str, Any] = {"rxAs": Var(_js_expr=tag.name)}
        if self._scoped_ids:
            scoped["rxIds"] = LiteralVar.create(self._scoped_ids)
        if self._owns_scope:
            scoped["rxScope"] = LiteralVar.create(True)
        if len(bound) == 1:
            scoped["rxValue"], scoped["rxChange"] = map(LiteralVar.create, bound[0])
        elif bound:
            scoped["rxBound"] = LiteralVar.create([list(pair) for pair in bound])
        if control is not None:
            scoped["rxAgent"] = LiteralVar.create(control)
        return tag.set(name=SCOPED).add_props(**scoped)

    def _agent(self) -> str | None:
        """Get the kind of native control the element is to the agent bridge.

        Returns:
            The kind, or None when the element is no such control or the
            bridge is off.
        """
        if self._agent_control is None:
            return None
        plugin = get_plugin(UIPlugin)
        return None if plugin is None or plugin._agent is None else self._agent_control

    def _look_attributes(self) -> dict[str, Any]:
        """Get what a stylesheet selects the element by, under another look than Radix's.

        Returns:
            Its ``data-slot``, and its variant, size and accent color as
            ``data-variant``, ``data-size`` and ``data-accent-color``, which
            UI SDK's stylesheet and an app's own read where they are given.
        """
        attributes: dict[str, Any] = {}
        if self._ui_slot is not None:
            attributes["data-slot"] = self._ui_slot
        _, variants = self._style_props()
        # The defaults of Radix's table, such as the solid variant of a button.
        defaults = self.styles.get("defaults", {})
        for prop, attribute in _LOOK_ATTRIBUTES.items():
            if prop not in variants:
                continue
            value = literal_value(getattr(self, prop, None))
            if value is None:
                value = defaults.get(prop)
            # One value, known or bound to state: a value for each breakpoint
            # is no attribute a stylesheet could select.
            if isinstance(value, str) or (
                isinstance(value, Var) and not isinstance(value, (ObjectVar, ArrayVar))
            ):
                attributes[attribute] = value
        return attributes

    def _bound(self) -> list[tuple[str, str]]:
        """Get the props of the values the element is controlled by from the backend state.

        A value of the backend state comes back a round trip after its change,
        so the element shows what it last reported meanwhile. Client state is
        back by the next render: a value of it alone is plainly controlled, so
        a change its handler refuses shows the real value at once.

        Returns:
            The props of each value and of the callback that reports a change
            of it, for each value the element is given from the backend state
            with a handler of its change.
        """
        bound = []
        for field_name, value_prop, change_prop, trigger in self._controlled:
            if trigger not in self._given_triggers:
                continue
            value = getattr(self, field_name, None)
            if not isinstance(value, Var):
                continue
            var_data = value._get_all_var_data()
            if var_data is not None and var_data.state:
                bound.append((value_prop, change_prop))
        return bound

    def _render_styled(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the element with its style.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the class names of its style, or with an inline
            style in code that never reaches the build.

        Raises:
            ConfigError: If the plugin that compiles the styles is not configured.
        """
        tag = super()._render(props)
        slot = self._slot
        if slot is not None:
            # The child is the element: its props win, its class names and
            # the ones of this component stand together, a handler both give
            # runs the child's, then this component's, and a ref both give is
            # attached to it too.
            child = slot._render()
            own_props, child_props = tag.props, child.props
            handlers = {
                name: _chain_handlers(child_props[name], own_props[name])
                for trigger in self.event_triggers.keys() & slot.event_triggers.keys()
                if (name := format.to_camel_case(trigger)) in own_props
                and name in child_props
            }
            if "ref" in own_props and "ref" in child_props:
                # The element is the target of the refs of both ids.
                handlers["ref"] = Var(
                    f"joinRefs({child_props['ref']!s}, {own_props['ref']!s})"
                )
            tag = child.set(
                props={
                    **own_props,
                    **child_props,
                    **handlers,
                    "className": _join_class_names(
                        own_props.get("className"), child_props.get("className")
                    ),
                },
                special_props=[*tag.special_props, *child.special_props],
            )
        themes = self._themes
        if is_rendering_dynamic_component():
            if themes:
                prop = "color_scheme" if self._accent is not None else "radius"
                msg = (
                    f"{self._display_name()}: {prop} cannot be applied to "
                    "a component rendered from state: its code is evaluated in "
                    "the browser and never reaches the StyleX compiler. Render "
                    "the component in a page and show it with rx.cond."
                )
                raise StyleError(msg)
            style = inline(self._element_styles(), self._display_name())
            return tag.add_props(style=style) if style else tag
        if get_plugin(UIPlugin) is None:
            raise ConfigError(MISSING_PLUGIN_ERROR)
        emitted = self._emit()
        if themes:
            # The themes of an accent and of a radius only set custom
            # properties, so their class names stand beside the ones of the
            # styles.
            emitted = dataclasses.replace(
                emitted,
                lookups=(*emitted.lookups, *[theme.classes for theme in themes]),
            )
        return add_styles(tag, emitted)

    def render(self) -> dict:
        """Render the component, or the child that stands in its place.

        Returns:
            The dictionary for template of the component.
        """
        slot = self._slot
        if slot is None:
            return super().render()
        # The child may itself render as its own child.
        while isinstance(slot, UIComponent) and slot._slot is not None:
            slot = slot._slot
        rendered = self._render().render([child.render() for child in slot.children])
        slot._replace_prop_names(rendered)
        return rendered


def _describe(children: Sequence[BaseComponent]) -> str:
    """Say what the children of a component are, for an error message.

    Args:
        children: The children.

    Returns:
        Their number, or the kind of the only one.
    """
    if len(children) == 1:
        return f"a {type(children[0]).__name__}"
    return "none" if not children else f"{len(children)} children"


# What an element that renders nothing of its own declares.
_NO_STYLES = Merged(EMPTY)


class Part(UIComponent):
    """An inner element of a component, styled by a part of its style table.

    A component creates it as one of its children, or as a child of another
    part, and names the part: ``Part.create(part="thumb", tag="span")``.
    """

    def _post_init(self, *args, **kwargs):
        """Initialize the part, which takes its styles from its component.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.

        Raises:
            StyleError: If the part is given styles of its own.
        """
        self._part: str = kwargs.pop("part")
        super()._post_init(*args, **kwargs)
        if self._styles or self._layout:
            msg = (
                f'{self._display_name()}: the part "{self._part}" takes its '
                "styles from the style table of its component. Style it there."
            )
            raise StyleError(msg)

    def _merge_styles(self) -> None:
        """Wait for the component the part belongs to, which has its styles."""
        self._merged = getattr(self, "_merged", None)
        self._merged_for = self.style
        # The styles of the part with those of its slot, made when asked.
        self._with_slots_for: tuple[Merged, int] | None = None

    def _element_styles(self) -> Merged:
        """Get the styles the component of the part has for it.

        Returns:
            The merged styles of the part.

        Raises:
            StyleError: If no component has claimed the part.
        """
        if self._merged is None:
            msg = (
                f'{self._display_name()}: the part "{self._part}" is not in a '
                "component whose style table has it. Create it as a child of "
                "its component, or of another part of it."
            )
            raise StyleError(msg)
        given = self._slot_styles_given()
        if not given:
            return self._merged
        if self._with_slots_for != (self._merged, len(given)):
            self._with_slots_for = (self._merged, len(given))
            self._with_slots = over(
                self._merged, merge(self._display_name(), _NO_TABLE, None, given)
            )
        return self._with_slots


# The props a stylesheet of another look than Radix's selects an element by.
_LOOK_ATTRIBUTES = {
    "variant": "data-variant",
    "size": "data-size",
    "color_scheme": "data-accent-color",
}

# The attributes an element says them in, with its slot.
LOOK_ATTRIBUTES = frozenset(("data-slot", *_LOOK_ATTRIBUTES.values()))


def _app_theme() -> Theme | None:
    """Get the theme of the app.

    Returns:
        The theme of the plugin, or None before an app is configured.
    """
    plugin = get_plugin(UIPlugin)
    return None if plugin is None else plugin.theme


def current_look() -> str:
    """Get the look of the app's components.

    Returns:
        The look of the app's theme, or Radix's before an app is configured.
    """
    theme = _app_theme()
    return "radix" if theme is None else theme.look


# A style table with nothing in it, for the style a part's slot is given.
_NO_TABLE: ComponentStyles = {}

# No style for any slot.
_NO_SLOTS: Mapping[str, Mapping[str, Any]] = types.MappingProxyType({})


def _check_not_a_prop(name: str, key: str) -> None:
    """Fail on a keyword that is no CSS property but a prop of other components.

    Without this, the error of the unknown CSS property would suggest the
    closest property, which a prop has nothing to do with.

    Args:
        name: The display name of the component given the keyword.
        key: The keyword.

    Raises:
        StyleError: If other components of rx.ui take a prop of that name.
    """
    # The components an app creates by a name of their own first.
    owners = sorted(
        {public for cls, public in _public_names().items() if key in cls.get_fields()},
        key=lambda public: (public.count("."), public),
    )
    if not owners:
        return
    if len(owners) == 1:
        taken = f"{owners[0]} takes it"
    elif len(owners) <= 3:
        taken = f"{', '.join(owners[:-1])} and {owners[-1]} take it"
    else:
        taken = f"{', '.join(owners[:3])} and {len(owners) - 3} others take it"
    msg = f'{name}: no prop "{key}", and no CSS property of that name. {taken}.'
    raise StyleError(msg)


def app_slots(theme: Theme | None) -> Mapping[str, Mapping[str, Any]]:
    """Get the style the theme of the app gives each slot.

    Args:
        theme: The theme of the app, whose slots it checked when it was made.

    Returns:
        The style of each slot.
    """
    return _NO_SLOTS if theme is None else theme.slots


def part_slot(slot: str, part: str) -> str:
    """Name the slot of a part of a component.

    Args:
        slot: The slot of the component.
        part: The name of the part in its style table.

    Returns:
        The slot of the part, such as ``slider-thumb``.
    """
    return f"{slot}-{part.replace('_', '-')}"


@functools.cache
def known_slots() -> frozenset[str]:
    """Get the slot of every element of rx.ui, its parts included.

    Returns:
        The slots, of the components defined so far.
    """
    # Every component of rx.ui, which an app may not have imported.
    _public_names()
    slots = set()
    classes: list[type[UIComponent]] = [UIComponent]
    while classes:
        cls = classes.pop()
        classes.extend(cls.__subclasses__())
        slot = cls._slot_name()
        if slot is None:
            continue
        slots.add(slot)
        for table in (cls.styles, cls.ui_sdk_styles or _NO_TABLE):
            slots.update(part_slot(slot, part) for part in table.get("parts", ()))
    return frozenset(slots)


@functools.cache
def _slots_by_name() -> dict[str, tuple[str, str]]:
    """Find the components whose slot is not the name an app creates them by.

    Returns:
        The component and its slot, by its name in kebab case, such as
        ``rx.ui.tabs.trigger`` and ``tabs-tab`` for ``tabs-trigger``.
    """
    found = {}
    for cls, public in _public_names().items():
        if not issubclass(cls, UIComponent):
            continue
        slot = cls._slot_name()
        named = public.removeprefix("rx.ui.").replace(".", "-").replace("_", "-")
        if slot is not None and slot != named:
            found[named] = (public, slot)
    return found


def check_slots(name: str, slots: Any) -> Mapping[str, Mapping[str, Any]]:
    """Check the style an element or a theme gives each slot.

    Args:
        name: What the slots were given to, which starts an error message.
        slots: The slots, as given.

    Returns:
        The slots.

    Raises:
        StyleError: If they are not a dict from a slot of rx.ui to a dict of
            styles that compiles.
    """
    if not isinstance(slots, Mapping):
        msg = (
            f"{name}: slots must be a dict from the slot of an element to its "
            f"style, not {type(slots).__name__}."
        )
        raise StyleError(msg)
    for slot, style in slots.items():
        if slot not in known_slots():
            # A component defined since the slots were last listed.
            known_slots.cache_clear()
            if slot not in known_slots():
                named = _slots_by_name().get(slot)
                hint = (
                    f' {named[0]} has the slot "{named[1]}".'
                    if named is not None
                    else suggest(slot, known_slots())
                )
                msg = f'{name}: no element has the slot "{slot}".{hint}'
                raise StyleError(msg)
        if not isinstance(style, Mapping):
            msg = (
                f'{name}: the style of the slot "{slot}" must be a dict of '
                f"styles, not {type(style).__name__}."
            )
            raise StyleError(msg)
        merge(f'{name}: the slot "{slot}"', _NO_TABLE, None, style)
    return slots


def _inside(component: Component) -> Iterator[Component]:
    """Find the components rendered inside one, at any depth.

    Args:
        component: The component.

    Yields:
        Each component once: the children, those in props and those a Var
        of the contents carries.
    """
    seen = {id(component)}
    stack = [component]
    while stack:
        current = stack.pop()
        nested: list[BaseComponent] = [
            *current.children,
            *current._get_components_in_props(),
        ]
        if isinstance(current, Bare):
            nested.extend(current._contents_components())
        for child in nested:
            if isinstance(child, Component) and id(child) not in seen:
                seen.add(id(child))
                stack.append(child)
                yield child


@functools.cache
def look_table(cls: type[UIComponent], look: str) -> ComponentStyles:
    """Get the style table a component has under a look.

    Under Radix's look it is the component's own. Under another, it is the
    component's table for UI SDK's look, if it has one there, or nothing:
    with the parts of the component, which have no look either.

    Args:
        cls: The component.
        look: The look of the app.

    Returns:
        The table, the same object each time, as the merge keeps tables by
        their identity.
    """
    if look == "radix":
        return cls.styles
    own: ComponentStyles = (
        cls.ui_sdk_styles if look == "ui-sdk" and cls.ui_sdk_styles else {}
    )
    if cls._structure is not None:
        own = _join(cls._structure, own)
    parts = cls.styles.get("parts", {})
    if not parts:
        return own
    empty: ComponentStyles = {}
    return {
        **own,
        "parts": {**dict.fromkeys(parts, empty), **own.get("parts", {})},
    }


def _join(under: ComponentStyles, over: ComponentStyles) -> ComponentStyles:
    """Lay the base and the parts of one table over those of another.

    Args:
        under: The table whose properties the other overrides.
        over: The table that wins where both set a property.

    Returns:
        The table of both: the variants of both, those of ``over`` where
        both have a variant of the same prop.
    """
    parts = dict(under.get("parts", {}))
    for name, part in over.get("parts", {}).items():
        parts[name] = _join(parts[name], part) if name in parts else part
    joined: ComponentStyles = {
        **over,
        "base": {**under.get("base", {}), **over.get("base", {})},
    }
    if "variants" in under:
        joined["variants"] = {**under["variants"], **over.get("variants", {})}
    if parts:
        joined["parts"] = parts
    return joined


# What renders no element of its own, between a component and its parts.
_NO_ELEMENT = (Fragment, Cond, Foreach)


def _bind_parts(
    children: Sequence[BaseComponent],
    parts: Mapping[str, Merged],
    name: str,
    slot: str | None,
) -> None:
    """Give the parts among the children of a component their styles.

    Args:
        children: The children of the component, or of one of its parts.
        parts: The merged styles of each part of the component.
        name: The display name of the component, for error messages.
        slot: The slot of the component, which a part's slot starts with.

    Raises:
        StyleError: If the style table has no such part.
    """
    for child in children:
        if isinstance(child, Part) and child._merged is None:
            merged = parts.get(child._part)
            if merged is None:
                msg = (
                    f'{name}: its style table has no part "{child._part}".'
                    f"{suggest(child._part, parts)}"
                )
                raise StyleError(msg)
            child._merged = merged
            if slot is not None:
                child._slot_key = part_slot(slot, child._part)
            _bind_parts(child.children, parts, name, slot)
        elif type(child) in _NO_ELEMENT:
            # A part that is only rendered under a condition, or once for
            # each item of a list.
            _bind_parts(child.children, parts, name, slot)


def add_styles(tag: CommonTag, emitted: Emitted) -> CommonTag:
    """Give a tag the class names and custom properties of its styles.

    Args:
        tag: The rendered element.
        emitted: The StyleX source of its styles.

    Returns:
        The tag with one ``className`` expression: the constants of its
        styles, beside the class names it has of its own.
    """
    if emitted.variables:
        entries = list(emitted.variables)
        if emitted.inline is not None:
            entries.append(f"...{emitted.inline!s}")
        tag = tag.add_props(style=Var(f"({{ {', '.join(entries)} }})"))
    elif emitted.inline is not None:
        tag = tag.add_props(style=emitted.inline)
    if emitted.classes is None and not emitted.lookups:
        return tag
    names = []
    literal = ""
    var_data = None
    class_name = tag.props.get("className")
    if isinstance(class_name, LiteralStringVar):
        if class_name._var_value:
            literal = f"{json.dumps(class_name._var_value + ' ')} + "
    elif class_name is not None:
        # Parenthesized: the expression may be a conditional.
        names.append(f"({class_name!s})")
        var_data = class_name._get_all_var_data()
    if emitted.classes is not None:
        names.append(emitted.classes)
    names.extend(emitted.lookups)
    return tag.add_props(
        class_name=Var(
            literal + ' + " " + '.join(names), _var_type=str, _var_data=var_data
        )
    )
