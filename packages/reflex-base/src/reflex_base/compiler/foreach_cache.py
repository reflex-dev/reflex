"""Reuse the rendered items of an ``rx.foreach`` that did not change.

A memo component renders its loops through the ``useForeach`` hook, which
returns the elements of unchanged items from the previous render. That is only
right if the hook is told everything else the loop body reads, so a body is left
alone when the names in the scope around it cannot be told apart with certainty.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Mapping
from typing import Any

# The module of the hook.
IMPORT = 'import {useForeach} from "$/utils/foreach"'

_IDENTIFIER = re.compile(r"(?<![\w$])[A-Za-z_$][\w$]*")

# One declaration of a name, or of a flat list or object pattern without defaults.
_DECLARATION = re.compile(
    r"\s*const\s+(?:([A-Za-z_$][\w$]*)|[\[{]([\w$\s,.:]*)[\]}])\s*=(?![=>])"
)

# A parameter list of names, the first of which may be a flat object pattern.
_SIGNATURE = re.compile(r"\s*(?:\{([\w$\s,.:]*)\})?([\w$\s,]*)")

# Names that may be declared somewhere in a hook, whatever their scope.
_POSSIBLE_DECLARATION = re.compile(
    r"(?<![\w$.])(?:(?:const|let|var|function|class)\s*\*?\s*"
    r"([A-Za-z_$][\w$]*|[\[{][^=]*)|([A-Za-z_$][\w$]*)\s*=(?![=>]))"
)

_STATE_HOOK = re.compile(r"\s*const\s+([\w$]+)\s*=\s*useStateContext\(")


@dataclasses.dataclass(slots=True)
class LoopScope:
    """The names declared around the loops of one memo component."""

    # Names certain to be in scope.
    declared: set[str]
    # Names that may be, which rules out caching a body that mentions them.
    uncertain: set[str]
    # Names holding a state, whose fields are compared one by one.
    states: set[str]
    # How many loops use the hook.
    count: int = 0

    def dependencies(self, body: str) -> list[str] | None:
        """Get the values of the scope that a loop body reads.

        Args:
            body: The javascript of the body.

        Returns:
            Their expressions, or None if they cannot be determined.
        """
        # Strings are searched too: a name found in one costs a comparison.
        names = set(_IDENTIFIER.findall(body))
        if names & self.uncertain:
            return None
        dependencies = []
        for name in sorted(names & self.declared):
            if name not in self.states:
                dependencies.append(name)
                continue
            uses = re.findall(
                rf"(?<![\w$]){re.escape(name)}(?![\w$])(\.[A-Za-z_$][\w$]*)?", body
            )
            dependencies += (
                [name]
                if "" in uses
                else [f"{name}{field}" for field in sorted(set(uses))]
            )
        return dependencies


def _pattern_names(pattern: str) -> list[str]:
    """Get the names a flat destructuring pattern declares.

    Args:
        pattern: The text between its brackets.

    Returns:
        The names.
    """
    # `key: name` declares the name alone.
    return _IDENTIFIER.findall(re.sub(r"[\w$]+\s*:", " ", pattern).replace("...", " "))


def loop_scope(signature: str, hooks: Iterable[str]) -> LoopScope:
    """Collect the names in scope of the loops of a memo component.

    Args:
        signature: The parameter list of the component.
        hooks: The hooks of the component.

    Returns:
        The scope.
    """
    scope = LoopScope(set(), set(), set())
    if match := _SIGNATURE.fullmatch(signature):
        for names in match.groups():
            scope.declared.update(_pattern_names(names or ""))
    else:
        scope.uncertain.update(_IDENTIFIER.findall(signature))
    for hook in hooks:
        rest = hook
        if match := _DECLARATION.match(hook):
            name, pattern = match.groups()
            scope.declared.update([name] if name else _pattern_names(pattern))
            if state := _STATE_HOOK.match(hook):
                scope.states.add(state[1])
            rest = hook[match.end() :]
        for name, assigned in _POSSIBLE_DECLARATION.findall(rest):
            scope.uncertain.update(_IDENTIFIER.findall(name or assigned))
        if re.search(r"(?<![\w$.])(?:let|var)(?![\w$])", rest):
            scope.uncertain.update(_IDENTIFIER.findall(rest))
    scope.uncertain -= scope.declared
    return scope


def cache_loops(render: Any, scope: LoopScope) -> Any:
    """Mark the loops that a component renders once, for ``useForeach``.

    A loop inside another one runs once per outer item, so only the outer one is
    marked; its items hold the inner lists.

    Args:
        render: The render dict of a component, or its javascript.
        scope: The names in scope of its loops.

    Returns:
        The render dict with each such loop carrying the scope.
    """
    if not isinstance(render, Mapping):
        return render
    if "iterable" in render:
        return {**render, "loop_scope": scope}
    if "match_cases" in render:
        return {
            **render,
            "match_cases": [
                (conditions, cache_loops(value, scope))
                for conditions, value in render["match_cases"]
            ],
            "default": cache_loops(render["default"], scope),
        }
    if "cond_state" in render:
        return {
            **render,
            "true_value": cache_loops(render["true_value"], scope),
            "false_value": cache_loops(render["false_value"], scope),
        }
    if children := render.get("children"):
        return {
            **render,
            "children": [cache_loops(child, scope) for child in children],
        }
    return render


def render_loop(
    iterable: str, arg: str, index: str, body: str, scope: LoopScope | None
) -> str:
    """Render a loop.

    Args:
        iterable: The javascript of the iterable.
        arg: The name of the item in the body.
        index: The name of the index in the body.
        body: The javascript of an item.
        scope: The names in scope, if the loop may use ``useForeach``.

    Returns:
        The javascript of the loop.
    """
    render = f"(({arg},{index})=>({body}))"
    dependencies = None if scope is None else scope.dependencies(body)
    if scope is None or dependencies is None:
        return f"Array.prototype.map.call({iterable} ?? [],{render})"
    name = f"foreach_{scope.count}"
    scope.count += 1
    uses_index = "true" if index in _IDENTIFIER.findall(body) else "false"
    return f"{name}({iterable},{render},[{','.join(dependencies)}],{uses_index})"


def render_loop_hooks(scope: LoopScope) -> str:
    """Render the hooks of the loops rendered with a scope.

    Args:
        scope: The names in scope of the loops.

    Returns:
        One hook per line.
    """
    return "".join(
        f"\n    const foreach_{i} = useForeach()" for i in range(scope.count)
    )
