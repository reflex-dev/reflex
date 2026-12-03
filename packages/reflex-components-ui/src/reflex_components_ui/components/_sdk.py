"""What the components built on UI SDK share: its parts, styled with StyleX.

UI SDK (``@ui-sdk/react`` over ``@ui-sdk/core``) gives a component its
behaviour: focus, keys, ARIA, dismissal and placement. rx.ui gives it its
look: a part takes the class names of its style table through
``className``, which every part of UI SDK joins with its own, and a style
selects the state the part renders, such as ``[data-open]`` or
``[aria-selected='true']``.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, ClassVar

from reflex_base.components.component import (
    BaseComponent,
    Component,
    LiteralComponentVar,
)
from reflex_base.components.tags import CommonTag
from reflex_base.utils import format
from reflex_base.vars.base import LiteralVar, Var, VarData

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT
from reflex_components_ui.style import StyleError


class SDKPart(UIComponent):
    """A part of a component of UI SDK, which renders the element it styles.

    A subclass names the entry point of ``@ui-sdk/react`` it comes from in
    ``library`` and its export in ``tag``. The page that renders it installs
    and bundles UI SDK; no other page does.
    """

    _is_tag_in_global_scope: ClassVar[bool] = False

    lib_dependencies: list[str] = [UI_SDK_CORE]

    # The props of rx.ui named otherwise by UI SDK, as they are rendered.
    _sdk_names: ClassVar[dict[str, str]] = {}

    # Whether the part renders as its only child by default, as a trigger
    # does; `as_child` given to a part says otherwise.
    _renders_child: ClassVar[bool] = False

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the part.

        Args:
            *children: Its children, or the one element it renders as.
            **props: The properties of the part.

        Returns:
            The part.

        Raises:
            StyleError: If a part that renders as its child is not given
                exactly one element.
        """
        as_child = literal(props.get("as_child"))
        # An `as_child` known while compiling says whether the part renders as
        # its child; else the part does what it does by default.
        renders_child = as_child if isinstance(as_child, bool) else cls._renders_child
        if not renders_child:
            return super().create(*children, **props)
        # Its props are checked first: an error about them is the more useful.
        part = super().create(**props)
        if len(children) != 1 or not isinstance(children[0], Component):
            msg = (
                f"{cls._display_name()}: it is rendered as its child, so it "  # pyright: ignore[reportAttributeAccessIssue]
                "needs exactly one child that is an element."
            )
            raise StyleError(msg)
        part._child = children[0]  # pyright: ignore[reportAttributeAccessIssue]
        return part

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as one that renders its own element.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The element the part renders as, through the `render` prop.
        self._child: Component | None = None
        super()._post_init(*args, **kwargs)
        # Imported under a name of its own: Radix Themes and Base UI export
        # parts named as UI SDK's, such as `Popover`, and a page may hold both.
        if self.library:
            self.alias = f"UISDK{self.tag}"

    def _set_slot(self) -> None:
        """Leave ``as_child`` to UI SDK, which renders a part as its child through ``render``."""

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, the element the part renders as included.

        Its styles, hooks and custom code belong to the page as those of a
        child do.

        Returns:
            The components.
        """
        own = super()._get_components_in_props()
        return own if self._child is None else [*own, self._child]

    def _add_style_recursive(self, style: Any, theme: Component | None = None):
        """Add the styles of the app to the part, the element it renders as included.

        Args:
            style: A dict from component to styling.
            theme: The theme to apply.

        Returns:
            The part with the additional style.
        """
        result = super()._add_style_recursive(style, theme)
        if self._child is not None:
            self._child = self._child._add_style_recursive(style, theme)
        return result

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the part, the element it renders as included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._child is not None:
            # Its own vars, and the element itself, whose hooks the page has
            # as a child's: the element is written only when the part
            # renders, once the app is configured.
            yield from self._child._get_vars(include_children=True)
            yield Var("", _var_data=VarData(components=(self._child,)))

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the part, its props under the names UI SDK gives them.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if self._sdk_names:
            tag = tag.set(
                props={
                    self._sdk_names.get(name, name): value
                    for name, value in tag.props.items()
                }
            )
        if self._child is not None:
            tag = tag.add_props(render=element(self._child))
        return tag


class SDKComponent(SDKPart):
    """A part of UI SDK that an app wraps as a component of rx.ui.

    UI SDK gives the part its behaviour: focus, keys, ARIA and the state it
    says in ``data-*`` attributes. rx.ui gives it what its own components
    have: a style table and ``style`` compiled to static CSS, ``class_name``,
    ``as_child``, ``slots`` by the part's ``data-slot``, and the agent bridge,
    which sees every part of UI SDK.

    A subclass names the entry point of ``@ui-sdk/react`` and the export it
    renders, and declares the props it passes on::

        class Toggle(rx.ui.SDKComponent):
            library = rx.ui.SDKComponent.entry("toggle")
            tag = "Toggle"

            pressed: rx.Var[bool]
            on_pressed_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

    A primitive of the app's own, written with ``definePrimitive`` and
    ``usePrimitive``, is named by its module with ``local``.
    """

    # An app's own primitive renders through UI SDK's adapter for React.
    lib_dependencies: list[str] = [UI_SDK_CORE, UI_SDK_REACT]

    # The style table is the app's design, not Radix's look: every look has it.
    _look_free: ClassVar[bool] = True

    @staticmethod
    def local(path: str) -> str:
        """Name a module of the app's own, beside the python file that wraps it.

        The module, and every script, style and JSON file in its directory
        and the directories under it (but ``node_modules`` and hidden ones),
        are linked into the app as shared assets, at the same places relative
        to each other: the module's relative imports resolve.

        Args:
            path: The module, relative to the python file that calls this,
                such as ``js/knob.jsx``.

        Returns:
            The library of a component the module exports.
        """
        # Reflex runs every app that renders rx.ui, but is no dependency of
        # this package.
        from reflex.assets import asset

        caller = Path(sys._getframe(1).f_code.co_filename).parent
        module = caller / path
        for file in sorted(module.parent.rglob("*")):
            parts = file.relative_to(module.parent).parts
            if (
                file.suffix in _MODULE_FILES
                and file != module
                and not any(p == "node_modules" or p.startswith(".") for p in parts)
            ):
                asset(file.relative_to(caller).as_posix(), shared=True, _stack_level=2)
        return asset(path, shared=True, _stack_level=2).importable_path

    @staticmethod
    def entry(name: str) -> str:
        """Name an entry point of ``@ui-sdk/react``, at the version rx.ui pins.

        Args:
            name: The entry point, such as ``toggle``.

        Returns:
            The library of a part of it.
        """
        return entry(name)


# What a module of an app's own may import beside it.
_MODULE_FILES = frozenset((
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".css",
    ".json",
))


def entry(name: str) -> str:
    """Name an entry point of ``@ui-sdk/react``, at the version rx.ui pins.

    Args:
        name: The entry point, such as ``tabs``.

    Returns:
        The library a part imports from.
    """
    return f"{UI_SDK_REACT}/{name}"


def element(component: Component) -> Var:
    """Pass a component to the ``render`` prop of a part, which renders as it.

    The part merges its props with those of the element: this is the
    ``as_child`` of Radix.

    Args:
        component: The element the part renders as.

    Returns:
        The element, as a value of a prop.
    """
    return LiteralComponentVar.create(component)


def on_change(handlers: dict[str, Any], body: str) -> Var | None:
    """Write a change callback of UI SDK that calls the handlers of rx.ui.

    A callback of UI SDK takes the requested value and the details of the
    change, whose reason says what asked for it. Radix has an event of its
    own for some reasons, such as ``on_escape_key_down``.

    Args:
        handlers: Each handler the body calls, by its name in the body, or
            None where the component has none.
        body: The body of ``(value, details) => { ... }``, calling the
            handlers with ``?.()``.

    Returns:
        The callback, or None when no handler is given.
    """
    given = {name: handler for name, handler in handlers.items() if handler is not None}
    if not given:
        return None
    literals = {name: LiteralVar.create(handler) for name, handler in given.items()}
    names = ", ".join(
        f"{name} = {literals[name]!s}" if name in literals else f"{name} = undefined"
        for name in handlers
    )
    return Var(
        f"((value, details) => {{ const {names}; {body} }})",
        _var_data=VarData.merge(
            *(literal._get_all_var_data() for literal in literals.values())
        ),
    )


# The room Radix Themes keeps between a popup and the edges of the viewport.
COLLISION_PADDING = 10


# The events Radix fires on the content of a popup: the reason UI SDK gives
# for a change of the popup says which happened.
POPUP_EVENTS = (
    "on_open_auto_focus",
    "on_close_auto_focus",
    "on_escape_key_down",
    "on_pointer_down_outside",
    "on_focus_outside",
    "on_interact_outside",
)

# What a popup does when it opens or closes, by the reason: as in Radix,
# what dismissed it is said before it closes, and where the focus went after.
_ON_OPEN_CHANGE = (
    'if (details?.reason === "escape-key") escape?.();'
    ' if (details?.reason === "outside-press") { outside?.(); interact?.(); }'
    ' if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); }'
    " change?.(value, details);"
    " if (value) openAutoFocus?.(); else closeAutoFocus?.();"
)


class PopupContentPart(SDKPart):
    """The content of a popup of UI SDK, whose events its root calls.

    A prop of the content that UI SDK takes on the root, such as ``loop``,
    is listed in ``_root_props`` and moves there.
    """

    # The props of Radix's content that UI SDK takes on the root.
    _root_props: ClassVar[tuple[str, ...]] = ()

    def _exclude_props(self) -> list[str]:
        """Keep the props the root takes off the content.

        Returns:
            The props read as styles, and those of the root.
        """
        return [*super()._exclude_props(), *self._root_props]


class PopupRootPart(SDKPart):
    """A popup of UI SDK: no element, the root of its parts.

    Radix fires the events of a dismissal on the content, UI SDK says on the
    root why the popup opens or closes: the root takes them from its content
    and calls them by the reason.
    """

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "open",
            "open",
            "onOpenChange",
            "on_open_change",
        ),
    )

    # What UI SDK is given where neither the root nor its content says, by the
    # name of the prop of UI SDK: the defaults of Radix where UI SDK's differ.
    _defaults: ClassVar[dict[str, Any]] = {}

    def _post_init(self, *args, **kwargs):
        """Initialize the popup, and take what its content hands the root.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._from_content: dict[str, Var] = {}
        events: dict[str, Any] = {}
        content = next(descendants(self, PopupContentPart, PopupRootPart), None)
        if content is not None:
            for prop in content._root_props:
                value = getattr(content, prop, None)
                if value is not None:
                    self._from_content[format.to_camel_case(prop)] = value
            own = content.event_triggers
            events = {event: own.pop(event, None) for event in POPUP_EVENTS}
        self._on_open_change = on_change(
            {
                "change": self.event_triggers.pop("on_open_change", None),
                "openAutoFocus": events.get("on_open_auto_focus"),
                "closeAutoFocus": events.get("on_close_auto_focus"),
                "escape": events.get("on_escape_key_down"),
                "outside": events.get("on_pointer_down_outside"),
                "focusOutside": events.get("on_focus_outside"),
                "interact": events.get("on_interact_outside"),
            },
            _ON_OPEN_CHANGE,
        )

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the popup, those it takes from its content included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield from self._from_content.values()
        if self._on_open_change is not None:
            yield self._on_open_change

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the popup, which is no element.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with what it takes from its content.
        """
        tag = super()._render(props)
        defaults = {
            name: value
            for name, value in self._defaults.items()
            if name not in self._from_content and name not in tag.props
        }
        tag = tag.add_props(**defaults, **self._from_content)
        if self._on_open_change is None:
            return tag
        return tag.add_props(onOpenChange=self._on_open_change)


class PlacedContent(PopupContentPart):
    """The content of a popup UI SDK places beside its trigger.

    ``side`` and ``align`` are variants of its style table, so that ``align``
    is not the one of a flex container, and are handed to UI SDK as they are.
    """

    # What UI SDK is given where the content is given nothing, by the name of
    # the prop of UI SDK: the placement of Radix Themes.
    _placement: ClassVar[dict[str, Any]] = {}

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the content, placed as Radix Themes places it.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the placement of Radix Themes for what the content
            is not given.
        """
        tag = super()._render(props)
        placement = {}
        for name, default in self._placement.items():
            value = getattr(self, format.to_snake_case(name), None)
            if value is None:
                placement[name] = default
            elif name in ("side", "align"):
                # Variants of the style table, so not rendered by it.
                placement[name] = value
        return tag.add_props(**placement)
