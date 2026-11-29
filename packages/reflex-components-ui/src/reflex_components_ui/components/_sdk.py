"""What the components built on UI SDK share: its parts, styled with StyleX.

UI SDK (``@ui-sdk/react`` over ``@ui-sdk/core``) gives a component its
behaviour: focus, keys, ARIA, dismissal and placement. rx.ui gives it its
look: a part takes the class names of its style table through
``className``, which every part of UI SDK joins with its own, and a style
selects the state the part renders, such as ``[data-open]`` or
``[aria-selected='true']``.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, ClassVar

from reflex_base.components.component import (
    BaseComponent,
    Component,
    LiteralComponentVar,
)
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import LiteralVar, Var, VarData

from reflex_components_ui.base import UIComponent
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

    # Whether the part renders as its only child, as a trigger does.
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
        if not cls._renders_child:
            return super().create(*children, **props)
        # Its props are checked first: an error about them is the more useful.
        part = super().create(**props)
        if len(children) != 1 or not isinstance(children[0], Component):
            msg = (
                f"{cls._display_name()}: it is rendered as its child, so it "  # pyright: ignore[reportAttributeAccessIssue]
                "needs exactly one child that is an element, such as a button."
            )
            raise StyleError(msg)
        part._child = children[0]  # pyright: ignore[reportAttributeAccessIssue]
        part._element = element(children[0])  # pyright: ignore[reportAttributeAccessIssue]
        return part

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as one that renders its own element.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The element the part renders as, through the `render` prop, and
        # the component it is made from.
        self._child: Component | None = None
        self._element: Var | None = None
        super()._post_init(*args, **kwargs)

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
            self._element = element(self._child)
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
        if self._element is not None:
            yield self._element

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
        if self._element is not None:
            tag = tag.add_props(render=self._element)
        return tag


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
