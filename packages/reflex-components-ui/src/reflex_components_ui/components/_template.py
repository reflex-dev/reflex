"""Parts of UI SDK whose children are a function it calls.

A calendar's weeks call their children with each cell of the month, and a
date input calls its children with its state, whose segments it renders. In
rx.ui such a part takes one element, the template, rendered for each call,
or a Python function that makes the template from the arguments as Vars.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from typing import Any, ClassVar

from reflex_base.components.component import (
    BaseComponent,
    Component,
    LiteralComponentVar,
)
from reflex_base.vars.base import Var, VarData
from reflex_components_core.base.bare import Bare

from reflex_components_ui.components._sdk import SDKPart
from reflex_components_ui.style import StyleError

# A string of JavaScript, in any of its quotes. An escape and a character are
# told apart by the backslash, so an unclosed quote is scanned once.
_STRINGS = re.compile(
    r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`""", re.DOTALL
)


def argument(name: str) -> str:
    """Name an argument of a function UI SDK calls, as the template reads it.

    Args:
        name: What it is, such as ``cell``.

    Returns:
        A JavaScript name no other code of a page has, so that a hook that
        reads it is told from one that names a thing of its own the same.
    """
    return f"rx_tpl_{name}"


def hook_reading(component: Component, names: Sequence[str]) -> str | None:
    """Find which of the arguments of a function a hook of what it rendered reads.

    A hook runs in the component the function is rendered in, where none of
    its arguments is, so one that reads an argument fails in the browser.

    Args:
        component: What the function rendered.
        names: The JavaScript names of its arguments.

    Returns:
        The first name a hook reads, or None if no hook reads any.
    """
    # The code of its hooks, without the strings in it, which read nothing.
    hooks = _STRINGS.sub(
        '""',
        " ".join([*component._get_all_hooks_internal(), *component._get_all_hooks()]),
    )
    return next((name for name in names if re.search(rf"\b{name}\b", hooks)), None)


class TemplatePart(SDKPart):
    """A part whose children UI SDK calls as a function.

    ``_signature`` is the JavaScript function, around ``{body}``: the
    template, rendered with the arguments ``_arguments`` names as Vars. Each
    argument is named in JavaScript by ``argument``, which nothing else is.
    """

    # The function UI SDK calls, with ``{body}`` where the template goes.
    _signature: ClassVar[str] = ""

    # The names in the function a Python function is called with, and their types.
    _arguments: ClassVar[tuple[tuple[str, Any], ...]] = ()

    # Whether an element given as the only child is the template, rendered for
    # each call. Otherwise only a Python function is one, and elements are
    # children as for any part.
    _repeats: ClassVar[bool] = False

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the part, from its template.

        Args:
            *children: A Python function that makes the template from the
                arguments, the template itself where the part repeats it, or
                the children of a part that takes no function.
            **props: The properties of the part.

        Returns:
            The part.

        Raises:
            StyleError: If a part that repeats its template is given more than
                one child.
        """
        template: Component | None = None
        first = children[0] if len(children) == 1 else None
        if callable(first) and not isinstance(first, BaseComponent):
            template = cls._call(first)
            children = ()
        elif cls._repeats:
            if len(children) > 1 or (children and not isinstance(first, Component)):
                msg = (
                    f"{cls._display_name()}: it renders one element for each "  # pyright: ignore[reportAttributeAccessIssue]
                    "item, so it takes that element, or a function that makes it."
                )
                raise StyleError(msg)
            template = (
                first if isinstance(first, Component) else cls._default_template()
            )
            children = ()
        part = super().create(*children, **props)
        part._template = template  # pyright: ignore[reportAttributeAccessIssue]
        return part

    @classmethod
    def _call(cls, function: Callable[..., Any]) -> Component:
        """Make the template with a Python function.

        Args:
            function: What takes the arguments, as Vars, and returns the template.

        Returns:
            The template.

        Raises:
            StyleError: If the template runs a hook that reads an argument:
                its hooks are the component's, where the argument is not.
        """
        result = function(
            *(
                Var(argument(name), _var_type=var_type).guess_type()
                for name, var_type in cls._arguments
            )
        )
        template = result if isinstance(result, Component) else Bare.create(result)
        read = hook_reading(template, [argument(name) for name, _ in cls._arguments])
        if read is not None:
            name = read.removeprefix(argument(""))
            msg = (
                f"{cls._display_name()}: the element it renders for each "  # pyright: ignore[reportAttributeAccessIssue]
                f"{name} runs a hook that reads the {name}, such as an "
                "on_mount handler given it. UI SDK renders the element "
                "inside a function, where a hook cannot run: handle an "
                "event of the component instead, such as on_value_change."
            )
            raise StyleError(msg)
        return template

    @classmethod
    def _default_template(cls) -> Component | None:
        """Make the template of a part given none.

        Returns:
            The template, or None for UI SDK's own.
        """
        return None

    def _post_init(self, *args, **kwargs):
        """Initialize the part, without a template until it is given one.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        self._template: Component | None = None
        super()._post_init(*args, **kwargs)

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, the template included.

        Its styles, hooks and custom code belong to the page as those of a
        child do.

        Returns:
            The components.
        """
        own = super()._get_components_in_props()
        return own if self._template is None else [*own, self._template]

    def _add_style_recursive(self, style: Any, theme: Component | None = None):
        """Add the styles of the app to the part, the template included.

        Args:
            style: A dict from component to styling.
            theme: The theme to apply.

        Returns:
            The part with the additional style.
        """
        result = super()._add_style_recursive(style, theme)
        if self._template is not None:
            self._template = self._template._add_style_recursive(style, theme)
        return result

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the part, the template included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._template is not None:
            yield from self._template._get_vars(include_children=True)
            yield Var("", _var_data=VarData(components=(self._template,)))

    def render(self) -> dict:
        """Render the part, with the function UI SDK calls as its children.

        Returns:
            The dictionary for template of the component.
        """
        if self._template is None:
            return super().render()
        body = LiteralComponentVar.create(self._template)
        function = Var(
            self._signature.format(body=body),
            _var_data=body._get_all_var_data(),
        )
        rendered = self._render().render([Bare.create(function).render()])
        self._replace_prop_names(rendered)
        return rendered
