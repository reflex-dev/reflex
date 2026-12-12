"""Compiler for the reflex apps."""

from __future__ import annotations

import collections
import dataclasses
import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from inspect import getattr_static, getmodule
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from reflex_base import constants, otel
from reflex_base.components.app_wraps import collect_var_app_wraps_in_subtree
from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentStyle,
    evaluate_style_namespaces,
)
from reflex_base.components.memo import (
    MEMOS,
    MemoComponentDefinition,
    MemoDefinition,
    MemoFunctionDefinition,
    create_component_memo,
    reset_memo_component_classes,
)
from reflex_base.config import get_config
from reflex_base.constants.compiler import PageNames, ResetStylesheet
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import environment
from reflex_base.plugins import CompileContext, CompilerHooks, PageContext, Plugin
from reflex_base.registry import RegistrationContext, _default_bundled_libraries
from reflex_base.utils import log, memo_paths
from reflex_base.utils.exceptions import ReflexError, ReflexRuntimeError
from reflex_base.utils.format import to_title_case
from reflex_base.utils.imports import (
    ABSOLUTE_IMPORT_PREFIXES,
    ImportVar,
    ParsedImportDict,
)
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.sequence import LiteralStringVar
from reflex_components_core.base.app_wrap import AppWrap
from reflex_components_core.base.fragment import Fragment
from reflex_components_radix.plugin import RadixThemesPlugin
from rich.progress import Progress

from reflex.assets import AssetPathStr, _unlinked_shared_assets
from reflex.compiler import templates, utils
from reflex.compiler.plugins import default_page_plugins
from reflex.compiler.plugins.memoize import MemoizeStatefulPlugin, scope_memo_body_hooks
from reflex.state import BaseState, state_snapshot_hashes
from reflex.utils import console, frontend_skeleton, path_ops, prerequisites
from reflex.utils.exec import get_compile_context, is_prod_mode
from reflex.utils.prerequisites import get_web_dir

logger = logging.getLogger(__name__)

RADIX_THEMES_STYLESHEET = "@radix-ui/themes/styles.css"


def _set_progress_total(
    progress: Progress | console.PoorProgress,
    task: Any,
    total: int,
) -> None:
    """Update a task total for either rich or fallback progress bars."""
    progress.update(task, total=total)


def _apply_common_imports(
    imports: dict[str, list[ImportVar]],
):
    imports.setdefault("@emotion/react", []).append(ImportVar("jsx"))
    imports.setdefault("react", []).extend(
        [ImportVar("Fragment"), ImportVar("useEffect")],
    )


def _extend_imports_in_place(
    target: dict[str, list[ImportVar]],
    import_dict: dict[str, Any] | tuple[tuple[str, Any], ...],
) -> None:
    """Append imports to an existing parsed import dict.

    Args:
        target: The import dictionary to update.
        import_dict: The imports to append.
    """
    for lib, fields in (
        import_dict if isinstance(import_dict, tuple) else import_dict.items()
    ):
        lib = "$" + lib if lib.startswith(ABSOLUTE_IMPORT_PREFIXES) else lib
        target_fields = target.setdefault(lib, [])
        if isinstance(fields, (list, tuple, set)):
            target_fields.extend(
                ImportVar(field) if isinstance(field, str) else field
                for field in fields
            )
        else:
            target_fields.append(
                ImportVar(fields) if isinstance(fields, str) else fields
            )


def _compile_document_root(root: Component) -> str:
    """Compile the document root.

    Args:
        root: The document root to compile.

    Returns:
        The compiled document root.
    """
    document_root_imports = root._get_all_imports()
    _apply_common_imports(document_root_imports)
    return templates.document_root_template(
        imports=utils.compile_imports(document_root_imports),
        document=root.render(),
    )


def _normalize_library_name(lib: str) -> str:
    """Normalize the library name.

    Args:
        lib: The library name to normalize.

    Returns:
        The normalized library name.
    """
    if lib == "react":
        return "React"
    return (
        lib
        .replace("$/", "")
        .replace("@", "")
        .replace("/", "_")
        .replace("-", "_")
        .replace(".", "_")
    )


def _get_window_libraries() -> list[tuple[str, str]]:
    """Build distinct JavaScript aliases for bundled libraries and subpaths.

    Returns:
        Library aliases paired with their original module paths.
    """
    used_aliases: set[str] = set()
    window_libraries: list[tuple[str, str]] = []
    for library in dict.fromkeys(
        RegistrationContext.ensure_context().bundled_libraries
    ):
        base_alias = _normalize_library_name(library)
        alias = base_alias
        suffix = 2
        while alias in used_aliases:
            alias = f"{base_alias}_{suffix}"
            suffix += 1
        used_aliases.add(alias)
        window_libraries.append((alias, library))
    return window_libraries


def _compile_app(
    app_root: Component, hydrate_fallback_export: str | None = None
) -> str:
    """Compile the app template component.

    Args:
        app_root: The app root to compile.
        hydrate_fallback_export: The exported name of the hydrate-fallback memo
            component to re-export as ``HydrateFallback``, or None for no fallback.

    Returns:
        The compiled app.
    """
    window_libraries = _get_window_libraries()
    lazy_window_libraries = []
    if get_config().frontend_lazy_bundled_libraries:
        core_libraries = set(_default_bundled_libraries())
        lazy_window_libraries = [
            library for library in window_libraries if library[1] not in core_libraries
        ]
        window_libraries = [
            library for library in window_libraries if library[1] in core_libraries
        ]

    app_root_imports = _import_auto_memos_from_route_module(
        app_root._get_all_imports(), None
    )
    _apply_common_imports(app_root_imports)

    return templates.app_root_template(
        imports=utils.compile_imports(app_root_imports),
        custom_codes=app_root._get_all_custom_code(),
        hooks=app_root._get_all_hooks(),
        window_libraries=window_libraries,
        lazy_window_libraries=lazy_window_libraries,
        render=app_root.render(),
        dynamic_imports=app_root._get_all_dynamic_imports(),
        hydrate_fallback_export=hydrate_fallback_export,
    )


def _import_auto_memos_from_route_module(
    imports: ParsedImportDict, route: str | None
) -> dict[str, list[ImportVar]]:
    """Import a page's auto memos from its own route module.

    The route module defines or re-exports them wherever the compiler places
    them, so the page's code doesn't depend on the other pages.

    Args:
        imports: The page's imports.
        route: The route of the page, or None for the app root.

    Returns:
        A copy of the imports, the placeholder library replaced.
    """
    return {
        (
            utils.get_route_memo_specifier(route)
            if library == memo_paths.AUTO_MEMO_LIBRARY
            else library
        ): list(fields)
        for library, fields in imports.items()
    }


def _compile_theme(theme: str) -> str:
    """Compile the theme.

    Args:
        theme: The theme to compile.

    Returns:
        The compiled theme.
    """
    return templates.theme_template(theme=theme)


def _resolve_default_color_mode(theme: Component | None) -> str:
    """Resolve the app's compile-time default color mode.

    An explicit theme appearance ("light"/"dark") takes precedence over the
    ``Config.default_color_mode`` option; "inherit", no appearance, or a
    non-literal appearance Var falls back to the config value.

    Args:
        theme: The top-level app theme, if any.

    Returns:
        One of "system", "light", or "dark".
    """
    appearance = getattr(theme, "appearance", None)
    if appearance is not None:
        appearance_var = LiteralVar.create(appearance)
        if (
            isinstance(appearance_var, LiteralStringVar)
            and appearance_var._var_value != "inherit"
        ):
            return appearance_var._var_value
    return get_config().default_color_mode


def _compile_contexts(
    state: type[BaseState] | None,
    theme: Component | None,
    *,
    component_imports: ParsedImportDict | None = None,
) -> str:
    """Compile the initial state and contexts.

    Args:
        state: The app state.
        theme: The top-level app theme.
        component_imports: Optional accumulator for initial component dependencies.

    Returns:
        The compiled context file.
    """
    default_color_mode = str(LiteralVar.create(_resolve_default_color_mode(theme)))
    disable_react_owner_stacks = (
        not is_prod_mode() and not environment.REFLEX_REACT_OWNER_STACKS.get()
    )
    initial_state, initial_state_json = (
        utils._compile_initial_state(state, component_imports=component_imports)
        if state
        else (None, None)
    )

    return (
        templates.context_template(
            initial_state=initial_state,
            initial_state_json=initial_state_json,
            initial_state_hashes=state_snapshot_hashes(initial_state),
            state_name=state.get_name(),
            state_schema=state._to_frontend_schema(),
            client_storage=utils.compile_client_storage(state),
            is_dev_mode=not is_prod_mode(),
            default_color_mode=default_color_mode,
            disable_react_owner_stacks=disable_react_owner_stacks,
        )
        if state and initial_state is not None
        else templates.context_template(
            is_dev_mode=not is_prod_mode(),
            default_color_mode=default_color_mode,
            disable_react_owner_stacks=disable_react_owner_stacks,
        )
    )


def _compile_page(component: BaseComponent, route: str) -> str:
    """Compile the component.

    Args:
        component: The component to compile.
        route: The route the page is compiled for.

    Returns:
        The compiled component.
    """
    imports = component._get_all_imports()
    _apply_common_imports(imports)
    imports = utils.compile_imports(imports)

    # Compile the code to render the component.
    return templates.page_template(
        imports=imports,
        dynamic_imports=sorted(component._get_all_dynamic_imports()),
        custom_codes=component._get_all_custom_code(),
        hooks=component._get_all_hooks(),
        render=component.render(),
        route=route,
    )


def compile_root_stylesheet(
    stylesheets: list[str],
    reset_style: bool = True,
    plugins: Sequence[Plugin] | None = None,
) -> tuple[str, str]:
    """Compile the root stylesheet.

    Args:
        stylesheets: The stylesheets to include in the root stylesheet.
        reset_style: Whether to include CSS reset for margin and padding.
        plugins: The effective plugins for the active compile.

    Returns:
        The path and code of the compiled root stylesheet.
    """
    output_path = utils.get_root_stylesheet_path()

    code = _compile_root_stylesheet(stylesheets, reset_style, plugins)

    return output_path, code


def _validate_stylesheet(stylesheet_full_path: Path, assets_app_path: Path) -> None:
    """Validate the stylesheet.

    Args:
        stylesheet_full_path: The stylesheet to validate.
        assets_app_path: The path to the assets directory.

    Raises:
        ValueError: If the stylesheet is not supported.
        FileNotFoundError: If the stylesheet is not found.
    """
    suffix = stylesheet_full_path.suffix[1:] if stylesheet_full_path.suffix else ""
    if suffix not in constants.Reflex.STYLESHEETS_SUPPORTED:
        msg = f"Stylesheet file {stylesheet_full_path} is not supported."
        raise ValueError(msg)
    if not stylesheet_full_path.absolute().is_relative_to(assets_app_path.absolute()):
        msg = f"Cannot include stylesheets from outside the assets directory: {stylesheet_full_path}"
        raise FileNotFoundError(msg)
    if not stylesheet_full_path.name:
        msg = f"Stylesheet file name cannot be empty: {stylesheet_full_path}"
        raise ValueError(msg)
    if (
        len(
            stylesheet_full_path
            .absolute()
            .relative_to(assets_app_path.absolute())
            .parts
        )
        == 1
        and stylesheet_full_path.stem == PageNames.STYLESHEET_ROOT
    ):
        msg = f"Stylesheet file name cannot be '{PageNames.STYLESHEET_ROOT}': {stylesheet_full_path}"
        raise ValueError(msg)


def _compile_root_stylesheet(
    stylesheets: list[str],
    reset_style: bool = True,
    plugins: Sequence[Plugin] | None = None,
) -> str:
    """Compile the root stylesheet.

    Args:
        stylesheets: The stylesheets to include in the root stylesheet.
        reset_style: Whether to include CSS reset for margin and padding.
        plugins: The effective plugins for the active compile.

    Returns:
        The compiled root stylesheet.

    Raises:
        FileNotFoundError: If a specified stylesheet in assets directory does not exist.
    """
    # Add stylesheets from plugins.
    sheets = []

    # Add CSS reset if enabled
    if reset_style:
        # Reference the vendored style reset file (automatically copied from .templates/web)
        sheets.append(f"./{ResetStylesheet.FILENAME}")

    active_plugins = get_config().plugins if plugins is None else plugins
    sheets.extend([
        sheet for plugin in active_plugins for sheet in plugin.get_stylesheet_paths()
    ])

    failed_to_import_sass = False
    assets_app_path = Path.cwd() / constants.Dirs.APP_ASSETS

    # The path of each stylesheet below the assets directory, and its file.
    stylesheets_files: list[tuple[Path, Path]] = []
    stylesheets_urls = []

    for stylesheet in stylesheets:
        if not utils.is_valid_url(stylesheet):
            # check if stylesheet provided exists. An rx.asset url carries the
            # frontend_path prefix, which is not part of the file's path, and a
            # version query, which is dropped: the bundler versions the
            # compiled stylesheet.
            url = (
                stylesheet._raw_path
                if isinstance(stylesheet, AssetPathStr)
                else stylesheet
            )
            asset_path = url.partition("?")[0].strip("/")
            stylesheet_full_path = assets_app_path / asset_path

            # A shared asset that could not be symlinked into the assets
            # directory is read from its source.
            if (source := _unlinked_shared_assets.get(asset_path)) is not None:
                _validate_stylesheet(stylesheet_full_path, assets_app_path)
                stylesheets_files.append((Path(asset_path), Path(source)))
                continue

            if not stylesheet_full_path.exists():
                msg = f"The stylesheet file {stylesheet_full_path} does not exist."
                raise FileNotFoundError(msg)

            if stylesheet_full_path.is_dir():
                all_files = (
                    file
                    for ext in constants.Reflex.STYLESHEETS_SUPPORTED
                    for file in stylesheet_full_path.rglob("*." + ext)
                )
                for file in all_files:
                    if file.is_dir():
                        continue
                    # Validate the stylesheet.
                    _validate_stylesheet(file, assets_app_path)
                    stylesheets_files.append((file.relative_to(assets_app_path), file))

            else:
                # Validate the stylesheet.
                _validate_stylesheet(stylesheet_full_path, assets_app_path)
                stylesheets_files.append((Path(asset_path), stylesheet_full_path))
        else:
            stylesheets_urls.append(stylesheet)

    sheets.extend(dict.fromkeys(stylesheets_urls))

    for asset_path, stylesheet in stylesheets_files:
        target_path = asset_path.with_suffix(".css")
        target = get_web_dir() / constants.Dirs.STYLES / target_path

        target.parent.mkdir(parents=True, exist_ok=True)

        if stylesheet.suffix == ".css":
            path_ops.cp(src=stylesheet, dest=target, overwrite=True)
        else:
            try:
                from sass import compile as sass_compile

                target.write_text(
                    # libsass is untyped; compiling from a filename returns the CSS.
                    data=cast(
                        "str",
                        sass_compile(
                            filename=str(stylesheet),
                            output_style="compressed",
                        ),
                    ),
                    encoding="utf8",
                )
            except ImportError:
                failed_to_import_sass = True

        # Use POSIX separators: this string is emitted verbatim into a CSS
        # `@import url(...)`, where a backslash is an escape introducer, not a
        # path separator, so `str(target_path)` would break nested stylesheets
        # on Windows.
        str_target_path = "./" + target_path.as_posix()
        sheets.append(str_target_path) if str_target_path not in sheets else None

    if failed_to_import_sass:
        logger.error(
            'The `libsass` package is required to compile sass/scss stylesheet files. Run `pip install "libsass>=0.23.0"`.'
        )

    return templates.styles_template(stylesheets=sheets)


def _compile_component(component: Component) -> str:
    """Compile a single component.

    Args:
        component: The component to compile.

    Returns:
        The compiled component.
    """
    return templates.component_template(component=component)


@dataclasses.dataclass
class _MemoGroup:
    """Accumulator for memos compiled into one module."""

    components: list[dict] = dataclasses.field(default_factory=list)
    functions: list[dict] = dataclasses.field(default_factory=list)
    imports: dict[str, list[ImportVar]] = dataclasses.field(default_factory=dict)
    dynamic_imports: list[str] = dataclasses.field(default_factory=list)
    custom_code: list[str] = dataclasses.field(default_factory=list)
    # Memos the module exports from the modules holding them, by library.
    reexports: dict[str, set[str]] = dataclasses.field(default_factory=dict)

    def add_component(
        self, render: dict, memo_imports: dict[str, list[ImportVar]]
    ) -> None:
        self.components.append(render)
        _extend_imports_in_place(self.imports, memo_imports)
        self.dynamic_imports.extend(sorted(render.get("dynamic_imports", []) or []))
        self.custom_code.extend(render.get("custom_code", []) or [])

    def add_function(
        self, render: dict, memo_imports: dict[str, list[ImportVar]]
    ) -> None:
        self.functions.append(render)
        _extend_imports_in_place(self.imports, memo_imports)


# Imports every memo module needs regardless of its body: ``isTrue`` for prop
# coercion. The component wrapper import (``memo`` from React by default)
# rides on each definition's ``wrapper`` var data instead, so a module whose
# memos swap or drop the default wrapper doesn't import it. Shared by the
# grouped and un-mirrored compile paths so they can't drift apart.
_MEMO_BASE_IMPORTS: dict[str, list[ImportVar]] = {
    f"$/{constants.Dirs.STATE_PATH}": [ImportVar(tag="isTrue")],
}

# The name a dynamic import statement declares, as ``Card`` in
# ``const Card = ClientSide(...)`` of a NoSSRComponent.
_DYNAMIC_IMPORT_NAME = re.compile(r"\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)")


def _auto_memo_tags(imports: ParsedImportDict) -> set[str]:
    """Return the auto memos a module imports.

    Args:
        imports: The module's imports.

    Returns:
        The tags imported from :data:`memo_paths.AUTO_MEMO_LIBRARY`.
    """
    return {var.tag for var in imports.get(memo_paths.AUTO_MEMO_LIBRARY, ()) if var.tag}


def _reachable_auto_memos(
    imports: ParsedImportDict,
    auto_memo_imports: dict[str, dict[str, list[ImportVar]]],
    module_imports: dict[str, dict[str, list[ImportVar]]],
) -> set[str]:
    """Return the auto memos a module loads, directly or through other memos.

    Args:
        imports: The module's imports.
        auto_memo_imports: The imports of each auto memo, by tag.
        module_imports: The imports of each ``@rx.memo`` module, by library.

    Returns:
        The tags of the auto memos reachable from the module.
    """
    tags: set[str] = set()
    modules: set[str] = set()
    pending = [imports]
    while pending:
        current = pending.pop()
        for tag in _auto_memo_tags(current) - tags:
            tags.add(tag)
            if (nested := auto_memo_imports.get(tag)) is not None:
                pending.append(nested)
        for library in (current.keys() & module_imports.keys()) - modules:
            modules.add(library)
            pending.append(module_imports[library])
    return tags


def _split_clashing_auto_memos(
    tags: Iterable[str],
    auto_memo_imports: dict[str, dict[str, list[ImportVar]]],
    auto_memo_dynamic_imports: Mapping[str, Iterable[str]],
) -> list[list[str]]:
    """Split auto memos into groups that can share a module.

    Two memos importing one name differently, such as two ``Card`` components
    from different libraries, would bind it twice in one module, and so would
    two memos importing a library's default export under different names. A
    dynamic import declares its name instead, so it binds it alike only with
    the same statement.

    Args:
        tags: The tags of the memos, in the order to place them.
        auto_memo_imports: The imports of each auto memo, by tag.
        auto_memo_dynamic_imports: The dynamic import statements of each auto
            memo, by tag.

    Returns:
        The tags of each group, the group of the first memo first.
    """
    # Each name a memo binds maps to its import, and each library path it
    # imports a default export from maps to that import.
    groups: list[tuple[list[str], dict[str | tuple[str, str], object]]] = []
    for tag in tags:
        bindings: dict[str | tuple[str, str], object] = {}
        for library, fields in auto_memo_imports[tag].items():
            for var in fields:
                if name := var.alias or var.tag:
                    bindings[name] = (library, var)
                if var.is_default:
                    bindings[library, var.package_path] = var
        for statement in auto_memo_dynamic_imports.get(tag, ()):
            if (declared := _DYNAMIC_IMPORT_NAME.match(statement)) is not None:
                bindings[declared[1]] = statement
        for group in groups:
            if all(
                group[1].get(key, value) == value for key, value in bindings.items()
            ):
                break
        else:
            group = ([], {})
            groups.append(group)
        group_tags, group_bindings = group
        group_tags.append(tag)
        group_bindings.update(bindings)
    return [group_tags for group_tags, _ in groups]


def _place_auto_memos(
    auto_memo_imports: dict[str, dict[str, list[ImportVar]]],
    auto_memo_dynamic_imports: Mapping[str, Iterable[str]],
    module_imports: dict[str, dict[str, list[ImportVar]]],
    route_imports: dict[tuple[str, ...], ParsedImportDict],
) -> dict[str, tuple[str, ...]]:
    """Choose the module each auto memo is defined in.

    A memo that one route loads is defined in that route's module, a memo that
    the app root loads in the app root's module, and the memos loaded by the
    same set of routes share a module, so a page loads no memo it doesn't use.
    Memos whose imports clash are split across modules (see
    :func:`_split_clashing_auto_memos`): the groups after the first go to
    shared modules named after the memos they hold.

    Args:
        auto_memo_imports: The imports of each auto memo, by tag.
        auto_memo_dynamic_imports: The dynamic import statements of each auto
            memo, by tag.
        module_imports: The imports of each ``@rx.memo`` module, by library.
        route_imports: The imports of each page, and of the app root, by the
            segments of their route module.

    Returns:
        The path segments of the module holding each memo, by tag.
    """
    users: dict[str, set[tuple[str, ...]]] = {tag: set() for tag in auto_memo_imports}
    for route_segments, imports in route_imports.items():
        for tag in _reachable_auto_memos(imports, auto_memo_imports, module_imports):
            if tag in users:
                users[tag].add(route_segments)
    app_root = utils.get_route_memo_segments(None)
    by_users: collections.defaultdict[frozenset[tuple[str, ...]], list[str]] = (
        collections.defaultdict(list)
    )
    for tag, routes in users.items():
        # The app root loads on every page.
        by_users[frozenset({app_root} if app_root in routes else routes)].append(tag)
    holders: dict[str, tuple[str, ...]] = {}
    for routes, tags in by_users.items():
        for index, group in enumerate(
            _split_clashing_auto_memos(
                sorted(tags), auto_memo_imports, auto_memo_dynamic_imports
            )
        ):
            segments = (
                next(iter(routes))
                if len(routes) == 1 and not index
                else memo_paths.shared_memo_segments(group)
            )
            holders.update(dict.fromkeys(group, segments))
    return holders


def _auto_memo_holder(holders: dict[str, tuple[str, ...]], tag: str) -> tuple[str, ...]:
    """Return the path segments of the module holding an auto memo.

    Args:
        holders: The path segments of the module holding each auto memo.
        tag: The memo's tag.

    Returns:
        The segments.

    Raises:
        ReflexError: If the memo was not compiled.
    """
    if (segments := holders.get(tag)) is None:
        msg = f"The auto-memoized component {tag!r} is imported but was not compiled."
        raise ReflexError(msg)
    return segments


def _resolve_auto_memo_imports(
    imports: dict[str, list[ImportVar]],
    holders: dict[str, tuple[str, ...]],
    own_segments: tuple[str, ...] | None = None,
) -> dict[str, list[ImportVar]]:
    """Import each auto memo from the module holding it.

    Args:
        imports: A memo module's imports.
        holders: The path segments of the module holding each auto memo.
        own_segments: The segments of the module itself, whose own memos it
            doesn't import.

    Returns:
        The imports without the placeholder library.
    """
    fields = imports.get(memo_paths.AUTO_MEMO_LIBRARY)
    if not fields:
        return imports
    resolved = {
        library: library_fields
        for library, library_fields in imports.items()
        if library != memo_paths.AUTO_MEMO_LIBRARY
    }
    for field in fields:
        segments = _auto_memo_holder(holders, field.tag or "")
        if segments != own_segments:
            resolved.setdefault(
                memo_paths.generated_library_specifier(segments), []
            ).append(field)
    return resolved


def _compile_memo_group(group: _MemoGroup) -> str:
    """Render a memo module.

    Args:
        group: The memos and re-exports of the module, its imports resolved.

    Returns:
        The module code.
    """
    if group.components or group.functions:
        imports = utils.merge_imports(_MEMO_BASE_IMPORTS, group.imports)
        _apply_common_imports(imports)
    else:
        imports = {}
    return templates.memo_components_template(
        imports=utils.compile_imports(imports),
        components=group.components,
        functions=group.functions,
        dynamic_imports=sorted(set(group.dynamic_imports)),
        custom_codes=list(dict.fromkeys(group.custom_code)),
        reexports={
            library: sorted(names) for library, names in sorted(group.reexports.items())
        },
    )


def _compile_memo_components(
    memos: Iterable[MemoDefinition] = (),
    page_imports: Mapping[str, ParsedImportDict] | None = None,
    app_root_imports: ParsedImportDict | None = None,
) -> tuple[
    list[tuple[str, str]],
    dict[str, list[ImportVar]],
    dict[tuple[str, str | None], ParsedImportDict],
]:
    """Compile memos into modules.

    ``@rx.memo`` definitions that captured a source module land in a single
    combined file at ``.web/app_components/<segments>.jsx`` so the page-side
    import surface matches the source layout. Memos that can't be mirrored
    (``__main__``, unsafe module names) fall back to one file per memo at
    ``.web/utils/components/<name>.jsx`` that page-side code imports directly.

    Auto memos are placed by the routes that load them (see
    :func:`_place_auto_memos`). Each page imports its auto memos from its own
    route module at ``.web/utils/components/routes/<page>.jsx``, which defines
    the memos only that page uses and re-exports the others from modules at
    ``.web/utils/components/shared/<hash>.jsx``, one per set of routes (more
    where the memos' imports clash).

    Args:
        memos: The memos to compile.
        page_imports: The imports of each page, by route.
        app_root_imports: The imports of the app root.

    Returns:
        A list of ``(path, code)`` pairs to write, the aggregated imports
        across all memo modules, and the imports of each memo body keyed by
        the ``(library, symbol)`` other modules import the memo by.
    """
    aggregate_imports: dict[str, list[ImportVar]] = {}
    body_imports: dict[tuple[str, str | None], ParsedImportDict] = {}
    unmirrored: list[
        tuple[
            Callable[[dict, dict], tuple[str, dict[str, list[ImportVar]]]],
            dict,
            dict[str, list[ImportVar]],
        ]
    ] = []
    groups: collections.defaultdict[tuple[str, ...], _MemoGroup] = (
        collections.defaultdict(_MemoGroup)
    )
    auto_memos: dict[str, tuple[dict, dict[str, list[ImportVar]]]] = {}

    for memo in memos:
        if isinstance(memo, MemoComponentDefinition):
            if memo.auto_memo_wrapper and memo.export_name in auto_memos:
                continue
            memo_render, memo_imports = utils.compile_experimental_component_memo(memo)
            if memo.auto_memo_wrapper:
                auto_memos[memo.export_name] = (memo_render, memo_imports)
                body_imports[memo_paths.AUTO_MEMO_LIBRARY, memo.export_name] = (
                    memo_imports
                )
                continue
            segments = memo_paths.module_to_mirrored_segments(memo.source_module)
            if segments is None:
                unmirrored.append((
                    _compile_single_memo_component,
                    memo_render,
                    memo_imports,
                ))
            else:
                groups[segments].add_component(memo_render, memo_imports)
        elif isinstance(memo, MemoFunctionDefinition):
            memo_render, memo_imports = utils.compile_experimental_function_memo(memo)
            segments = memo_paths.module_to_mirrored_segments(memo.source_module)
            if segments is None:
                unmirrored.append((
                    _compile_single_memo_function,
                    memo_render,
                    memo_imports,
                ))
            else:
                groups[segments].add_function(memo_render, memo_imports)
        else:
            continue
        library = (
            memo_paths.unmirrored_library_specifier(memo_render["name"])
            if segments is None
            else memo_paths.mirrored_library_specifier(segments)
        )
        body_imports[library, memo_render["name"]] = memo_imports

    route_imports: dict[tuple[str, ...], ParsedImportDict] = {
        utils.get_route_memo_segments(route): imports
        for route, imports in (page_imports or {}).items()
    }
    if app_root_imports is not None:
        route_imports[utils.get_route_memo_segments(None)] = app_root_imports
    module_imports = {
        memo_paths.mirrored_library_specifier(segments): group.imports
        for segments, group in groups.items()
    }
    module_imports.update(
        (memo_paths.unmirrored_library_specifier(render["name"]), render_imports)
        for _, render, render_imports in unmirrored
    )
    holders = _place_auto_memos(
        {tag: memo_imports for tag, (_, memo_imports) in auto_memos.items()},
        {
            tag: render.get("dynamic_imports") or ()
            for tag, (render, _) in auto_memos.items()
        },
        module_imports,
        route_imports,
    )

    generated: collections.defaultdict[tuple[str, ...], _MemoGroup] = (
        collections.defaultdict(_MemoGroup)
    )
    for tag in sorted(auto_memos):
        generated[holders[tag]].add_component(*auto_memos[tag])
    for route_segments, imports in route_imports.items():
        for tag in _auto_memo_tags(imports):
            if (segments := _auto_memo_holder(holders, tag)) != route_segments:
                generated[route_segments].reexports.setdefault(
                    memo_paths.generated_library_specifier(segments), set()
                ).add(tag)

    unmirrored_files: list[tuple[str, str]] = []
    unmirrored_base_dir = utils.get_memo_components_dir()
    for compile_fn, render, render_imports in unmirrored:
        code, file_imports = compile_fn(
            render, _resolve_auto_memo_imports(render_imports, holders)
        )
        unmirrored_files.append((
            _memo_component_file_path(unmirrored_base_dir, render["name"]),
            code,
        ))
        _extend_imports_in_place(aggregate_imports, file_imports)

    if groups or auto_memos:
        _extend_imports_in_place(aggregate_imports, _MEMO_BASE_IMPORTS)
        _apply_common_imports(aggregate_imports)

    output_files: list[tuple[str, str]] = []
    # Maps a case-folded output path to the module that claimed it, so two
    # modules differing only by case (which collide on case-insensitive
    # filesystems) are caught instead of one silently overwriting the other.
    claimed_paths: dict[str, str] = {}
    for segments, group in groups.items():
        module_path = utils.get_memo_module_path(segments)
        module_name = ".".join(segments)
        case_key = module_path.casefold()
        if (clash := claimed_paths.get(case_key)) is not None:
            msg = (
                f"Memoized component modules {clash!r} and {module_name!r} both "
                f"mirror to {module_path!r} (their paths differ only by case), "
                f"which collides on case-insensitive filesystems. Rename one of "
                f"the source modules."
            )
            raise ReflexError(msg)
        claimed_paths[case_key] = module_name
        # Strip self-imports — when memos in this group reference each other,
        # their compiled imports point at this group's own mirrored specifier.
        # Importing from the same file would shadow the module's own exports.
        group.imports.pop(memo_paths.mirrored_library_specifier(segments), None)
        group.imports = _resolve_auto_memo_imports(group.imports, holders)
        output_files.append((module_path, _compile_memo_group(group)))
        _extend_imports_in_place(aggregate_imports, group.imports)

    for segments, group in sorted(generated.items()):
        group.imports = _resolve_auto_memo_imports(group.imports, holders, segments)
        output_files.append((
            utils.get_generated_memo_module_path(segments),
            _compile_memo_group(group),
        ))
        _extend_imports_in_place(aggregate_imports, group.imports)

    return [*unmirrored_files, *output_files], aggregate_imports, body_imports


def _compile_single_memo_component(
    component_render: dict,
    component_imports: dict[str, list[ImportVar]],
) -> tuple[str, dict[str, list[ImportVar]]]:
    """Render one memoized component as a standalone module.

    Args:
        component_render: The component's render dict.
        component_imports: The component's imports before common/common-memo
            additions.

    Returns:
        The file contents and the full import dict used to compile it.
    """
    imports = utils.merge_imports(_MEMO_BASE_IMPORTS, component_imports)
    _apply_common_imports(imports)
    code = templates.memo_single_component_template(
        imports=utils.compile_imports(imports),
        component=component_render,
        dynamic_imports=sorted(component_render.get("dynamic_imports", []) or []),
        custom_codes=component_render.get("custom_code", []) or [],
    )
    return code, imports


def _compile_single_memo_function(
    function_render: dict,
    function_imports: dict[str, list[ImportVar]],
) -> tuple[str, dict[str, list[ImportVar]]]:
    """Render one function memo as a standalone module.

    Args:
        function_render: The function's render dict.
        function_imports: The function's imports.

    Returns:
        The file contents and the full import dict used to compile it.
    """
    imports = utils.merge_imports({}, function_imports)
    code = templates.memo_single_function_template(
        imports=utils.compile_imports(imports),
        function=function_render,
    )
    return code, imports


def _memo_component_file_path(base_dir: str, name: str) -> str:
    """Return the on-disk path for a per-memo module.

    Args:
        base_dir: The directory that holds per-memo files.
        name: The memo's export name.

    Returns:
        The absolute path for the memo's ``.jsx`` file.
    """
    return str(Path(base_dir) / f"{name}{constants.Ext.JSX}")


def compile_document_root(
    head_components: list[Component],
    html_lang: str | None = None,
    html_custom_attrs: dict[str, Var | Any] | None = None,
    default_color_mode: str = "system",
) -> tuple[str, str]:
    """Compile the document root.

    Args:
        head_components: The components to include in the head.
        html_lang: The language of the document, will be added to the html root element.
        html_custom_attrs: custom attributes added to the html root element.
        default_color_mode: The color mode applied before hydration when no theme
            is saved in the browser.

    Returns:
        The path and code of the compiled document root.
    """
    # Get the path for the output file.
    output_path = str(
        get_web_dir() / constants.Dirs.PAGES / constants.PageNames.DOCUMENT_ROOT
    )

    # Create the document root.
    document_root = utils.create_document_root(
        head_components,
        html_lang=html_lang,
        html_custom_attrs=html_custom_attrs,
        default_color_mode=default_color_mode,
    )

    # Compile the document root.
    code = _compile_document_root(document_root)
    return output_path, code


def compile_app_root(
    app_root: Component, hydrate_fallback_export: str | None = None
) -> tuple[str, str]:
    """Compile the app root.

    Args:
        app_root: The app root component to compile.
        hydrate_fallback_export: The exported name of the hydrate-fallback memo
            component to re-export as ``HydrateFallback``, or None for no fallback.

    Returns:
        The path and code of the compiled app wrapper.
    """
    # Get the path for the output file.
    output_path = str(
        get_web_dir() / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    )

    # Compile the document root.
    code = _compile_app(app_root, hydrate_fallback_export)
    return output_path, code


def compile_theme(style: ComponentStyle) -> tuple[str, str]:
    """Compile the theme.

    Args:
        style: The style to compile.

    Returns:
        The path and code of the compiled theme.
    """
    output_path = utils.get_theme_path()

    # Create the theme.
    theme = utils.create_theme(style)

    # Compile the theme.
    code = _compile_theme(str(LiteralVar.create(theme)))
    return output_path, code


def compile_contexts(
    state: type[BaseState] | None,
    theme: Component | None,
    *,
    component_imports: ParsedImportDict | None = None,
) -> tuple[str, str]:
    """Compile the initial state / context.

    Args:
        state: The app state.
        theme: The top-level app theme.
        component_imports: Optional accumulator for initial component dependencies.

    Returns:
        The path and code of the compiled context.
    """
    # Get the path for the output file.
    output_path = utils.get_context_path()

    return output_path, _compile_contexts(
        state, theme, component_imports=component_imports
    )


def compile_page(path: str, component: BaseComponent) -> tuple[str, str]:
    """Compile a single page.

    Args:
        path: The path to compile the page to.
        component: The component to compile.

    Returns:
        The path and code of the compiled page.
    """
    # Get the path for the output file.
    output_path = utils.get_page_path(path)

    # Add the style to the component.
    code = _compile_page(component, path)
    return output_path, code


def compile_page_from_context(page_ctx: PageContext) -> tuple[str, str]:
    """Compile a single page from a collected page context.

    Args:
        page_ctx: The collected page context to render.

    Returns:
        The path and code of the compiled page.
    """
    output_path = utils.get_page_path(page_ctx.route)
    imports = _import_auto_memos_from_route_module(
        page_ctx.frontend_imports or page_ctx.merged_imports(collapse=True),
        page_ctx.route,
    )
    _apply_common_imports(imports)

    code = templates.page_template(
        imports=utils.compile_imports(imports),
        dynamic_imports=sorted(page_ctx.dynamic_imports),
        custom_codes=page_ctx.custom_code_dict(),
        hooks=page_ctx.hooks,
        render=page_ctx.root_component.render(),
        route=page_ctx.route,
        client_state_owns=sorted(page_ctx.client_state_names),
    )
    return output_path, code


def compile_memo_components(
    memos: Iterable[MemoDefinition] = (),
    page_imports: Mapping[str, ParsedImportDict] | None = None,
    app_root_imports: ParsedImportDict | None = None,
) -> tuple[list[tuple[str, str]], dict[str, list[ImportVar]]]:
    """Compile the memos into modules.

    Args:
        memos: The memos to compile.
        page_imports: The imports of each page, by route, which place the
            auto memos and give each page its route module.
        app_root_imports: The imports of the app root.

    Returns:
        A list of ``(path, code)`` pairs (one per memo module) alongside the
        aggregated imports across all memo modules.
    """
    files, imports, _ = _compile_memo_components(memos, page_imports, app_root_imports)
    return files, imports


def purge_web_pages_dir():
    """Empty out .web/pages directory."""
    if not is_prod_mode() and environment.REFLEX_PERSIST_WEB_DIR.get():
        # Skip purging the web directory in dev mode if REFLEX_PERSIST_WEB_DIR is set.
        return

    # Empty out the web pages directory.
    utils.empty_dir(
        get_web_dir() / constants.Dirs.PAGES,
        keep_files=["routes.js", "entry.client.js"],
    )


if TYPE_CHECKING:
    from reflex.app import App, ComponentCallable, UnevaluatedPage


def _into_component_once(
    component: Component
    | ComponentCallable
    | tuple[Component, ...]
    | str
    | Var
    | int
    | float,
) -> Component | None:
    """Convert a component to a Component.

    Args:
        component: The component to convert.

    Returns:
        The converted component.
    """
    if isinstance(component, Component):
        return component
    if isinstance(component, (Var, int, float, str)):
        return Fragment.create(component)
    if isinstance(component, Sequence):
        return Fragment.create(*component)
    return None


def readable_name_from_component(
    component: Component | ComponentCallable,
) -> str | None:
    """Get the readable name of a component.

    Args:
        component: The component to get the name of.

    Returns:
        The readable name of the component.
    """
    if isinstance(component, Component):
        return type(component).__name__
    if isinstance(component, (Var, int, float, str)):
        return str(component)
    if isinstance(component, Sequence):
        return ", ".join(str(c) for c in component)
    if callable(component):
        module_name = getattr(component, "__module__", None)
        if module_name is not None:
            module = getmodule(component)
            if module is not None:
                module_name = module.__name__
        if module_name is not None:
            return f"{module_name}.{component.__name__}"
        return component.__name__
    return None


def _modify_exception(e: Exception) -> None:
    """Modify the exception to make it more readable.

    Args:
        e: The exception to modify.
    """
    if len(e.args) == 1 and isinstance((msg := e.args[0]), str):
        while (state_index := msg.find("reflex___")) != -1:
            dot_index = msg.find(".", state_index)
            if dot_index == -1:
                break
            state_name = msg[state_index:dot_index]
            module_dot_state_name = state_name.replace("___", ".").rsplit("__", 1)[-1]
            module_path, _, state_snake_case = module_dot_state_name.rpartition(".")
            if not state_snake_case:
                break
            actual_state_name = to_title_case(state_snake_case)
            msg = (
                f"{msg[:state_index]}{module_path}.{actual_state_name}{msg[dot_index:]}"
            )

        msg = msg.replace(FIELD_MARKER, "")

        e.args = (msg,)


def into_component(component: Component | ComponentCallable) -> Component:
    """Convert a component to a Component.

    Args:
        component: The component to convert.

    Returns:
        The converted component.

    Raises:
        TypeError: If the component is not a Component.

    # noqa: DAR401
    """
    if (converted := _into_component_once(component)) is not None:
        return converted
    if not callable(component):
        msg = f"Expected a Component or callable, got {component!r} of type {type(component)}"
        raise TypeError(msg)

    try:
        component_called = component()
    except KeyError as e:
        if isinstance(e, ReflexError):
            _modify_exception(e)
            raise
        key = e.args[0] if e.args else None
        if key is not None and isinstance(key, Var):
            raise TypeError(
                "Cannot access a primitive map with a Var. Consider calling rx.Var.create() on the map."
            ).with_traceback(e.__traceback__) from None
        raise
    except TypeError as e:
        if isinstance(e, ReflexError):
            _modify_exception(e)
            raise
        message = e.args[0] if e.args else None
        if message and isinstance(message, str):
            if message.endswith("has no len()") and (
                "ArrayCastedVar" in message
                or "ObjectCastedVar" in message
                or "StringCastedVar" in message
            ):
                raise TypeError(
                    "Cannot pass a Var to a built-in function. Consider using .length() for accessing the length of an iterable Var."
                ).with_traceback(e.__traceback__) from None
            if message.endswith((
                "indices must be integers or slices, not NumberCastedVar",
                "indices must be integers or slices, not BooleanCastedVar",
            )):
                raise TypeError(
                    "Cannot index into a primitive sequence with a Var. Consider calling rx.Var.create() on the sequence."
                ).with_traceback(e.__traceback__) from None
        if "CastedVar" in str(e):
            raise TypeError(
                "Cannot pass a Var to a built-in function. Consider moving the operation to the backend, using existing Var operations, or defining a custom Var operation."
            ).with_traceback(e.__traceback__) from None
        raise
    except ReflexError as e:
        _modify_exception(e)
        raise

    if (converted := _into_component_once(component_called)) is not None:
        return converted

    msg = f"Expected a Component, got {component_called!r} of type {type(component_called)}"
    raise TypeError(msg)


def compile_unevaluated_page(
    route: str,
    page: UnevaluatedPage,
    style: ComponentStyle | None = None,
    theme: Component | None = None,
) -> Component:
    """Compiles an uncompiled page into a component and adds meta information.

    Args:
        route: The route of the page.
        page: The uncompiled page object.
        style: The style of the page.
        theme: The theme of the page.

    Returns:
        The compiled component and whether state should be enabled.

    Raises:
        Exception: If an error occurs while evaluating the page.
    """
    try:
        # Generate the component if it is a callable.
        component = into_component(page.component)

        component._add_style_recursive(style or {}, theme)

        from reflex_base.utils.format import make_default_page_title

        component = Fragment.create(component)

        meta_args = {
            "title": (
                page.title
                if page.title is not None
                else make_default_page_title(get_config().app_name, route)
            ),
            "image": page.image,
            "meta": page.meta,
        }

        if page.description is not None:
            meta_args["description"] = page.description

        # Add meta information to the component.
        utils.add_meta(
            component,
            **meta_args,
        )

    except Exception as e:
        e.add_note(f"Happened while evaluating page {route!r}")
        raise
    else:
        return component


def _resolve_app_wrap_components(
    app: App,
    page_app_wrap_components: dict[tuple[int, str], Component],
) -> dict[tuple[int, str], Component]:
    """Build the full app-wrap registry for compilation.

    Args:
        app: The app being compiled.
        page_app_wrap_components: App-wrap components collected from pages.

    Returns:
        The merged app-wrap component registry.
    """
    config = get_config()

    app_wrappers: dict[tuple[int, str], Component] = {
        (0, "AppWrap"): AppWrap.create(),
    }
    app_wrappers.update(page_app_wrap_components)

    if config.react_strict_mode:
        from reflex_components_core.base.strict_mode import StrictMode

        app_wrappers[200, "StrictMode"] = StrictMode.create()

    if (toaster := app.toaster) is not None:
        from reflex_base.components.memo import memo

        @memo
        def memoized_toast_provider() -> Component:
            return toaster

        app_wrappers[44, "ToasterProvider"] = Fragment.create(memoized_toast_provider())

    for wrap_mapping in (app.app_wraps, app.extra_app_wraps):
        for key, app_wrap in wrap_mapping.items():
            component = app_wrap(app._state is not None)
            if component is not None:
                app_wrappers[key] = component

    # The page collector only walks pages, but app-wrap components have their
    # own subtrees (e.g. ``ErrorBoundary``'s fallback render). Surface their
    # Var-declared ``app_wraps`` here, fixpoint-iterating because newly added
    # wraps may themselves contain further declarations.
    pending: list[Component] = list(app_wrappers.values())
    while pending:
        next_pending: list[Component] = []
        for wrapper in pending:
            before = set(app_wrappers)
            collect_var_app_wraps_in_subtree(app_wrappers, wrapper)
            next_pending.extend(
                app_wrappers[key] for key in app_wrappers.keys() - before
            )
        pending = next_pending

    return app_wrappers


def _memoize_stateful_app_wraps(
    app_root: Component,
    compile_context: CompileContext,
) -> Component:
    """Extract stateful app wraps from the app root into memo components.

    The app root compiles outside the page plugin pipeline, so hooks from
    every wrap in the chain hoist into the single generated ``AppWrap``
    function — above the ``StateProvider`` rendered in that same function,
    where a state ``useContext`` can never resolve. Walking the assembled
    chain with the auto-memoize plugin moves each stateful wrap (and any
    stateful descendant) into its own memo module, which renders below the
    provider — the same treatment page trees get.

    Args:
        app_root: The assembled app-wrap chain from ``App._app_root``.
        compile_context: The active compile context; generated memo
            definitions are registered on ``auto_memo_components``.

    Returns:
        The app root with stateful wraps replaced by memo wrappers.
    """
    hooks = CompilerHooks(plugins=(MemoizeStatefulPlugin(),))
    page_context = PageContext(
        name="app_root",
        route=constants.PageNames.APP_ROOT,
        root_component=app_root,
    )
    compiled_root = hooks.compile_component(
        app_root,
        page_context=page_context,
        compile_context=compile_context,
    )
    if not isinstance(compiled_root, Component):
        msg = "Compiled app root must be a Component."
        raise TypeError(msg)
    return compiled_root


def _resolve_radix_themes_plugin(
    app: App,
    plugins: Sequence[Plugin],
) -> tuple[tuple[Plugin, ...], RadixThemesPlugin]:
    """Resolve the effective Radix Themes plugin for the active compile.

    Returns:
        The compiler plugin chain and the effective Radix Themes plugin.
    """
    explicit_plugin = next(
        (plugin for plugin in plugins if isinstance(plugin, RadixThemesPlugin)),
        None,
    )
    if explicit_plugin is not None:
        radix_plugin = explicit_plugin
        plugin_chain = tuple(plugins)
    else:
        radix_plugin = RadixThemesPlugin.create_implicit()
        plugin_chain = (*plugins, radix_plugin)

    if app.theme is not None:
        radix_plugin.apply_app_theme(app.theme)

    return plugin_chain, radix_plugin


def _bundle_plugin_frontend_dependencies(plugins: Sequence[Plugin]) -> None:
    """Register the frontend libraries required by compiler plugins.

    Args:
        plugins: The compiler plugins active for this app.
    """
    from reflex_base.components.dynamic import _bundle_library

    for plugin in plugins:
        for dependency in plugin.get_frontend_dependencies():
            _bundle_library(dependency)


def _walk_page_with_plugins(
    compile_context: CompileContext,
    page: UnevaluatedPage,
    component: Component,
) -> None:
    """Run a page compile's plugin hooks over an evaluated page without rendering it.

    The hooks register the libraries a frontend compile bundles for the page,
    such as Radix Themes once implicit detection meets a Radix component. The
    tree is only traversed while a plugin has component hooks that can still
    bundle a library.

    Args:
        compile_context: The context holding the compiler plugin hooks.
        page: The page definition.
        component: The evaluated page component.
    """
    plugins = tuple(
        plugin
        for plugin in compile_context.hooks.plugins
        # An enabled Radix plugin's ``enter_component`` bundles nothing more;
        # a subclass keeps its own hooks.
        if not (type(plugin) is RadixThemesPlugin and plugin.enabled)
    )
    if len(plugins) != len(compile_context.hooks.plugins):
        compile_context.hooks = CompilerHooks(plugins=plugins)
    hooks = compile_context.hooks
    page_context = PageContext(
        name=page.route, route=page.route, root_component=component
    )
    with compile_context, page_context:
        if any(
            getattr_static(type(plugin), hook) is not getattr_static(Plugin, hook)
            for plugin in plugins
            for hook in ("enter_component", "leave_component")
        ):
            page_context.root_component = hooks.compile_component(
                component, page_context=page_context, compile_context=compile_context
            )
        hooks.compile_page(page_context, page=page, compile_context=compile_context)


def _register_plugin_routes(app: App, plugins: Sequence[Plugin]) -> None:
    """Run plugin ``register_route`` hooks at their point in the compile lifecycle.

    Fires after app-defined pages are collected and before any page is
    evaluated. The staging and atomic-commit machinery lives on ``App``.

    Args:
        app: The app being compiled.
        plugins: The active plugins, in configuration order.
    """
    app._register_plugin_pages(plugins)


def _run_post_frontend_compile(app: App) -> None:
    """Run the plugins' ``post_frontend_compile`` hooks.

    Call once a compile has built and written the whole frontend (every page,
    the app root with its wraps, and the initial state), and never on a dry run.

    Args:
        app: The app that was compiled.
    """
    for plugin in app._lifecycle_plugins():
        plugin.post_frontend_compile(app=app)


def _read_stateful_pages_marker() -> list[str] | None:
    """Read the routes that create state classes from a previous compile.

    A missing marker or one corrupted by an older writer requires full page
    evaluation. New writers replace the marker atomically.

    Returns:
        The stateful routes, or None if no valid marker has been written yet.
    """
    marker = prerequisites.get_backend_dir() / constants.Dirs.STATEFUL_PAGES
    try:
        return json.loads(marker.read_bytes())
    except (FileNotFoundError, ValueError):
        # ValueError covers both JSONDecodeError and the UnicodeDecodeError of a
        # marker that is not valid UTF-8.
        return None
    except PermissionError:
        if constants.IS_WINDOWS:
            # A concurrent atomic replacement can temporarily block Windows readers.
            return None
        raise


# Every state read compiles to a ``useStateContext`` hook imported from here.
_CONTEXT_REGISTRY = f"$/{constants.Dirs.UTILS}/context-registry"


def _check_no_state_reads(
    app: App,
    roots: Iterable[ParsedImportDict],
    memo_imports: Mapping[tuple[str, str | None], ParsedImportDict],
) -> None:
    """Raise if the app has no state but a module it renders reads state.

    Starting from ``roots``, follow imports into the memo bodies they use.
    Every memo registered in the process is compiled, so a memo nothing
    imports is not checked.

    Args:
        app: The app being compiled.
        roots: The imports of the modules the app renders directly.
        memo_imports: The imports of each memo body, keyed by the
            ``(library, symbol)`` other modules import the memo by.

    Raises:
        ReflexRuntimeError: If a reached module reads state.
    """
    if app._state is not None:
        return
    pending = list(roots)
    reached: set[tuple[str, str | None]] = set()
    while pending:
        imports = pending.pop()
        if any(
            var.tag == "useStateContext" for var in imports.get(_CONTEXT_REGISTRY, ())
        ):
            msg = (
                "To access rx.State in frontend components, at least one "
                "subclass of rx.State must be defined in the app."
            )
            raise ReflexRuntimeError(msg)
        for library, fields in imports.items():
            for var in fields:
                key = (library, var.tag)
                if key not in reached and (body := memo_imports.get(key)) is not None:
                    reached.add(key)
                    pending.append(body)


def compile_app(
    app: App,
    *,
    prerender_routes: bool = False,
    dry_run: bool = False,
    use_rich: bool = True,
    compile_initial_state: bool = True,
) -> bool:
    """Compile an app using the compiler plugin pipeline.

    Args:
        app: The app to compile.
        prerender_routes: Whether to prerender the routes.
        dry_run: Whether to compile the app without saving it.
        use_rich: Whether to use rich progress bars.
        compile_initial_state: Whether a skipped compile still serializes the
            initial state. The ``reflex db`` commands only need the pages evaluated.

    Returns:
        ``True`` when a real frontend compile ran, ``False`` when the call
        short-circuited (backend-only paths that only re-evaluate pages).
    """
    from reflex_base.components.dynamic import _reset_bundled_libraries_for_compile

    app._apply_decorated_pages()
    config = get_config()
    _register_plugin_routes(app, config.plugins)
    app._pages = {}

    should_compile = app._should_compile()
    # Without the registry a compile saves, the libraries the frontend bundles
    # are derived from the compiler plugins' page hooks, which need every page.
    derive_libraries = (
        not should_compile
        and compile_initial_state
        and app._state is not None
        and not utils._restore_bundled_libraries()
    )
    if not dry_run and not should_compile and not derive_libraries:
        stateful_pages = _read_stateful_pages_marker()
    else:
        stateful_pages = None
    if stateful_pages is not None and all(
        route in app._unevaluated_pages for route in stateful_pages
    ):
        for route in stateful_pages:
            logger.debug(f"BE Evaluating stateful page: {route}")
            app._compile_page(route, save_page=False)
        if compile_initial_state and app._state is not None:
            utils._compile_initial_state(app._state)
        return False

    if constants.Page404.SLUG not in app._unevaluated_pages:
        app.add_page(route=constants.Page404.SLUG)

    app.style = evaluate_style_namespaces(app.style)

    # With compilation skipped, every page is evaluated but none is rendered. A
    # dry run writes no marker either, so a later backend start evaluates afresh.
    if not should_compile:
        compiler_plugins = (
            _resolve_radix_themes_plugin(app, config.plugins)[0]
            if derive_libraries
            else ()
        )
        compile_ctx = CompileContext(
            app=app,
            pages=tuple(app._unevaluated_pages.values()),
            hooks=CompilerHooks(plugins=compiler_plugins),
        )
        with (
            log.timing(logger, "Evaluate Pages (Backend)"),
            otel.span("reflex.compile.evaluate_pages"),
        ):
            for route, page in app._unevaluated_pages.items():
                logger.debug(f"Evaluating page: {route}")
                component = app._compile_page(route, save_page=False)
                if derive_libraries and component is not None:
                    _walk_page_with_plugins(compile_ctx, page, component)
        _bundle_plugin_frontend_dependencies(compiler_plugins)

        if not dry_run:
            app._write_stateful_pages_marker()
        if compile_initial_state and app._state is not None:
            utils._compile_initial_state(app._state)
            if derive_libraries and not dry_run:
                utils._save_bundled_libraries()
        return False

    progress = console.progress() if use_rich else console.PoorProgress()
    fixed_steps = 8
    compiler_plugins, radix_themes_plugin = _resolve_radix_themes_plugin(
        app,
        config.plugins,
    )
    _reset_bundled_libraries_for_compile()
    # Drop cached memo wrapper classes so each compile recomputes a memo's
    # ``library`` from the current module layout (handles a module flipping to
    # a package across hot reloads).
    reset_memo_component_classes()
    # Page evaluation rebuilds every chain that is not interned by handler, so
    # entries from an earlier compile can only retain dead chains.
    RegistrationContext.ensure_context()._reset_compile_caches()
    _bundle_plugin_frontend_dependencies(compiler_plugins)
    base_total = (len(app._unevaluated_pages) * 2) + fixed_steps + len(config.plugins)
    progress.start()
    task = progress.add_task("Compiling:", total=base_total)
    compile_ctx = CompileContext(
        app=app,
        pages=list(app._unevaluated_pages.values()),
        hooks=CompilerHooks(
            plugins=default_page_plugins(
                style=app.style,
                plugins=compiler_plugins,
                auto_memoize=config.auto_memoize,
            )
        ),
    )

    with (
        log.timing(logger, "Compile pages"),
        otel.span("reflex.compile.pages"),
        compile_ctx,
    ):
        compile_ctx.compile(
            evaluate_progress=lambda: progress.advance(task),
            render_progress=lambda: progress.advance(task),
        )

    for route, page_ctx in compile_ctx.compiled_pages.items():
        app._check_routes_conflict(route)
        if not isinstance(page_ctx.root_component, Component):
            msg = (
                f"Compiled page {route!r} root must be a Component before it can "
                "be registered on the app."
            )
            raise TypeError(msg)
        app._pages[route] = page_ctx.root_component

    app._evaluated_pages.update(compile_ctx.compiled_pages)
    app._stateful_pages.update(compile_ctx.stateful_routes)
    if not dry_run:
        app._write_stateful_pages_marker()
    app._validate_var_dependencies()

    if config.show_built_with_reflex is None:
        if (
            get_compile_context() == constants.CompileContext.DEPLOY
            and prerequisites.get_user_tier() in ["pro", "team", "enterprise"]
        ):
            config.show_built_with_reflex = False
        else:
            config.show_built_with_reflex = True

    if is_prod_mode() and config.show_built_with_reflex:
        app._setup_sticky_badge()

    progress.advance(task)

    compile_results = [
        (page_ctx.output_path, page_ctx.output_code)
        for page_ctx in compile_ctx.compiled_pages.values()
        if page_ctx.output_path is not None and page_ctx.output_code is not None
    ]

    # Reinitialize vite config in case runtime options have changed.
    compile_results.append((
        constants.ReactRouter.VITE_CONFIG_FILE,
        frontend_skeleton._compile_vite_config(config),
    ))

    all_imports = compile_ctx.all_imports
    progress.advance(task)

    app_wrappers = _resolve_app_wrap_components(app, compile_ctx.app_wrap_components)
    app_root = _memoize_stateful_app_wraps(app._app_root(app_wrappers), compile_ctx)
    app_root_imports = app_root._get_all_imports()
    all_imports = utils.merge_imports(all_imports, app_root_imports)
    # Fail on a read in a page or the app root before the memos compile.
    _check_no_state_reads(app, (all_imports,), {})
    state_roots = [all_imports]

    hydrate_fallback = app._resolve_hydrate_fallback()
    hydrate_fallback_export = None
    if hydrate_fallback is not None:
        hydrate_fallback._add_style_recursive(app.style)
        # Compile the fallback through the memo pipeline so it lands in its own
        # JS module; root.jsx then re-exports it as HydrateFallback.
        hydrate_fallback_definition = create_component_memo(
            hydrate_fallback, "hydrate_fallback"
        )
        compile_ctx.auto_memo_components[
            hydrate_fallback_definition.export_name, None
        ] = hydrate_fallback_definition
        hydrate_fallback_export = hydrate_fallback_definition.export_name
        # root.jsx re-exports the fallback, so nothing else imports it.
        state_roots.append({
            memo_paths.unmirrored_library_specifier(hydrate_fallback_export): [
                ImportVar(tag=hydrate_fallback_export)
            ]
        })

    # A snapshot: evaluating a memo body may register another memo.
    memos = [
        scope_memo_body_hooks(memo, compile_ctx)
        if isinstance(memo, MemoComponentDefinition)
        else memo
        for memo in tuple(MEMOS.values())
    ]
    memo_component_files, memo_components_imports, memo_body_imports = (
        _compile_memo_components(
            (*memos, *compile_ctx.auto_memo_components.values()),
            page_imports={
                route: page_ctx.frontend_imports
                for route, page_ctx in compile_ctx.compiled_pages.items()
            },
            app_root_imports=app_root_imports,
        )
    )
    _check_no_state_reads(app, state_roots, memo_body_imports)
    compile_results.extend(memo_component_files)
    all_imports = utils.merge_imports(all_imports, memo_components_imports)
    progress.advance(task)

    compile_results.append(
        compile_document_root(
            app.head_components,
            html_lang=app.html_lang,
            html_custom_attrs=(
                {"suppressHydrationWarning": True, **app.html_custom_attrs}
                if app.html_custom_attrs
                else {"suppressHydrationWarning": True}
            ),
            default_color_mode=_resolve_default_color_mode(
                radix_themes_plugin.get_theme()
            ),
        )
    )
    progress.advance(task)

    if not dry_run:
        with log.timing(logger, "Copy assets"), otel.span("reflex.compile.copy_assets"):
            utils._sync_app_assets()

    save_tasks: list[
        tuple[
            Callable[..., list[tuple[str, str]] | tuple[str, str] | None],
            tuple[Any, ...],
            dict[str, Any],
        ]
    ] = []
    modify_files_tasks: list[tuple[str, str, Callable[[str], str]]] = []

    def add_save_task(
        task_fn: Callable[..., list[tuple[str, str]] | tuple[str, str] | None],
        /,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        save_tasks.append((task_fn, args, kwargs))

    for plugin in config.plugins:
        plugin.pre_compile(
            add_save_task=add_save_task,
            add_modify_task=lambda *args, plugin=plugin: modify_files_tasks.append((
                plugin.__class__.__module__ + plugin.__class__.__name__,
                *args,
            )),
            radix_themes_plugin=radix_themes_plugin,
            unevaluated_pages=list(app._unevaluated_pages.values()),
        )

    if save_tasks:
        _set_progress_total(progress, task, base_total + len(save_tasks))

    progress.advance(task, advance=len(config.plugins))

    compile_results.append(
        compile_root_stylesheet(
            app.stylesheets,
            app.reset_style,
            plugins=compiler_plugins,
        )
    )
    progress.advance(task)

    compile_results.append(compile_theme(app.style))
    progress.advance(task)

    for task_fn, args, kwargs in save_tasks:
        result = task_fn(*args, **kwargs)
        if result is None:
            progress.advance(task)
            continue
        if isinstance(result, list):
            compile_results.extend(result)
        else:
            compile_results.append(result)
        progress.advance(task)

    compile_results.extend([
        compile_contexts(
            app._state,
            radix_themes_plugin.get_theme(),
            component_imports=all_imports,
        ),
        utils._compile_bundled_libraries(),
    ])
    progress.advance(task)

    compile_results.append(compile_app_root(app_root, hydrate_fallback_export))
    progress.advance(task)

    progress.stop()

    if dry_run:
        return True

    # Delete memo files this compile no longer emits. Done here (not before the
    # dry-run return) so ``--dry`` never mutates ``.web`` or the manifest.
    utils.prune_stale_memo_files(path for path, _ in memo_component_files)
    # A leftover ``.js`` module would win extensionless resolution of
    # ``$/utils/context`` over the ``.jsx`` file written below.
    Path(utils.get_context_path()).with_suffix(constants.Ext.JS).unlink(missing_ok=True)

    with (
        log.timing(logger, "Install Frontend Packages"),
        otel.span("reflex.compile.install_frontend_packages"),
    ):
        app._get_frontend_packages(all_imports)

    frontend_skeleton.update_react_router_config(
        prerender_routes=prerender_routes,
    )

    # Persist the route table so the standalone prod static server can serve
    # routable SPA paths with 200 and reserve 404 for unknown ones.
    compile_results.append((
        constants.Dirs.ROUTES_MANIFEST,
        json.dumps(app._page_routes),
    ))

    if is_prod_mode():
        purge_web_pages_dir()
    else:
        keep_files = [Path(output_path) for output_path, _ in compile_results]
        for page_file in Path(
            prerequisites.get_web_dir() / constants.Dirs.PAGES / constants.Dirs.ROUTES
        ).rglob("*"):
            if page_file.is_file() and page_file not in keep_files:
                page_file.unlink()

    frontend_skeleton.update_entry_client()

    output_mapping: dict[Path, str] = {}
    for output_path, code in compile_results:
        path = utils.resolve_path_of_web_dir(output_path)
        if path in output_mapping:
            logger.warning(
                f"Path {path} has two different outputs. The last one will be used."
            )
        output_mapping[path] = code

    for plugin in config.plugins:
        for static_file_path, content in plugin.get_static_assets():
            path = utils.resolve_path_of_web_dir(static_file_path)
            if path in output_mapping:
                logger.warning(
                    f"Plugin {plugin.__class__.__name__} is overwriting existing files at {path}."
                )
            output_mapping[path] = (
                content.decode("utf-8") if isinstance(content, bytes) else content
            )

    for plugin_name, file_path, modify_fn in modify_files_tasks:
        path = utils.resolve_path_of_web_dir(file_path)
        file_content = output_mapping.get(path)
        if file_content is None:
            if path.exists():
                file_content = path.read_text()
            else:
                msg = f"Plugin {plugin_name} is trying to modify {path} but it does not exist."
                raise FileNotFoundError(msg)
        output_mapping[path] = modify_fn(file_content)

    with log.timing(logger, "Write to Disk"), otel.span("reflex.compile.write"):
        for output_path, code in output_mapping.items():
            utils.write_file(output_path, code)

    _run_post_frontend_compile(app)
    return True
