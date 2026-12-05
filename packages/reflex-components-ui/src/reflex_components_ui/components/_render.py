"""What a part of UI SDK hands its children or a callback: its state, in the browser.

Some parts of UI SDK render a function of their state in place of children,
such as an item of a file input, which renders once for each file and knows
which. Some options are functions too, such as the label of a rating. Here
they are written from Python: the children are compiled into the body of an
arrow function, and read the state through Vars of its parameter.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from reflex_base.components.component import Component, LiteralComponentVar
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.function import ArgsFunctionOperation
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.fragment import Fragment

from reflex_components_ui.components._template import hook_reading
from reflex_components_ui.style import StyleError


def state_function(parameter: str, *children: Any, owner: str, reads: str) -> Var:
    """Write children as a function of the state a part renders them with.

    Args:
        parameter: The name of the function's parameter, which the Vars of
            the children read, such as ``fileInputItem``.
        *children: What the function renders.
        owner: How the component is named in an error, such as
            ``rx.ui.file_input.item``.
        reads: What the parameter is, in an error, such as ``file``.

    Returns:
        The arrow function, as a Var.

    Raises:
        StyleError: If a hook of the children reads the parameter: the hook
            runs in the component, outside the function, where it is not.
    """
    rendered = Fragment.create(*children)
    if hook_reading(rendered, (parameter,)) is not None:
        msg = (
            f"{owner}: what it renders for each {reads} runs a hook that reads "
            f"the {reads}, such as an on_mount handler given it. UI SDK renders "
            "it inside a function, where a hook cannot run: handle an event of "
            "the component instead."
        )
        raise StyleError(msg)
    return ArgsFunctionOperation.create(
        (parameter,), LiteralComponentVar.create(rendered)
    )


def state_child(parameter: str, *children: Any, owner: str, reads: str) -> Component:
    """Make the only child of a part a function of its state.

    Args:
        parameter: The name of the function's parameter.
        *children: What the function renders.
        owner: How the component is named in an error.
        reads: What the parameter is, in an error.

    Returns:
        The child, which renders the function as it is.
    """
    return Bare.create(state_function(parameter, *children, owner=owner, reads=reads))


def state_text(expression: str, var_type: type = str) -> Component:
    """Show a value of the state a part renders its children with.

    Args:
        expression: The JavaScript expression of the value, which reads the
            parameter of the function, such as ``fileInputItem.file.name``.
        var_type: The type of the value.

    Returns:
        The text.
    """
    return Bare.create(Var(expression, _var_type=var_type))


def text_template(template: str | Var[str], parameters: Sequence[str]) -> Var:
    """Write a function that fills a template with its arguments.

    ``"{value} of {max}"`` with the parameters ``value`` and ``max`` is
    ``(value, max) => "3 of 5"`` for the arguments 3 and 5: each name in
    braces is the argument of that name, as text.

    Args:
        template: The text, with names in braces. A Var is filled in the
            browser as it changes.
        parameters: The names of the function's parameters, in order.

    Returns:
        The arrow function, as a Var.
    """
    text = LiteralVar.create(template)
    replacements = "".join(
        f".replaceAll({json.dumps('{' + name + '}')}, String({name}))"
        for name in parameters
    )
    return Var(
        f"(({', '.join(parameters)}) => String({text!s}){replacements})",
        _var_data=text._get_all_var_data(),
    )
