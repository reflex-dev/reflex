"""Create a list of components from an iterable."""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable
from hashlib import md5
from typing import Any

from reflex_base.components.component import Component, field
from reflex_base.components.tags import IterTag
from reflex_base.components.tags.iter_tag import (
    _bound_loop_var_names,
    _render_fn_params,
)
from reflex_base.constants import MemoizationMode
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.utils import format, types
from reflex_base.utils.exceptions import UntypedVarError
from reflex_base.vars.base import LiteralVar, Var, var_operation, var_operation_return

from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.cond import cond


@var_operation
def _string_chars_operation(string: Var[Any]):
    """Convert a string to an array of Unicode code points.

    Args:
        string: The string to convert.

    Returns:
        A Var representing the string's Unicode code points.
    """
    return var_operation_return(
        js_expression=f'Array.from(({string!s}) ?? "")',
        var_type=list[str],
    )


def _unused_name(name: str, taken: frozenset[str]) -> str:
    """Get a javascript name for a loop variable that hides no other loop variable.

    Memo wrappers get loop variables as props named in camelCase, so names are
    compared in that form: ``inner_item`` and ``innerItem`` are the same prop.

    Args:
        name: The preferred name.
        taken: The names that are already in use.

    Returns:
        The name, prefixed with ``inner_`` until its prop name is not in use.
    """
    taken_props = {format.to_camel_case(var_name) for var_name in taken}
    while format.to_camel_case(name) in taken_props:
        name = f"inner_{name}"
    return name


class ForeachVarError(TypeError):
    """Raised when the iterable type is Any."""


class ForeachRenderError(TypeError):
    """Raised when there is an error with the foreach render function."""


class Foreach(Component):
    """A component that takes in an iterable and a render function and renders a list of components."""

    _memoization_mode = MemoizationMode(recursive=False)

    iterable: Var[Iterable] = field(doc="The iterable to create components from.")

    render_fn: Callable = field(
        doc="A function from the render args to the component.",
        default=Fragment.create,
        is_javascript_property=False,
    )

    outer_var_names: frozenset[str] = field(
        doc="The javascript names of the variables of the enclosing loops.",
        default=frozenset(),
        is_javascript_property=False,
    )

    @classmethod
    def create(
        cls,
        iterable: Var[Iterable] | Iterable,
        render_fn: Callable,
    ) -> Foreach:
        """Create a foreach component.

        Args:
            iterable: The iterable to create components from.
            render_fn: A function from the render args to the component.

        Returns:
            The foreach component.

        Raises:
            ForeachVarError: If the iterable is of type Any.
            TypeError: If the render function is a ComponentState.
            UntypedVarError: If the iterable is of type Any without a type annotation.

        # noqa: DAR401 with_traceback
        # noqa: DAR402 UntypedVarError
        """
        from reflex_base.vars import ArrayVar, ObjectVar, SetVar, StringVar

        from reflex.state import ComponentState

        iterable = (
            LiteralVar.create(iterable).guess_type()
            if not isinstance(iterable, Var)
            else iterable.guess_type()
        )

        if iterable._var_type == Any:
            msg = (
                f"Could not foreach over var `{iterable!s}` of type Any. "
                "(If you are trying to foreach over a state var, add a type annotation to the var). "
                "See https://reflex.dev/docs/library/dynamic-rendering/foreach/"
            )
            raise ForeachVarError(msg)

        if (
            hasattr(render_fn, "__qualname__")
            and render_fn.__qualname__ == ComponentState.create.__qualname__
        ):
            msg = "Using a ComponentState as `render_fn` inside `rx.foreach` is not supported yet."
            raise TypeError(msg)

        if isinstance(iterable, ObjectVar):
            iterable = iterable.entries()

        if isinstance(iterable, StringVar):
            iterable = _string_chars_operation(iterable)

        if isinstance(iterable, SetVar):
            iterable = iterable.to_array()

        if not isinstance(iterable, ArrayVar):
            msg = (
                f"Could not foreach over var `{iterable!s}` of type {iterable._var_type}. "
                "See https://reflex.dev/docs/library/dynamic-rendering/foreach/"
            )
            raise ForeachVarError(msg)

        if types.is_optional(iterable._var_type):
            iterable = cond(iterable, iterable, [])

        component = cls._create(
            children=[],
            iterable=iterable,
            render_fn=render_fn,
            outer_var_names=_bound_loop_var_names.get(),
        )
        try:
            # Keep a ref to a rendered component to determine correct imports/hooks/styles.
            component.children = [component._render().render_component()]
        except UntypedVarError as e:
            raise UntypedVarError(
                iterable,
                "foreach",
                "https://reflex.dev/docs/library/dynamic-rendering/foreach/",
            ).with_traceback(e.__traceback__) from None
        return component

    def _render(self) -> IterTag:
        props = {}

        params = _render_fn_params(self.render_fn)

        # Validate the render function signature.
        if len(params) == 0 or len(params) > 2:
            msg = (
                "Expected 1 or 2 parameters in foreach render function, got "
                f"{[p.name for p in params]}. See "
                "https://reflex.dev/docs/library/dynamic-rendering/foreach/"
            )
            raise ForeachRenderError(msg)

        if len(params) >= 1:
            # Determine the arg var name based on the params accepted by render_fn.
            props["arg_var_name"] = params[0].name + FIELD_MARKER

        if len(params) == 2:
            # Determine the index var name based on the params accepted by render_fn.
            props["index_var_name"] = params[1].name + FIELD_MARKER
        else:
            render_fn = self.render_fn
            # Otherwise, use a deterministic index, based on the render function bytecode.
            if (render_fn_code := getattr(render_fn, "__code__", None)) is not None:
                code_hash = md5(render_fn_code.co_code).hexdigest()
            elif isinstance(render_fn, functools.partial):
                code_hash = md5(render_fn.func.__code__.co_code).hexdigest()
            else:
                code_hash = md5(repr(render_fn).encode()).hexdigest()
            props["index_var_name"] = f"index_{code_hash}"

        arg_var_name = _unused_name(props["arg_var_name"], self.outer_var_names)
        props["arg_var_name"] = arg_var_name
        props["index_var_name"] = _unused_name(
            props["index_var_name"], self.outer_var_names | {arg_var_name}
        )

        return IterTag(
            iterable=self.iterable,
            render_fn=self.render_fn,
            children=self.children,
            **props,
        )

    def render(self):
        """Render the component.

        Returns:
            The dictionary for template of component.
        """
        tag = self._render()

        return dict(
            tag,
            iterable_state=str(tag.iterable),
            arg_name=tag.arg_var_name,
            arg_index=tag.index_var_name,
        )


foreach = Foreach.create
