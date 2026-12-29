"""Memoization helpers for auto-memoized and pseudo-stateful components.

These helpers wrap a component's non-lifecycle event triggers in ``useCallback``
so that React can skip re-renders of subtrees whose event handlers have stable
identities. They are used by both the compiler auto-memoization plugin (see
``reflex.compiler.plugins.memoize``) and by component-creation-time consumers
in ``reflex-components-core`` (e.g. ``WindowEventListener``, ``upload``).

Auto-memoized components compile using one of two render strategies:

- Passthrough memo bodies render the root component with a ``{children}`` hole.
  The page still renders the descendants.
- Snapshot memo bodies render the captured subtree in the memo module. This is
  required for non-recursive memoization leaves and structural forms
  (``Foreach``) whose stateful render logic belongs inside the memo component
  rather than the containing page.
"""

from __future__ import annotations

import enum
from hashlib import md5
from typing import TYPE_CHECKING

from reflex_base.components.component import BaseComponent, Component
from reflex_base.constants import EventTriggers
from reflex_base.event import EventChain, EventSpec
from reflex_base.registry import RegistrationContext
from reflex_base.utils.imports import ImportVar
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.sequence import ArrayVar

if TYPE_CHECKING:
    from reflex_base.plugins.compiler import PageContext


class MemoizationStrategy(enum.Enum):
    """How an auto-memo wrapper should render a component if it is memoized."""

    PASSTHROUGH = "passthrough"
    SNAPSHOT = "snapshot"


def _get_hook_deps(hook: str) -> list[str]:
    """Extract Var deps from a hook declaration line.

    Args:
        hook: The hook line (e.g. ``"const foo = useState(...)"``).

    Returns:
        The names of variables created by the declaration.
    """
    var_decl = hook.partition("=")[0].strip()
    if not any(var_decl.startswith(kw) for kw in ["const ", "let ", "var "]):
        return []
    _, _, var_name = var_decl.partition(" ")
    var_name = var_name.strip()
    if var_name.startswith(("[", "{")):
        return [v.strip().replace("...", "") for v in var_name.strip("[]{}").split(",")]
    return [var_name]


def _get_deps_from_event_trigger(
    event: EventChain | EventSpec | Var,
) -> dict[str, None]:
    """Get the dependencies accessed by an event trigger value.

    Args:
        event: The event trigger value.

    Returns:
        Dependency names, insertion-ordered.
    """
    if isinstance(event, Var):
        # A trigger bound to a function var, such as an ``@rx.memo`` event
        # handler prop, must follow the scoped names that var reads.
        var_data = event._get_all_var_data()
        return {str(dep): None for dep in var_data.deps} if var_data else {}

    events: list = [event]
    deps: dict[str, None] = {}

    if isinstance(event, EventChain):
        events.extend(event.events)

    for ev in events:
        if isinstance(ev, EventSpec):
            for arg in ev.args:
                for a in arg:
                    var_datas = VarData.merge(a._get_all_var_data())
                    if var_datas and var_datas.deps is not None:
                        deps |= {str(dep): None for dep in var_datas.deps}
    return deps


def get_memoized_event_triggers(
    component: Component,
) -> dict[str, Var]:
    """Generate ``useCallback`` wrappers for the component's event triggers.

    Args:
        component: The component whose event triggers should be memoized.

    Returns:
        A dict mapping event trigger name to memoized_triger.
    """
    trigger_memo: dict[str, Var] = {}
    if not component.event_triggers:
        return trigger_memo
    cache = RegistrationContext.ensure_context()._memoized_event_triggers
    for event_trigger, event_args in component._get_vars_from_event_triggers(
        component.event_triggers
    ):
        if event_trigger in {
            EventTriggers.ON_MOUNT,
            EventTriggers.ON_UNMOUNT,
            EventTriggers.ON_SUBMIT,
        }:
            # Do not memoize lifecycle or submit events.
            continue

        event = component.event_triggers[event_trigger]
        cache_key = (event_trigger, id(event))
        cached = cache.get(cache_key)
        if cached is not None and cached[0] is event:
            trigger_memo[event_trigger] = cached[1]
            continue

        rendered_chain = LiteralVar.create(event)
        rendered_js = str(rendered_chain)
        rendered_data = rendered_chain._get_all_var_data()
        event_var_data = [
            data for arg in event_args if (data := arg._get_all_var_data()) is not None
        ]
        chain_hash = md5(rendered_js.encode("utf-8"), usedforsecurity=False).hexdigest()
        memo_name = f"{event_trigger}_{chain_hash}"

        var_deps = list(_get_deps_from_event_trigger(event))
        # Keep hook bindings here; the React Compiler adapter can use Babel's
        # scopes to remove unused dependencies without losing captured values.
        for var_data in event_var_data:
            for hook in var_data.hooks:
                var_deps.extend(_get_hook_deps(hook))

        memo_var_data = VarData.merge(
            *event_var_data,
            rendered_data,
            VarData(
                hooks=[
                    f"const {memo_name} = useCallback({rendered_js}, [{', '.join(var_deps)}])"
                ],
                imports={"react": [ImportVar(tag="useCallback")]},
            ),
        )

        trigger_memo[event_trigger] = memo_var = Var(
            _js_expr=memo_name, _var_type=EventChain, _var_data=memo_var_data
        )
        # Hold the chain so its id cannot be recycled while the entry lives.
        cache[cache_key] = event, memo_var
    return trigger_memo


def _var_data_key(data: VarData | None) -> tuple | None:
    """Identify compilation metadata without invoking JavaScript equality on Vars.

    Args:
        data: The metadata used to compile a component or event wrapper.

    Returns:
        A key preserving dependency and provider identity, or None.
    """
    if not data:
        return None
    return (
        data.state,
        data.field_name,
        data.imports,
        data.hooks,
        tuple(id(dep) for dep in data.deps),
        tuple(id(component) for component in data.components),
        tuple((priority, id(component)) for priority, component in data.app_wraps),
    )


def fix_event_triggers_for_memo(
    component: Component, page_context: PageContext
) -> Component:
    """Return a component whose event triggers reference memoized ``useCallback``s.

    Replaces each (non-lifecycle) event-trigger value with a ``Var`` naming a
    memoized ``useCallback`` wrapper. The original is never mutated — a
    page-local clone is taken via ``page_context.own`` on first write.

    Args:
        component: The component whose event triggers to memoize.
        page_context: The active page context, used to obtain a page-local
            clone before rewriting ``event_triggers``.

    Returns:
        Either ``component`` (when nothing needed rewriting) or a page-local
        clone with the rewritten ``event_triggers``.
    """
    memo_event_triggers = tuple(get_memoized_event_triggers(component).items())
    if not memo_event_triggers:
        return component
    owned = page_context.own(component)
    owned.event_triggers = {
        **component.event_triggers,
        **dict(memo_event_triggers),
    }
    return owned


def is_snapshot_boundary(component: Component) -> bool:
    """Whether ``component`` owns its subtree for memoization purposes.

    Snapshot boundaries (``MemoizationLeaf``-style components with
    ``_memoization_mode.recursive=False``) encapsulate internal machinery as
    their own structural children. The auto-memoize compiler pass must wrap
    them whole and not walk or independently memoize that subtree.

    The check is the behavioral flag, not ``isinstance(MemoizationLeaf)``, so
    components that opt into non-recursive memoization without subclassing
    ``MemoizationLeaf`` are handled identically.

    Args:
        component: The component to classify.

    Returns:
        ``True`` iff descendants of ``component`` must not be independently
        memoized and the memo wrapper must carry the full subtree snapshot.
    """
    return not component._memoization_mode.recursive


def _is_structural_memoization_child(component: Component) -> bool:
    """Check whether ``component`` is a structural child for memoization.

    Args:
        component: The child component to inspect.

    Returns:
        True when the component's render body must stay inside the generated
        memo body rather than flowing through as a normal ``children`` payload.
    """
    from reflex_components_core.core.foreach import Foreach

    return bool(isinstance(component, Foreach))


def scope_var_names(component: Component, *, recursive: bool) -> dict[str, None]:
    """Get the scoped variables that a component reads from its surroundings.

    A loop variable, like an ``@rx.memo`` parameter, names itself in
    ``VarData.deps``, and every var built from it carries that name. A
    generated function that the component moves into must receive these
    names as props.

    Args:
        component: The component to inspect.
        recursive: Whether the descendants move into the same function.

    Returns:
        The variable names, insertion-ordered, without those that a loop
        inside the component binds itself.
    """
    from reflex_components_core.core.foreach import Foreach

    names: dict[str, None] = {}
    var_datas = [
        *(
            var._get_all_var_data()
            for var in component._get_vars(include_children=False)
        ),
        *component._get_added_hooks().values(),
    ]
    for var_data in var_datas:
        if var_data is not None:
            names.update(dict.fromkeys(str(dep) for dep in var_data.deps))
    if recursive:
        for child in component.children:
            if isinstance(child, Component):
                names.update(scope_var_names(child, recursive=True))
        if isinstance(component, Foreach):
            tag = component._render()
            names.pop(tag.arg_var_name, None)
            names.pop(tag.index_var_name, None)
    return names


def passthrough_children_var(
    children: list[BaseComponent],
) -> ArrayVar[list[BaseComponent]] | None:
    """Return the placeholder ``children`` array Var if ``children`` is a memo hole.

    Auto-memo passthrough wrappers replace the wrapped component's children
    with a single ``Bare(Var[Component](_js_expr="children"))`` placeholder
    when compiling the memo body. Render-time consumers (notably ``Cond`` and
    ``Match``) detect this and rewrite branches to index into the placeholder
    array instead of capturing the original branch JSX in the memo body. The
    returned Var is retyped to ``list[BaseComponent]`` so callers can index
    it directly.

    Args:
        children: The component's children list.

    Returns:
        The placeholder Var (retyped as a Component list) for indexed access,
        else ``None``.
    """
    from reflex_components_core.base.bare import Bare

    if (
        len(children) == 1
        and isinstance(children[0], Bare)
        and isinstance(children[0].contents, Var)
        and children[0].contents._js_expr == "children"
    ):
        return children[0].contents.to(list[BaseComponent])
    return None


def get_memoization_strategy(component: Component) -> MemoizationStrategy:
    """Get the render strategy for ``component`` if auto-memoization wraps it.

    Args:
        component: The component being considered by auto-memoization.

    Returns:
        The strategy to use when generating a memo wrapper.
    """
    if is_snapshot_boundary(component) or _is_structural_memoization_child(component):
        return MemoizationStrategy.SNAPSHOT

    return MemoizationStrategy.PASSTHROUGH


__all__ = [
    "MemoizationStrategy",
    "fix_event_triggers_for_memo",
    "get_memoization_strategy",
    "get_memoized_event_triggers",
    "is_snapshot_boundary",
    "passthrough_children_var",
    "scope_var_names",
]
