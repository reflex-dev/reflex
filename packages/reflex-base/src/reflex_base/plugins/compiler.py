"""Compiler plugin infrastructure: protocols, contexts, and dispatch."""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import inspect
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, TypeAlias, TypeVar, cast

from reflex_base.components.component import BaseComponent, Component
from reflex_base.context.base import BaseContext
from reflex_base.utils.imports import (
    ParsedImportDict,
    _accumulate,
    collapse_imports,
    merge_imports,
    merge_parsed_imports,
)
from reflex_base.vars import VarData

from .base import HookOrder, Plugin

if TYPE_CHECKING:
    from reflex.app import App, ComponentCallable
    from reflex_base.utils.imports import ImportVar

    PageComponent: TypeAlias = Component | ComponentCallable
else:
    PageComponent: TypeAlias = (
        Component
        | Callable[
            [],
            Component | tuple[Component, ...] | str,
        ]
    )


_BaseComponentT = TypeVar("_BaseComponentT", bound=BaseComponent)
_PageT = TypeVar("_PageT", bound="PageDefinition")


class PageDefinition(Protocol):
    """Protocol for page-like objects compiled by :class:`CompileContext`."""

    @property
    def route(self) -> str:
        """The route for this page definition."""
        ...

    @property
    def component(self) -> PageComponent:
        """The component or callable for this page definition."""
        ...


ComponentAndChildren: TypeAlias = tuple[BaseComponent, tuple[BaseComponent, ...]]
ComponentReplacement: TypeAlias = BaseComponent | ComponentAndChildren | None
CompiledEnterHook: TypeAlias = Callable[
    [BaseComponent, bool],
    ComponentReplacement,
]
CompiledLeaveHook: TypeAlias = Callable[
    [BaseComponent, tuple[BaseComponent, ...], bool],
    ComponentReplacement,
]
EnterHookBinder: TypeAlias = Callable[
    ["PageContext", "CompileContext"],
    CompiledEnterHook,
]
LeaveHookBinder: TypeAlias = Callable[
    ["PageContext", "CompileContext"],
    CompiledLeaveHook,
]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class CompilerHooks:
    """Dispatch compiler hooks across an ordered plugin chain."""

    plugins: tuple[Plugin, ...] = ()
    _eval_page_scope_hooks: tuple[Callable[..., Any], ...] = dataclasses.field(
        init=False,
        repr=False,
    )
    _eval_page_hooks: tuple[Callable[..., Any], ...] = dataclasses.field(
        init=False,
        repr=False,
    )
    _compile_page_hooks: tuple[Callable[..., Any], ...] = dataclasses.field(
        init=False,
        repr=False,
    )
    _enter_component_hook_binders: tuple[EnterHookBinder, ...] = dataclasses.field(
        init=False,
        repr=False,
    )
    _leave_component_hook_binders: tuple[LeaveHookBinder, ...] = dataclasses.field(
        init=False,
        repr=False,
    )
    _component_hooks_can_replace: bool = dataclasses.field(
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        """Resolve the active compiler hook callables once."""
        object.__setattr__(
            self, "_eval_page_scope_hooks", self._resolve_hooks("eval_page_scope")
        )
        object.__setattr__(self, "_eval_page_hooks", self._resolve_hooks("eval_page"))
        object.__setattr__(
            self,
            "_compile_page_hooks",
            self._resolve_hooks("compile_page"),
        )
        enter_buckets: dict[HookOrder, list[EnterHookBinder]] = {
            order: [] for order in HookOrder
        }
        leave_buckets: dict[HookOrder, list[LeaveHookBinder]] = {
            order: [] for order in HookOrder
        }
        component_hooks_can_replace = False

        for plugin in self.plugins:
            plugin_type = type(plugin)
            if (
                hook_impl := self._get_hook_impl(plugin, "enter_component")
            ) is not None:
                enter_buckets[plugin_type._compiler_enter_component_order].append(
                    self._get_enter_hook_binder(plugin, hook_impl)
                )
                component_hooks_can_replace = component_hooks_can_replace or bool(
                    getattr(plugin_type, "_compiler_can_replace_enter_component", True)
                )

            if (
                hook_impl := self._get_hook_impl(plugin, "leave_component")
            ) is not None:
                leave_buckets[plugin_type._compiler_leave_component_order].append(
                    self._get_leave_hook_binder(plugin, hook_impl)
                )
                component_hooks_can_replace = component_hooks_can_replace or bool(
                    getattr(plugin_type, "_compiler_can_replace_leave_component", True)
                )

        object.__setattr__(
            self,
            "_enter_component_hook_binders",
            tuple(binder for order in HookOrder for binder in enter_buckets[order]),
        )
        object.__setattr__(
            self,
            "_leave_component_hook_binders",
            tuple(
                binder
                for order in HookOrder
                for binder in reversed(leave_buckets[order])
            ),
        )
        object.__setattr__(
            self,
            "_component_hooks_can_replace",
            component_hooks_can_replace,
        )

    @staticmethod
    def _get_hook_impl(
        plugin: Plugin,
        hook_name: str,
    ) -> Callable[..., Any] | None:
        """Return the concrete hook implementation for a plugin, if any.

        Args:
            plugin: The plugin to inspect.
            hook_name: The hook attribute name.

        Returns:
            The bound hook implementation, or ``None`` when the hook is inherited
            unchanged from the default base implementation.
        """
        plugin_impl = inspect.getattr_static(type(plugin), hook_name, None)
        if plugin_impl is None:
            return None

        if plugin_impl is inspect.getattr_static(Plugin, hook_name, None):
            return None

        return cast(Callable[..., Any], getattr(plugin, hook_name, None))

    def _resolve_hooks(self, hook_name: str) -> tuple[Callable[..., Any], ...]:
        """Resolve concrete hook implementations for the plugin chain.

        Args:
            hook_name: The hook attribute name.

        Returns:
            The ordered concrete hook implementations for the hook.
        """
        return tuple(
            hook_impl
            for plugin in self.plugins
            if (hook_impl := self._get_hook_impl(plugin, hook_name)) is not None
        )

    @staticmethod
    def _get_enter_hook_binder(
        plugin: Plugin,
        hook_impl: Callable[..., Any],
    ) -> EnterHookBinder:
        """Return a binder that produces a compiled enter-component hook."""
        if (
            binder := getattr(plugin, "_compiler_bind_enter_component", None)
        ) is not None:
            return cast(EnterHookBinder, binder)

        def bind(
            page_context: PageContext, compile_context: CompileContext
        ) -> CompiledEnterHook:
            def enter_component(
                comp: BaseComponent,
                in_prop_tree: bool,
            ) -> ComponentReplacement:
                return cast(
                    ComponentReplacement,
                    hook_impl(
                        comp,
                        page_context=page_context,
                        compile_context=compile_context,
                        in_prop_tree=in_prop_tree,
                    ),
                )

            return enter_component

        return bind

    @staticmethod
    def _get_leave_hook_binder(
        plugin: Plugin,
        hook_impl: Callable[..., Any],
    ) -> LeaveHookBinder:
        """Return a binder that produces a compiled leave-component hook."""
        if (
            binder := getattr(plugin, "_compiler_bind_leave_component", None)
        ) is not None:
            return cast(LeaveHookBinder, binder)

        def bind(
            page_context: PageContext, compile_context: CompileContext
        ) -> CompiledLeaveHook:
            def leave_component(
                comp: BaseComponent,
                children: tuple[BaseComponent, ...],
                in_prop_tree: bool,
            ) -> ComponentReplacement:
                return cast(
                    ComponentReplacement,
                    hook_impl(
                        comp,
                        children,
                        page_context=page_context,
                        compile_context=compile_context,
                        in_prop_tree=in_prop_tree,
                    ),
                )

            return leave_component

        return bind

    @contextlib.contextmanager
    def eval_page_scope(
        self,
        page: _PageT,
        /,
        **kwargs: Any,
    ) -> Iterator[_PageT]:
        """Enter every plugin's ``eval_page_scope`` context, in plugin order.

        A context entering with a page passes that page on to the later
        plugins' hooks and to the evaluation.

        Args:
            page: The page about to be evaluated.
            kwargs: Additional compiler-specific context.

        Yields:
            The page to evaluate, while all the contexts are entered.
        """
        with contextlib.ExitStack() as stack:
            for hook_impl in self._eval_page_scope_hooks:
                scope = hook_impl(page, **kwargs)
                if scope is None:
                    continue
                if (replacement := stack.enter_context(scope)) is not None:
                    page = replacement
            yield page

    def eval_page(
        self,
        page_fn: PageComponent,
        /,
        *,
        page: PageDefinition,
        **kwargs: Any,
    ) -> PageContext | None:
        """Return the first page context produced by the plugin chain."""
        for hook_impl in self._eval_page_hooks:
            result = hook_impl(page_fn, page=page, **kwargs)
            if result is not None:
                return cast(PageContext, result)
        return None

    def compile_page(
        self,
        page_ctx: PageContext,
        /,
        **kwargs: Any,
    ) -> None:
        """Run all ``compile_page`` hooks in plugin order."""
        for hook_impl in self._compile_page_hooks:
            hook_impl(page_ctx, **kwargs)

    def compile_component(
        self,
        comp: BaseComponent,
        /,
        *,
        page_context: PageContext,
        compile_context: CompileContext,
        in_prop_tree: bool = False,
    ) -> BaseComponent:
        """Walk a component tree once while dispatching cached enter/leave hooks.

        Returns:
            The compiled component root for this subtree.
        """
        enter_hooks = tuple(
            hook_binder(page_context, compile_context)
            for hook_binder in self._enter_component_hook_binders
        )

        if not self._component_hooks_can_replace:
            leave_hooks = tuple(
                hook_binder(page_context, compile_context)
                for hook_binder in self._leave_component_hook_binders
            )

            if len(enter_hooks) == 1 and not leave_hooks:
                return self._compile_component_single_enter_fast_path(
                    comp,
                    enter_hook=enter_hooks[0],
                    page_context=page_context,
                    in_prop_tree=in_prop_tree,
                )

            return self._compile_component_without_replacements(
                comp,
                enter_hooks=enter_hooks,
                leave_hooks=leave_hooks,
                page_context=page_context,
                in_prop_tree=in_prop_tree,
            )

        return self._compile_component_with_replacements(
            comp,
            enter_hooks=enter_hooks,
            leave_hooks=tuple(
                hook_binder(page_context, compile_context)
                for hook_binder in self._leave_component_hook_binders
            ),
            page_context=page_context,
            in_prop_tree=in_prop_tree,
        )

    def _compile_component_without_replacements(
        self,
        comp: BaseComponent,
        /,
        *,
        enter_hooks: tuple[CompiledEnterHook, ...],
        leave_hooks: tuple[CompiledLeaveHook, ...],
        page_context: PageContext,
        in_prop_tree: bool = False,
    ) -> BaseComponent:
        """Walk a component tree when hook plans only observe state.

        Returns:
            The compiled component root for this subtree.
        """

        def visit(
            current_comp: BaseComponent,
            current_in_prop_tree: bool,
        ) -> BaseComponent:
            for hook_impl in enter_hooks:
                hook_impl(
                    current_comp,
                    current_in_prop_tree,
                )

            updated_children: list[BaseComponent] | None = None
            children = current_comp.children
            for index, child in enumerate(children):
                compiled_child = visit(
                    child,
                    current_in_prop_tree,
                )
                if updated_children is None:
                    if compiled_child is child:
                        continue
                    updated_children = list(children[:index])
                updated_children.append(compiled_child)
            if updated_children is not None:
                current_comp = page_context.own(current_comp)
                current_comp.children = updated_children

            if isinstance(current_comp, Component):
                for prop_component in current_comp._get_components_in_props():
                    visit(
                        prop_component,
                        True,
                    )

            if leave_hooks:
                compiled_children = tuple(current_comp.children)
                for hook_impl in leave_hooks:
                    hook_impl(
                        current_comp,
                        compiled_children,
                        current_in_prop_tree,
                    )

            return current_comp

        return visit(
            comp,
            in_prop_tree,
        )

    def _compile_component_single_enter_fast_path(
        self,
        comp: BaseComponent,
        /,
        *,
        enter_hook: CompiledEnterHook,
        page_context: PageContext,
        in_prop_tree: bool = False,
    ) -> BaseComponent:
        """Walk a component tree for the common one-enter-hook fast path.

        Returns:
            The compiled component root for this subtree.
        """

        def visit(
            current_comp: BaseComponent,
            current_in_prop_tree: bool,
        ) -> BaseComponent:
            enter_hook(
                current_comp,
                current_in_prop_tree,
            )

            updated_children: list[BaseComponent] | None = None
            children = current_comp.children
            for index, child in enumerate(children):
                compiled_child = visit(
                    child,
                    current_in_prop_tree,
                )
                if updated_children is None:
                    if compiled_child is child:
                        continue
                    updated_children = list(children[:index])
                updated_children.append(compiled_child)
            if updated_children is not None:
                current_comp = page_context.own(current_comp)
                current_comp.children = updated_children

            if isinstance(current_comp, Component):
                for prop_component in current_comp._get_components_in_props():
                    visit(
                        prop_component,
                        True,
                    )

            return current_comp

        return visit(
            comp,
            in_prop_tree,
        )

    def _compile_component_with_replacements(
        self,
        comp: BaseComponent,
        /,
        *,
        enter_hooks: tuple[CompiledEnterHook, ...],
        leave_hooks: tuple[CompiledLeaveHook, ...],
        page_context: PageContext,
        in_prop_tree: bool = False,
    ) -> BaseComponent:
        """Walk a component tree while honoring hook replacements.

        Returns:
            The compiled component root for this subtree.
        """
        apply_replacement = self._apply_replacement

        def visit_children(
            children: Sequence[BaseComponent],
            current_in_prop_tree: bool,
        ) -> tuple[BaseComponent, ...]:
            if not children:
                return ()

            updated_children: list[BaseComponent] | None = None
            for index, child in enumerate(children):
                compiled_child = visit(
                    child,
                    current_in_prop_tree,
                )
                if updated_children is None:
                    if compiled_child is child:
                        continue
                    updated_children = list(children[:index])
                updated_children.append(compiled_child)
            if updated_children is None:
                return children if isinstance(children, tuple) else tuple(children)
            return tuple(updated_children)

        def visit(
            current_comp: BaseComponent,
            current_in_prop_tree: bool,
        ) -> BaseComponent:
            compiled_component = current_comp
            structural_children: tuple[BaseComponent, ...] | None = None

            for hook_impl in enter_hooks:
                compiled_component, structural_children = apply_replacement(
                    compiled_component,
                    structural_children,
                    hook_impl(
                        compiled_component,
                        current_in_prop_tree,
                    ),
                )

            if structural_children is None:
                structural_children = tuple(compiled_component.children)
            compiled_children = visit_children(
                structural_children,
                current_in_prop_tree,
            )
            if isinstance(compiled_component, Component):
                for prop_component in compiled_component._get_components_in_props():
                    visit(
                        prop_component,
                        True,
                    )

            for hook_impl in leave_hooks:
                compiled_component, replacement_children = apply_replacement(
                    compiled_component,
                    compiled_children,
                    hook_impl(
                        compiled_component,
                        compiled_children,
                        current_in_prop_tree,
                    ),
                )
                if replacement_children is not compiled_children:
                    assert replacement_children is not None
                    # Re-walking fires enter/leave again on any child objects
                    # carried over from the original children tuple. Observing
                    # collectors dedupe by dict key, so this is idempotent for
                    # today's plugins; stateful side effects on the page
                    # context would be double-applied.
                    compiled_children = visit_children(
                        replacement_children,
                        current_in_prop_tree,
                    )

            current = compiled_component.children
            if len(compiled_children) != len(current) or any(
                a is not b for a, b in zip(compiled_children, current, strict=True)
            ):
                compiled_component = page_context.own(compiled_component)
                compiled_component.children = list(compiled_children)
            return compiled_component

        return visit(
            comp,
            in_prop_tree,
        )

    @staticmethod
    def _apply_replacement(
        comp: BaseComponent,
        children: tuple[BaseComponent, ...] | None,
        replacement: ComponentReplacement,
    ) -> tuple[BaseComponent, tuple[BaseComponent, ...] | None]:
        """Apply a plugin replacement to the current component state.

        Args:
            comp: The current component.
            children: The current structural children.
            replacement: The plugin-supplied replacement.

        Returns:
            The updated component and structural children pair.
        """
        if replacement is None:
            return comp, children
        if isinstance(replacement, tuple):
            return replacement
        return replacement, children


@dataclasses.dataclass(slots=True, kw_only=True, eq=False)
class PageContext(BaseContext):
    """Mutable compilation state for a single page."""

    _get_usage: ClassVar[str | None] = "during page compilation"

    name: str
    route: str
    root_component: BaseComponent
    imports: list[ParsedImportDict] = dataclasses.field(default_factory=list)
    module_code: dict[str, None] = dataclasses.field(default_factory=dict)
    hooks: dict[str, VarData | None] = dataclasses.field(default_factory=dict)
    dynamic_imports: set[str] = dataclasses.field(default_factory=set)
    refs: dict[str, None] = dataclasses.field(default_factory=dict)
    app_wrap_components: dict[tuple[int, str], Component] = dataclasses.field(
        default_factory=dict
    )
    frontend_imports: ParsedImportDict = dataclasses.field(default_factory=dict)
    output_path: str | None = None
    output_code: str | None = None
    # Set by the incremental renderer when all template inputs can be hashed.
    render_digest: str | None = None
    source_module: str | None = None
    # Source files read while evaluating this page, when a recorder is installed.
    source_files: set[str] = dataclasses.field(default_factory=set)
    # The page's unique-name generator state after evaluation, resumed for its
    # render so its generated names never depend on other pages.
    unique_name_state: Any = None
    # The auto-memo components this page's output imports, by registry key
    # (filled by ``MemoizeStatefulPlugin``).
    memo_uses: dict[tuple[str, str | None], Any] = dataclasses.field(
        default_factory=dict
    )
    # Stack of ``id(component)`` for components whose subtree is
    # memoize-suppressed. Populated by ``MemoizeStatefulPlugin`` when it
    # encounters a ``MemoizationLeaf``-style snapshot boundary and popped on
    # the matching ``leave_component``. Non-empty iff we are inside such a
    # subtree.
    memoize_suppressor_stack: list[int] = dataclasses.field(default_factory=list)
    # Local client state names used by this page's body, including the parts
    # the memoize plugin moved into their own modules; the page scope claims
    # them so the outermost user owns the slot.
    client_state_names: set[str] = dataclasses.field(default_factory=set)
    # Maps both the user-owned original's ``id()`` and the clone's ``id()`` to
    # the page-local clone. Lets the walker and plugins rebind children, style,
    # or event_triggers on a page-local copy without mutating a user-owned
    # instance that may be referenced from another route.
    _owned: dict[int, BaseComponent] = dataclasses.field(default_factory=dict)
    # Strong references to originals keyed by ``id()`` above. Without these,
    # an original that is only reachable through ``_owned``'s int key can be
    # garbage collected, and Python may recycle its ``id()`` for a fresh
    # component, causing ``own()`` to hand back the wrong clone.
    _owned_refs: list[BaseComponent] = dataclasses.field(default_factory=list)

    def own(self, comp: _BaseComponentT) -> _BaseComponentT:
        """Return a page-local copy of ``comp``, cloning on first encounter.

        Repeated calls with the same original return the same clone, so
        mutations from several plugins accumulate on one instance.

        Args:
            comp: The component the caller is about to mutate.

        Returns:
            A component the caller may freely mutate without touching any
            user-owned instance.
        """
        existing = self._owned.get(id(comp))
        if existing is not None:
            return cast("_BaseComponentT", existing)
        new = copy.copy(comp)
        self._owned[id(comp)] = new
        self._owned[id(new)] = new
        self._owned_refs.append(comp)
        return new

    def merged_imports(self, *, collapse: bool = False) -> ParsedImportDict:
        """Return the imports accumulated for this page.

        Args:
            collapse: Whether to collapse duplicate imports.

        Returns:
            The merged page imports.
        """
        imports = merge_imports(*self.imports) if self.imports else {}
        return collapse_imports(imports) if collapse else imports

    def custom_code_dict(self) -> dict[str, None]:
        """Return custom-code snippets keyed like legacy collectors.

        Returns:
            The page custom code keyed by snippet.
        """
        return dict(self.module_code)


@dataclasses.dataclass(slots=True, kw_only=True, eq=False)
class CompileContext(BaseContext):
    """Mutable compilation state for an entire compile run."""

    _get_usage: ClassVar[str | None] = "during compilation"

    app: App | None = None
    pages: Sequence[PageDefinition]
    hooks: CompilerHooks = dataclasses.field(default_factory=CompilerHooks)
    compiled_pages: dict[str, PageContext] = dataclasses.field(default_factory=dict)
    all_imports: ParsedImportDict = dataclasses.field(default_factory=dict)
    app_wrap_components: dict[tuple[int, str], Component] = dataclasses.field(
        default_factory=dict
    )
    # Routes whose evaluation defined new state classes, mapped to the full
    # names of the states each page defined.
    stateful_routes: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    # Auto-memoize wrapper tags seen during the tree walk (populated by
    # ``MemoizeStatefulPlugin``).
    memoize_wrappers: dict[str, None] = dataclasses.field(default_factory=dict)
    # Reused pages need their wrappers to survive rewrites of sibling pages.
    separate_page_memos: bool = False
    # Compiler-generated memo definitions for auto-memoized stateful wrappers.
    # Only incremental builds share a content-addressed (tag, None) file. Wrappers
    # scoped to a user memo body retain the owner module. Any avoids a
    # circular import with reflex_base.components.memo.
    auto_memo_components: dict[tuple[str, str | None], Any] = dataclasses.field(
        default_factory=dict
    )
    # The auto memo tags the app root imports, including those a page also
    # uses (filled when the app root is built).
    app_root_memo_keys: set[str] = dataclasses.field(default_factory=set)

    def compile(
        self,
        *,
        evaluate_progress: Callable[[], None] | None = None,
        render_progress: Callable[[], None] | None = None,
        render_page: Callable[[PageContext], tuple[str, str]] | None = None,
        page_source_recorder: Callable[[], AbstractContextManager[set[str]]]
        | None = None,
        **kwargs: Any,
    ) -> dict[str, PageContext]:
        """Compile all configured pages through the plugin pipeline.

        Args:
            evaluate_progress: Callback invoked after each page evaluation.
            render_progress: Callback invoked after each page render.
            render_page: Optional renderer for a collected page context.
            page_source_recorder: Optional dependency recorder for this compile only.
            kwargs: Additional compiler-specific context.

        Returns:
            The compiled page contexts keyed by route.
        """
        from reflex.compiler import compiler
        from reflex.state import all_base_state_classes
        from reflex_base.components.memo import registration_owner
        from reflex_base.vars.base import (
            names_before_first_compile,
            restore_unique_variable_name_state,
            seed_unique_variable_names,
            unique_names_seeded,
            unique_variable_name_state,
        )

        # The names drawn before the compile (at import, in the serving
        # process) stay taken: whatever draws names after the pages must not
        # repeat them.
        names_before = names_before_first_compile()
        seeded = unique_names_seeded()
        self.ensure_context_attached()
        self.compiled_pages.clear()
        # Keep the aggregate available to later plugin hooks without copying
        # every earlier page's imports on each iteration.
        all_imports: defaultdict[str, list[ImportVar]] = defaultdict(list)
        seen: dict[str, set[ImportVar]] = {}
        self.all_imports = all_imports
        self.app_wrap_components.clear()
        self.stateful_routes.clear()
        self.memoize_wrappers.clear()
        self.auto_memo_components.clear()
        self.app_root_memo_keys.clear()

        if render_page is None:
            render_page = compiler.compile_page_from_context
        for page in self.pages:
            n_states_before = len(all_base_state_classes)
            # Names generated for a page are a function of the page alone, so
            # recompiling any subset of pages reproduces them (see
            # ``seed_unique_variable_names``).
            seed_unique_variable_names(page.route)
            # Memos registered while this page evaluates (e.g. from modules
            # imported inside the page function) are owned by this route. The
            # recorder also sees what the plugins' page scopes read.
            with (
                registration_owner(page.route),
                page_source_recorder()
                if page_source_recorder is not None
                else contextlib.nullcontext() as read_set,
                self.hooks.eval_page_scope(
                    page, compile_context=self, **kwargs
                ) as scoped_page,
            ):
                page_fn = scoped_page.component
                page_ctx = self.hooks.eval_page(
                    page_fn,
                    page=scoped_page,
                    compile_context=self,
                    **kwargs,
                )
            if read_set is not None and page_ctx is not None:
                page_ctx.source_files = read_set
            if page_ctx is None:
                page_name = getattr(page_fn, "__name__", repr(page_fn))
                msg = (
                    f"No compiler plugin was able to evaluate page {page.route!r} "
                    f"({page_name})."
                )
                raise RuntimeError(msg)
            if page_ctx.route in self.compiled_pages:
                msg = f"Duplicate compiled page route {page_ctx.route!r}."
                raise RuntimeError(msg)

            if len(all_base_state_classes) > n_states_before:
                # Record which states this page defined (registration order is
                # insertion order), so the compile cache can fingerprint the
                # page's contribution to the contexts file.
                self.stateful_routes[page.route] = list(all_base_state_classes)[
                    n_states_before:
                ]

            if seeded:
                page_ctx.unique_name_state = unique_variable_name_state()
            self.compiled_pages[page_ctx.route] = page_ctx

            if evaluate_progress is not None:
                evaluate_progress()

        for page, page_ctx in zip(
            self.pages,
            self.compiled_pages.values(),
            strict=True,
        ):
            if seeded:
                restore_unique_variable_name_state(page_ctx.unique_name_state)
                page_ctx.unique_name_state = None
            with page_ctx:
                page_ctx.root_component = self.hooks.compile_component(
                    page_ctx.root_component,
                    page_context=page_ctx,
                    compile_context=self,
                )
                self.hooks.compile_page(
                    page_ctx,
                    page=page,
                    compile_context=self,
                    **kwargs,
                )
            page_ctx.frontend_imports = page_ctx.merged_imports()
            for lib, fields in page_ctx.frontend_imports.items():
                _accumulate(all_imports, seen, lib, fields)
            self.app_wrap_components.update(page_ctx.app_wrap_components)
            page_ctx.output_path, page_ctx.output_code = render_page(page_ctx)

            if render_progress is not None:
                render_progress()

        # Whatever compiles after the pages (app root, memo modules) starts
        # from the same state on every compile, and never repeats a name the
        # process drew before the pages.
        seed_unique_variable_names("app", reserved=names_before)
        return self.compiled_pages

    def absorb(self, other: CompileContext, pages: Sequence[PageDefinition]) -> None:
        """Adopt the pages another context compiled, so none is compiled twice.

        Merges the other context's per-page results and app-wide accumulations
        into this one and orders the compiled pages by ``pages``, which becomes
        this context's page list.

        Args:
            other: A context that compiled a disjoint set of pages.
            pages: The complete page list, in compile order.
        """
        compiled = {**self.compiled_pages, **other.compiled_pages}
        self.pages = pages
        self.compiled_pages = {page.route: compiled[page.route] for page in pages}
        self.all_imports = merge_parsed_imports(
            *(page.frontend_imports for page in self.compiled_pages.values())
        )
        # Visit memo bodies in page order, including client-state declarations
        # that were lifted out of a page into an automatic memo.
        self.app_wrap_components = {}
        self.auto_memo_components = {}
        for page_ctx in self.compiled_pages.values():
            self.app_wrap_components.update(page_ctx.app_wrap_components)
            self.auto_memo_components.update(page_ctx.memo_uses)
        # In page order, like a compile that evaluated every page.
        stateful_routes = {**self.stateful_routes, **other.stateful_routes}
        self.stateful_routes = {
            page.route: stateful_routes[page.route]
            for page in pages
            if page.route in stateful_routes
        }
        self.memoize_wrappers.update(other.memoize_wrappers)


__all__ = [
    "BaseContext",
    "CompileContext",
    "CompilerHooks",
    "ComponentAndChildren",
    "PageContext",
    "PageDefinition",
]
