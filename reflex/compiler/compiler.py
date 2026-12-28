"""Compiler for the reflex apps."""

from __future__ import annotations

import collections
import contextlib
import dataclasses
import json
import logging
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import partial
from inspect import getattr_static, getmodule
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from reflex_base import constants, otel
from reflex_base.client_state import _check_declarations, _collect_declarations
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
from reflex_base.config import Config, get_config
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
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.sequence import LiteralArrayVar, LiteralStringVar
from reflex_components_core.base.app_wrap import AppWrap
from reflex_components_core.base.fragment import Fragment
from reflex_components_radix.plugin import RadixThemesPlugin
from rich.progress import Progress

from reflex.assets import AssetPathStr, _link_shared_asset, _unlinked_shared_assets
from reflex.compiler import page_cache, publication, templates, utils
from reflex.compiler.plugins import default_page_plugins
from reflex.compiler.plugins.memoize import MemoizeStatefulPlugin, scope_memo_body_hooks
from reflex.state import BaseState, _hash_frontend_schema, state_snapshot_hashes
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

    app_root_imports = app_root._get_all_imports()
    _apply_common_imports(app_root_imports)

    return templates.app_root_template(
        imports=utils.compile_imports(app_root_imports),
        custom_codes=app_root._get_all_custom_code(),
        hooks=app_root._get_all_hooks(),
        window_libraries=window_libraries,
        lazy_window_libraries=lazy_window_libraries,
        render=app_root.render(),
        dynamic_imports=sorted(app_root._get_all_dynamic_imports()),
        hydrate_fallback_export=hydrate_fallback_export,
    )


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


def _head_components(
    head_components: Sequence[Component], plugins: Sequence[Plugin]
) -> list[Component]:
    """The components of the document head.

    Args:
        head_components: The app's ``head_components``, which come first.
        plugins: The configured plugins, asked in order.

    Returns:
        The app's head components, then those of each plugin.
    """
    return [
        *head_components,
        *(
            component
            for plugin in plugins
            for component in plugin.get_head_components()
        ),
    ]


def _compile_contexts(
    state: type[BaseState] | None,
    theme: Component | None,
    *,
    component_imports: ParsedImportDict | None = None,
    contexts_snapshot: utils.ContextsSnapshot | None = None,
) -> str:
    """Compile the initial state and contexts.

    Args:
        state: The app state.
        theme: The top-level app theme.
        component_imports: Optional accumulator for initial component dependencies.
        contexts_snapshot: The state-tree inputs compiled for this contexts
            output, when already available. They may include states that are
            not in this process's state tree (states only registered while a
            page evaluates, restored from the compile cache manifest).

    Returns:
        The compiled context file.
    """
    default_color_mode = str(LiteralVar.create(_resolve_default_color_mode(theme)))
    disable_react_owner_stacks = (
        not is_prod_mode() and not environment.REFLEX_REACT_OWNER_STACKS.get()
    )
    if state is None:
        return templates.context_template(
            is_dev_mode=not is_prod_mode(),
            default_color_mode=default_color_mode,
            disable_react_owner_stacks=disable_react_owner_stacks,
        )
    if contexts_snapshot is None:
        initial_state, initial_state_json = utils._compile_initial_state(
            state, component_imports=component_imports
        )
        client_storage = utils.compile_client_storage(state)
        state_schema = state._to_frontend_schema()
    else:
        initial_state, client_storage, schema_entries = contexts_snapshot
        initial_state_json = utils._serialize_initial_state(
            initial_state, component_imports=component_imports
        )
        state_schema = _hash_frontend_schema(schema_entries)
    return templates.context_template(
        initial_state=initial_state,
        initial_state_json=initial_state_json,
        initial_state_hashes=state_snapshot_hashes(initial_state),
        state_name=state.get_name(),
        state_schema=state_schema,
        client_storage=client_storage,
        is_dev_mode=not is_prod_mode(),
        default_color_mode=default_color_mode,
        disable_react_owner_stacks=disable_react_owner_stacks,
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

    # The path of each stylesheet below the assets directory, and its file.
    stylesheets_files: list[tuple[Path, Path]] = []
    stylesheets_urls = []

    for stylesheet in stylesheets:
        if utils.is_valid_url(stylesheet):
            stylesheets_urls.append(stylesheet)
        else:
            stylesheets_files.extend(_resolve_stylesheet_files(stylesheet))

    sheets.extend(dict.fromkeys(stylesheets_urls))

    for target_path in _compile_stylesheet_files(stylesheets_files):
        str_target_path = "./" + target_path
        sheets.append(str_target_path) if str_target_path not in sheets else None

    return templates.styles_template(stylesheets=sheets)


def _resolve_stylesheet_files(
    stylesheet: str, listings: set[Path] | None = None
) -> list[tuple[Path, Path]]:
    """Find the asset files a stylesheet path names.

    Args:
        stylesheet: A stylesheet file or directory, relative to the assets directory.
        listings: Collects the directories whose entries decide the files and
            their compiled names: each file's own, and every directory below a
            stylesheet directory.

    Returns:
        The path below the assets directory and the file of the stylesheet, or of
        each supported stylesheet below the directory.

    Raises:
        FileNotFoundError: If the stylesheet does not exist.
    """
    assets_app_path = Path.cwd() / constants.Dirs.APP_ASSETS
    # An rx.asset url carries the frontend_path prefix, which is not part of the
    # file's path, and a version query, which is dropped: the bundler versions the
    # compiled stylesheet.
    url = stylesheet._raw_path if isinstance(stylesheet, AssetPathStr) else stylesheet
    asset_path = url.partition("?")[0].strip("/")
    stylesheet_full_path = assets_app_path / asset_path

    # A shared asset that could not be symlinked into the assets directory is
    # read from its source.
    if (source := _unlinked_shared_assets.get(asset_path)) is not None:
        _validate_stylesheet(stylesheet_full_path, assets_app_path)
        if listings is not None:
            listings.add(Path(source).parent)
        return [(Path(asset_path), Path(source))]

    if not stylesheet_full_path.exists():
        msg = f"The stylesheet file {stylesheet_full_path} does not exist."
        raise FileNotFoundError(msg)

    if not stylesheet_full_path.is_dir():
        _validate_stylesheet(stylesheet_full_path, assets_app_path)
        if listings is not None:
            listings.add(stylesheet_full_path.parent)
        return [(Path(asset_path), stylesheet_full_path)]

    if listings is not None:
        listings.update(
            Path(directory) for directory, _, _ in os.walk(stylesheet_full_path)
        )
    files = [
        file
        for ext in constants.Reflex.STYLESHEETS_SUPPORTED
        for file in stylesheet_full_path.rglob("*." + ext)
        if not file.is_dir()
    ]
    for file in files:
        _validate_stylesheet(file, assets_app_path)
    return [(file.relative_to(assets_app_path), file) for file in files]


def _has_stylesheet_namesake(stylesheet: Path) -> bool:
    """Check whether a stylesheet of another supported type has the same name.

    Args:
        stylesheet: The stylesheet file.

    Returns:
        Whether a file next to it differs from it only in its stylesheet suffix.
    """
    return any(
        stylesheet.with_suffix(f".{ext}").is_file()
        for ext in constants.Reflex.STYLESHEETS_SUPPORTED
        if f".{ext}" != stylesheet.suffix
    )


def _compiled_stylesheet_name(stylesheet: Path) -> str:
    """Name the CSS file a stylesheet compiles to in the styles directory.

    A sass file with a namesake keeps its suffix and gets ``.css`` appended, as
    often as it takes to pass every name a stylesheet next to it compiles to.

    Args:
        stylesheet: The stylesheet file.

    Returns:
        A file name no other stylesheet in the same directory compiles to.
    """
    if stylesheet.suffix == ".css":
        return stylesheet.name
    if not _has_stylesheet_namesake(stylesheet):
        return stylesheet.with_suffix(".css").name
    # Compiling to the namesake's file would overwrite its CSS. theme.scss next
    # to theme.css can't take theme.scss.css either while theme.scss.css or
    # theme.scss.scss exists, as those compile to it.
    name = stylesheet.name
    while any(
        stylesheet.with_name(f"{name}.{ext}").is_file()
        for ext in constants.Reflex.STYLESHEETS_SUPPORTED
    ):
        name += ".css"
    return name + ".css"


def _link_stylesheet(source: Path, target: Path) -> None:
    """Link a stylesheet into the styles directory, or copy it where links fail.

    The bundler resolves a linked stylesheet to the file it points at, so its
    relative ``url()`` references resolve next to its real location: next to a
    shared asset's package file rather than in the styles directory.

    Args:
        source: The stylesheet's real path.
        target: Where the styles directory gets the stylesheet.
    """
    # Symlinks need a privilege on Windows. Where one cannot be created,
    # _link_shared_asset removes a link an earlier compile left, so the copy
    # cannot write through it into the source.
    if not _link_shared_asset(target, source):
        path_ops.cp(src=source, dest=target, overwrite=True)


def _compile_stylesheet_files(files: Iterable[tuple[Path, Path]]) -> list[str]:
    """Link stylesheet asset files into the styles directory, compiling sass.

    Args:
        files: The path below the assets directory and the file of each stylesheet.

    Returns:
        The path of each compiled file relative to the styles directory.
    """
    failed_to_import_sass = False
    target_paths = []

    for asset_path, stylesheet in files:
        target_path = asset_path.with_name(_compiled_stylesheet_name(stylesheet))
        target = get_web_dir() / constants.Dirs.STYLES / target_path

        target.parent.mkdir(parents=True, exist_ok=True)

        # Skip rewriting an unchanged target: Vite watches .web/styles, and a
        # rewrite-with-identical-content still fires an HMR update per reload.
        if stylesheet.suffix == ".css":
            _link_stylesheet(stylesheet.resolve(), target)
        else:
            try:
                from sass import compile as sass_compile

                path_ops.write_file(
                    target,
                    # libsass is untyped; compiling from a filename returns the CSS.
                    cast(
                        "str",
                        sass_compile(
                            filename=str(stylesheet),
                            output_style="compressed",
                        ),
                    ),
                )
            except ImportError:
                failed_to_import_sass = True

        # Use POSIX separators: this string is emitted verbatim into a CSS
        # `@import url(...)` or a module specifier, where a backslash is not a
        # path separator, so `str(target_path)` would break nested stylesheets
        # on Windows.
        target_paths.append(target_path.as_posix())

    if failed_to_import_sass:
        logger.error(
            'The `libsass` package is required to compile sass/scss stylesheet files. Run `pip install "libsass>=0.23.0"`.'
        )

    return target_paths


def compile_page_stylesheets(
    stylesheets: Sequence[str], listings: set[Path] | None = None
) -> Var | None:
    """Compile a page's stylesheets into the value of its route module's ``links``.

    React Router renders a route's ``links`` after the global stylesheet in the
    prerendered head, loads them before rendering the route on client-side
    navigation, and removes them when the route is left. Asset files are
    linked (or compiled from sass) into the styles directory and imported as
    URLs, so the bundler processes and fingerprints them; URLs are linked as
    given.

    Args:
        stylesheets: The page's stylesheets, as ``App.stylesheets`` takes them.
        listings: Collects the directories whose entries decide the links.

    Returns:
        The page's stylesheet link descriptors in order, or None if it has none.
    """
    hrefs: dict[str, Var | str] = {}
    for stylesheet in stylesheets:
        if utils.is_valid_url(stylesheet):
            hrefs.setdefault(stylesheet, stylesheet)
            continue
        for target_path in _compile_stylesheet_files(
            _resolve_stylesheet_files(stylesheet, listings)
        ):
            if target_path in hrefs:
                continue
            name = f"reflexPageStylesheet{len(hrefs)}"
            hrefs[target_path] = Var(
                _js_expr=name,
                _var_type=str,
                _var_data=VarData(
                    imports={
                        f"$/{constants.Dirs.STYLES}/{target_path}?url": [
                            ImportVar(tag=name, is_default=True)
                        ]
                    }
                ),
            )
    if not hrefs:
        return None
    return LiteralArrayVar.create([
        {"rel": "stylesheet", "href": href} for href in hrefs.values()
    ])


def compile_stylesheet_assets(stylesheets: Iterable[str]) -> None:
    """Compile the asset files that stylesheets name, each file once.

    Args:
        stylesheets: Stylesheets as ``App.stylesheets`` takes them; a URL names
            no file.
    """
    files: dict[Path, Path] = {}
    for stylesheet in dict.fromkeys(stylesheets):
        if not utils.is_valid_url(stylesheet):
            files.update(_resolve_stylesheet_files(stylesheet))
    _compile_stylesheet_files(files.items())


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
    """Accumulator for memos that share a mirrored output path."""

    components: list[dict] = dataclasses.field(default_factory=list)
    functions: list[dict] = dataclasses.field(default_factory=list)
    imports: dict[str, list[ImportVar]] = dataclasses.field(default_factory=dict)
    dynamic_imports: list[str] = dataclasses.field(default_factory=list)
    custom_code: list[str] = dataclasses.field(default_factory=list)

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


def _compile_memo_components(
    memos: Iterable[MemoDefinition] = (),
) -> tuple[
    list[tuple[str, str]],
    dict[str, list[ImportVar]],
    dict[tuple[str, str | None], ParsedImportDict],
]:
    """Compile memos grouped by their source module's mirrored output path.

    Memos that captured a source module land in a single combined file at
    ``.web/app_components/<segments>.jsx`` so the page-side import surface
    matches the source layout. Memos that can't be mirrored (``__main__``,
    unsafe module names) fall back to one file per memo at
    ``.web/utils/components/<name>.jsx`` that page-side code imports directly.

    Args:
        memos: The memos to compile.

    Returns:
        A list of ``(path, code)`` pairs to write, the aggregated imports
        across all memo modules, and the imports of each memo body keyed by
        the ``(library, symbol)`` other modules import the memo by.
    """
    output_files: list[tuple[str, str]] = []
    aggregate_imports: dict[str, list[ImportVar]] = {}
    body_imports: dict[tuple[str, str | None], ParsedImportDict] = {}
    unmirrored_files: list[tuple[str, str]] = []
    groups: collections.defaultdict[tuple[str, ...], _MemoGroup] = (
        collections.defaultdict(_MemoGroup)
    )

    def _emit_unmirrored(
        compile_fn: Callable[[dict, dict], tuple[str, dict[str, list[ImportVar]]]],
        render: dict,
        render_imports: dict,
    ) -> None:
        code, file_imports = compile_fn(render, render_imports)
        unmirrored_files.append((utils.get_memo_component_path(render["name"]), code))
        _extend_imports_in_place(aggregate_imports, file_imports)

    for memo in memos:
        if isinstance(memo, MemoComponentDefinition):
            memo_render, memo_imports = utils.compile_experimental_component_memo(memo)
            segments = memo_paths.module_to_mirrored_segments(memo.source_module)
            if segments is None:
                _emit_unmirrored(
                    _compile_single_memo_component, memo_render, memo_imports
                )
            else:
                groups[segments].add_component(memo_render, memo_imports)
        elif isinstance(memo, MemoFunctionDefinition):
            memo_render, memo_imports = utils.compile_experimental_function_memo(memo)
            segments = memo_paths.module_to_mirrored_segments(memo.source_module)
            if segments is None:
                _emit_unmirrored(
                    _compile_single_memo_function, memo_render, memo_imports
                )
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

    if groups:
        _extend_imports_in_place(aggregate_imports, _MEMO_BASE_IMPORTS)
        _apply_common_imports(aggregate_imports)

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
        self_specifier = memo_paths.mirrored_library_specifier(segments)
        group.imports.pop(self_specifier, None)
        merged_imports = utils.merge_imports(_MEMO_BASE_IMPORTS, group.imports)
        _apply_common_imports(merged_imports)
        code = templates.memo_components_template(
            imports=utils.compile_imports(merged_imports),
            components=group.components,
            functions=group.functions,
            dynamic_imports=sorted(set(group.dynamic_imports)),
            custom_codes=list(dict.fromkeys(group.custom_code)),
        )
        output_files.append((module_path, code))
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


def compile_document_root(
    head_components: list[Component],
    html_lang: str | None = None,
    html_custom_attrs: dict[str, Var | Any] | None = None,
    default_color_mode: str = "system",
    scroll_restoration: bool = True,
) -> tuple[str, str]:
    """Compile the document root.

    Args:
        head_components: The components to include in the head.
        html_lang: The language of the document, will be added to the html root element.
        html_custom_attrs: custom attributes added to the html root element.
        default_color_mode: The color mode applied before hydration when no theme
            is saved in the browser.
        scroll_restoration: Whether to render React Router's ScrollRestoration.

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
        scroll_restoration=scroll_restoration,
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
    contexts_snapshot: utils.ContextsSnapshot | None = None,
) -> tuple[str, str]:
    """Compile the initial state / context.

    Args:
        state: The app state.
        theme: The top-level app theme.
        component_imports: Optional accumulator for initial component dependencies.
        contexts_snapshot: See :func:`_compile_contexts`.

    Returns:
        The path and code of the compiled context.
    """
    # Get the path for the output file.
    output_path = utils.get_context_path()

    return output_path, _compile_contexts(
        state,
        theme,
        component_imports=component_imports,
        contexts_snapshot=contexts_snapshot,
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


def compile_page_from_context(
    page_ctx: PageContext,
    *,
    previous: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Compile a single page from a collected page context.

    Args:
        page_ctx: The collected page context to render.
        previous: Validated cache manifest, empty for a cold cache, or None
            when incremental compilation is disabled.

    Returns:
        The path and code of the compiled page.
    """
    output_path = utils.get_page_path(page_ctx.route)
    imports = {
        lib: list(fields)
        for lib, fields in (
            page_ctx.frontend_imports or page_ctx.merged_imports(collapse=True)
        ).items()
    }
    _apply_common_imports(imports)
    reads = page_ctx.source_files
    listings = set() if isinstance(reads, page_cache.SourceReads) else None
    links = compile_page_stylesheets(page_ctx.stylesheets, listings)
    if links is not None and (links_var_data := links._get_all_var_data()):
        imports = utils.merge_imports(imports, links_var_data.imports)
    if listings and isinstance(reads, page_cache.SourceReads):
        # The links name the stylesheet files these directories hold, so the
        # cache reuses the page only while they list the same entries.
        for directory in listings:
            key = f"dir:{directory.absolute()}"
            reads.observed.setdefault(key, page_cache.observation(key))

    compiled_imports = utils.compile_imports(imports)
    render = page_ctx.root_component.render()
    dynamic_imports = sorted(page_ctx.dynamic_imports)
    client_state_owns = sorted(page_ctx.client_state_names)
    custom_codes = page_ctx.custom_code_dict()
    if previous is not None:
        from reflex.compiler.page_results import reuse_jsx

        cached = reuse_jsx(
            previous,
            page_ctx,
            output_path,
            [
                render,
                compiled_imports,
                dynamic_imports,
                list(custom_codes),
                list(page_ctx.hooks),
                page_ctx.route,
                client_state_owns,
                None if links is None else str(links),
            ],
        )
        if cached is not None:
            return output_path, cached

    code = templates.page_template(
        imports=compiled_imports,
        dynamic_imports=dynamic_imports,
        custom_codes=custom_codes,
        hooks=page_ctx.hooks,
        render=render,
        route=page_ctx.route,
        client_state_owns=client_state_owns,
        links=links,
    )
    return output_path, code


def compile_memo_components(
    memos: Iterable[MemoDefinition] = (),
) -> tuple[list[tuple[str, str]], dict[str, list[ImportVar]]]:
    """Compile the memos into one module per memo.

    Args:
        memos: The memos to compile.

    Returns:
        A list of ``(path, code)`` pairs (one per memo module) alongside the
        aggregated imports across all memo modules.
    """
    files, imports, _ = _compile_memo_components(memos)
    return files, imports


def _compile_incremental_memos(
    app: App,
    miss_ctx: CompileContext | None,
    memos: Iterable[MemoDefinition],
) -> tuple[list[tuple[str, str]], ParsedImportDict]:
    """Scope the rewritten user memos and check state reads on changed pages.

    Args:
        app: Application being compiled.
        miss_ctx: Evaluated pages, or None for a memo-only rebuild.
        memos: Dirty user memo definitions and page-generated memos.

    Returns:
        Recompiled memo files and their imports.
    """
    scoped = CompileContext(app=app, pages=())
    user_memos = {id(memo) for memo in MEMOS.values()}
    definitions = [
        scope_memo_body_hooks(memo, scoped)
        if isinstance(memo, MemoComponentDefinition) and id(memo) in user_memos
        else memo
        for memo in memos
    ]
    files, imports, body_imports = _compile_memo_components((
        *definitions,
        *scoped.auto_memo_components.values(),
    ))
    if miss_ctx is not None:
        _check_no_state_reads(app, (miss_ctx.all_imports,), body_imports)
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
    from reflex.compiler.fingerprint import Registrations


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
                "Cannot index a plain Python mapping with a Var. The Var is only a placeholder at compile time and has no key to look up. Attach the data to a State field, wrap the mapping with rx.Var.create(), or pass the mapping as an rx.Var[...] argument to an @rx.memo function."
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
        component = utils.add_meta(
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


def _build_app_root(
    app: App,
    page_app_wrap_components: dict[tuple[int, str], Component],
    compile_ctx: CompileContext,
) -> tuple[Component, str | None]:
    """Assemble the app root from the pages' app wraps.

    Memo definitions the root needs (stateful wraps, the hydrate fallback) are
    registered on ``compile_ctx.auto_memo_components``.

    Args:
        app: The app being compiled.
        page_app_wrap_components: The app wraps the pages require.
        compile_ctx: The compile context receiving the root's memo definitions.

    Returns:
        The app root and the hydrate fallback's export name, if any.
    """
    app_wrappers = _resolve_app_wrap_components(app, page_app_wrap_components)
    app_root = _memoize_stateful_app_wraps(app._app_root(app_wrappers), compile_ctx)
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
        compile_ctx.app_root_memo_keys.add(hydrate_fallback_export)
    return app_root, hydrate_fallback_export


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
    compile_context.app_root_memo_keys.update(tag for tag, _ in page_context.memo_uses)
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
        name=page.route,
        route=page.route,
        root_component=component,
        stylesheets=page.stylesheets,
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


def _register_compiled_pages(app: App, compiled_pages: dict[str, PageContext]) -> None:
    """Register evaluated page components and routes on the application.

    Args:
        app: The application receiving compiled pages.
        compiled_pages: Pages evaluated by this compilation.

    Raises:
        TypeError: A compiled page root is not a Component.
    """
    for route, page_ctx in compiled_pages.items():
        if not isinstance(page_ctx.root_component, Component):
            msg = (
                f"Compiled page {route!r} root must be a Component before it can "
                "be registered on the app."
            )
            raise TypeError(msg)
        app._pages[route] = page_ctx.root_component

    app._evaluated_pages.update(compiled_pages)


def _plugin_output_tasks(
    plugins: Sequence[Plugin],
    radix_themes_plugin: RadixThemesPlugin,
    pages: Sequence[UnevaluatedPage],
):
    """Collect output tasks from configured plugins.

    Args:
        plugins: Configured plugins in execution order.
        radix_themes_plugin: Resolved theme plugin.
        pages: All registered page definitions.

    Returns:
        Scheduled save and modify tasks.
    """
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

    for plugin in plugins:
        plugin.pre_compile(
            add_save_task=add_save_task,
            add_modify_task=lambda *args, plugin=plugin: modify_files_tasks.append((
                plugin.__class__.__module__ + plugin.__class__.__name__,
                *args,
            )),
            radix_themes_plugin=radix_themes_plugin,
            unevaluated_pages=pages,
        )

    return save_tasks, modify_files_tasks


def _apply_plugin_outputs(
    output_mapping: dict[Path, str],
    plugins: Sequence[Plugin],
    modify_files_tasks: Sequence[tuple[str, str, Callable[[str], str]]],
    cached_sources: dict[str, str] | None = None,
) -> dict[str, str]:
    """Apply static assets and modifiers, preserving unmodified source content.

    Args:
        output_mapping: Fresh compiler and save-task output, updated in place.
        plugins: Configured plugins.
        modify_files_tasks: Ordered file modifications.
        cached_sources: Original content of reused files before any modifiers.

    Returns:
        Original contents needed to replay modifiers on the next cache hit.
    """
    cached_sources = cached_sources or {}
    sources = {}
    for plugin in plugins:
        for static_file_path, content in plugin.get_static_assets():
            path = utils.resolve_path_of_web_dir(static_file_path)
            if path in output_mapping:
                logger.warning(
                    f"Plugin {plugin.__class__.__name__} is overwriting existing files at {path}."
                )
            output_mapping[path] = (
                content.decode("utf-8") if isinstance(content, bytes) else content
            )

    # Apply the default PostCSS config after whole-file
    # replacements and before modifiers, even on hits from older caches.
    postcss = utils.resolve_path_of_web_dir(constants.Dirs.POSTCSS_JS)
    if postcss not in output_mapping:
        with page_cache.untracked():
            output_mapping[postcss] = frontend_skeleton._compile_postcss_config()

    for plugin_name, file_path, modify_fn in modify_files_tasks:
        path = utils.resolve_path_of_web_dir(file_path)
        file_content = output_mapping.get(path, cached_sources.get(str(path)))
        if file_content is None:
            if path.exists():
                file_content = path.read_text()
            else:
                msg = f"Plugin {plugin_name} is trying to modify {path} but it does not exist."
                raise FileNotFoundError(msg)
        sources.setdefault(str(path), file_content)
        output_mapping[path] = modify_fn(file_content)

    # A modifier may stop scheduling work on a cache hit. Restore the
    # original code only on a still-present, reused file. A cached path must
    # never authorize writing outside this build's web directory.
    if cached_sources:
        web = prerequisites.get_web_dir().resolve()
        for name, original in cached_sources.items():
            path = Path(name)
            if (
                name not in sources
                and path not in output_mapping
                and path.is_file()
                and path.resolve().is_relative_to(web)
            ):
                output_mapping[path] = original
    return sources


def _reset_compile_registries(compiler_plugins: Sequence[Plugin]) -> None:
    """Reset the registries a compile fills before any page is evaluated.

    Args:
        compiler_plugins: The resolved compiler plugins.
    """
    from reflex_base.components.dynamic import _reset_bundled_libraries_for_compile

    _reset_bundled_libraries_for_compile()
    # Drop cached memo wrapper classes so each compile recomputes a memo's
    # ``library`` from the current module layout (handles a module flipping to
    # a package across hot reloads).
    reset_memo_component_classes()
    # Page evaluation rebuilds every chain that is not interned by handler, so
    # entries from an earlier compile can only retain dead chains.
    RegistrationContext.ensure_context()._reset_compile_caches()
    _bundle_plugin_frontend_dependencies(compiler_plugins)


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


@_collect_declarations()
def _compile_from_cache(
    app: App,
    compiler_plugins: Sequence[Plugin],
    radix_themes_plugin: RadixThemesPlugin,
    *,
    prerender_routes: bool,
    use_rich: bool,
    registrations: Registrations,
) -> CompileContext | bool:
    """Compile from the compile cache, writing the plugin outputs on success.

    Args:
        app: The app.
        compiler_plugins: The resolved compiler plugins.
        radix_themes_plugin: The resolved Radix Themes plugin.
        prerender_routes: Whether to prerender routes.
        use_rich: Whether to show rich progress.
        registrations: The captured page and app inputs.

    Returns:
        True when the cache compiled the app, the evaluated pages to adopt
        when it fell back after evaluating, else False.
    """
    from reflex.compiler import disk_cache, rebuild

    config = get_config()
    pending = disk_cache.PendingBuild()
    outputs = pending.files
    rebuilt = rebuild.try_incremental_rebuild(
        app,
        compiler_plugins=compiler_plugins,
        prerender_routes=prerender_routes,
        use_rich=use_rich,
        pending=pending,
        registrations=registrations,
    )
    if rebuilt is True:
        save_tasks, modify_tasks = _plugin_output_tasks(
            config.plugins,
            radix_themes_plugin,
            list(app._unevaluated_pages.values()),
        )
        stylesheet_path, stylesheet_code = compile_root_stylesheet(
            app.stylesheets, app.reset_style, plugins=compiler_plugins
        )
        outputs[utils.resolve_path_of_web_dir(stylesheet_path)] = stylesheet_code
        # The Vite allowlist depends on the stylesheets linked so far.
        outputs[
            utils.resolve_path_of_web_dir(constants.ReactRouter.VITE_CONFIG_FILE)
        ] = frontend_skeleton._compile_vite_config(config)
        for task_fn, args, kwargs in save_tasks:
            result = task_fn(*args, **kwargs)
            if result is not None:
                for path, code in result if isinstance(result, list) else [result]:
                    outputs[utils.resolve_path_of_web_dir(path)] = code
        pending.plugin_sources = _apply_plugin_outputs(
            outputs,
            config.plugins,
            modify_tasks,
            pending.plugin_sources,
        )
        pending.publish(lambda: _run_post_frontend_compile(app))
    return rebuilt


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
                "To access rx.State in frontend components, the app must "
                "enable state: remove enable_state=False from rx.App()."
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
    serving: bool = False,
    compile_initial_state: bool = True,
    backend_only: bool = False,
) -> bool:
    """Compile an app using the compiler plugin pipeline.

    Args:
        app: The app to compile.
        prerender_routes: Whether to prerender the routes.
        dry_run: Whether to compile the app without saving it.
        use_rich: Whether to use rich progress bars.
        serving: Whether this process serves the app after compiling. It
            needs every page evaluated to register their states, so the
            incremental cache is not used.
        compile_initial_state: Whether a skipped compile still serializes the
            initial state. The ``reflex db`` commands only need the pages evaluated.
        backend_only: Whether to take the backend-only path without asking the
            app whether to compile.

    Returns:
        ``True`` when a real frontend compile ran, ``False`` when the call
        short-circuited (backend-only paths that only re-evaluate pages).
    """
    app._apply_decorated_pages()
    app._check_routes_conflict()
    config = get_config()
    _register_plugin_routes(app, config.plugins)
    app._pages = {}
    app._cached_component_counts = None

    from reflex.utils import compile_daemon

    # The explicit skip decision can consume a one-shot marker. Keep it
    # separate from daemon ownership, which can change during the wait.
    requested = not backend_only and app._should_compile()
    should_compile = requested and compile_daemon.owns_compilation()
    # A direct ASGI start has no matching build to rely on. The same routes
    # can now create different state classes, even with an unchanged page list.
    outputs_current = not backend_only
    if (
        not backend_only
        and not dry_run
        and not should_compile
        and (requested or compile_daemon.daemon_active())
    ):
        outputs_current = compile_daemon.wait_for_compile()
        if requested and not outputs_current:
            should_compile = compile_daemon.owns_compilation()

    # Without current outputs, register state from all pages without reading
    # or publishing build metadata.
    use_markers = outputs_current and not dry_run
    # Without the registry a compile saves, the libraries the frontend bundles
    # are derived from the compiler plugins' page hooks, which need every page.
    derive_libraries = (
        not should_compile
        and compile_initial_state
        and app._state is not None
        and (not outputs_current or not utils._restore_bundled_libraries())
    )
    if use_markers and not should_compile and not derive_libraries:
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

        if use_markers:
            app._write_stateful_pages_marker()
        if compile_initial_state and app._state is not None:
            utils._compile_initial_state(app._state)
            if derive_libraries and use_markers:
                utils._save_bundled_libraries()
        return False

    from reflex.compiler import disk_cache

    cache_on = (
        not dry_run
        and not serving
        and environment.REFLEX_COMPILE_CACHE.get()
        and config.app_module_import is None
    )
    # The lock belongs to the parent through a speculative fork. Serialize
    # cache hits, fallbacks and uncached writers to the same web directory.
    with (
        contextlib.nullcontext()
        if dry_run
        else path_ops.file_lock(disk_cache._manifest_path()),
        page_cache.record_settings()
        if cache_on
        else contextlib.nullcontext() as settings,
    ):
        return _compile_frontend(
            app, config, prerender_routes, dry_run, use_rich, settings
        )


def _compile_frontend(
    app: App,
    config: Config,
    prerender_routes: bool,
    dry_run: bool,
    use_rich: bool,
    settings: dict[str, str] | None,
) -> bool:
    """Compile the frontend under the output directory's writer lock.

    Args:
        app: Registered application.
        config: Active compiler configuration.
        prerender_routes: Whether to prerender routes.
        dry_run: Evaluate without publishing files.
        use_rich: Whether to show rich progress.
        settings: The environment variables and config fields read outside
            the pages so far, when the compile cache is on.

    Returns:
        Whether the frontend was compiled.

    Raises:
        ReflexRuntimeError: If a stateless app references state.
    """
    cache_on = settings is not None

    compiler_plugins, radix_themes_plugin = _resolve_radix_themes_plugin(
        app,
        config.plugins,
    )
    # Experimental incremental compile cache: in a fresh process, recompile only
    # the pages whose source changed and reuse the rest from the on-disk
    # manifest. Falls back to a full compile on any unsafe condition; pages the
    # attempt already compiled before falling back are adopted, not redone.
    evaluated: CompileContext | None = None
    registrations: Registrations | None = None
    recorder = None
    if cache_on:
        from reflex.compiler import disk_cache, page_results
        from reflex.compiler.fingerprint import Registrations

        page_cache.enable_read_tracking()
        recorder = page_results.record_page_reads
        # Taken before any page evaluates: evaluation mutates components.
        registrations = Registrations.capture(app, radix_themes_plugin)
        from reflex.utils import compile_daemon

        def attempt() -> CompileContext | bool:
            return _compile_from_cache(
                app,
                compiler_plugins,
                radix_themes_plugin,
                prerender_routes=prerender_routes,
                use_rich=use_rich,
                registrations=registrations,
            )

        if compile_daemon.compiled_in_predicting_child(lambda: attempt() is True):
            # The child's pages never existed here; the manifest it wrote has
            # their counts for the compile telemetry.
            if (manifest := disk_cache.load_manifest()) is not None:
                app._cached_component_counts = disk_cache.manifest_component_counts(
                    manifest
                )
            return True
        rebuilt = attempt()
        if isinstance(rebuilt, CompileContext):
            evaluated = rebuilt
        elif rebuilt:
            return True

    progress = console.progress() if use_rich else console.PoorProgress()
    fixed_steps = 8
    all_pages = list(app._unevaluated_pages.values())
    if evaluated is None:
        pages_to_compile = all_pages
        _reset_compile_registries(compiler_plugins)
    else:
        # The incremental attempt already did the resets above and bundled what
        # its pages registered; only the pages it never touched remain.
        pages_to_compile = [
            page for page in all_pages if page.route not in evaluated.compiled_pages
        ]
    base_total = (len(pages_to_compile) * 2) + fixed_steps + len(config.plugins)
    progress.start()
    task = progress.add_task("Compiling:", total=base_total)

    compile_ctx = CompileContext(
        app=app,
        pages=pages_to_compile,
        separate_page_memos=cache_on,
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
        _collect_declarations() if evaluated is not None else contextlib.nullcontext(),
        compile_ctx,
    ):
        compile_ctx.compile(
            page_source_recorder=recorder,
            render_page=partial(compile_page_from_context, previous={})
            if cache_on
            else None,
            evaluate_progress=lambda: progress.advance(task),
            render_progress=lambda: progress.advance(task),
        )
    if evaluated is not None:
        compile_ctx.absorb(evaluated, all_pages)
        # The two passes rendered disjoint subsets in their own declaration
        # scopes. Replay their hooks in page order before checking shared memos.
        for page_ctx in compile_ctx.compiled_pages.values():
            _check_declarations(page_ctx.hooks)

    _register_compiled_pages(app, compile_ctx.compiled_pages)
    app._stateful_pages.update(dict.fromkeys(compile_ctx.stateful_routes))
    from reflex.compiler import disk_cache

    if not dry_run:
        # Full rebuilds (including fallbacks) may touch outputs before
        # rendering completes. Retire the old manifest before the first write.
        disk_cache._manifest_path().unlink(missing_ok=True)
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

    all_imports = compile_ctx.all_imports
    progress.advance(task)

    before_root = MEMOS.copy() if cache_on else None
    # Wrapper and fallback factories run only on a full build. Observe their
    # dependencies once, just as for a page that may be reused from disk.
    with (
        page_cache.record_reads()
        if cache_on
        else contextlib.nullcontext() as root_reads
    ):
        app_root, hydrate_fallback_export = _build_app_root(
            app, compile_ctx.app_wrap_components, compile_ctx
        )
    # A fresh process has not run these factories when it checks the cache.
    # A warm process can already hold an older definition for the same key.
    root_memos = (
        {key for key, memo in MEMOS.items() if before_root.get(key) is not memo}
        if before_root is not None
        else None
    )
    all_imports = utils.merge_imports(all_imports, app_root._get_all_imports())
    # Fail on a read in a page or the app root before the memos compile.
    _check_no_state_reads(app, (all_imports,), {})
    state_roots = [all_imports]

    if hydrate_fallback_export is not None:
        # root.jsx re-exports the fallback, so nothing else imports it.
        state_roots.append({
            memo_paths.unmirrored_library_specifier(hydrate_fallback_export): [
                ImportVar(tag=hydrate_fallback_export)
            ]
        })

    # Before the memo snapshot: a plugin's head hook may register a memo.
    head_components = _head_components(app.head_components, config.plugins)

    # A snapshot: evaluating a memo body may register another memo.
    definitions = list(MEMOS.values())
    if evaluated is not None:
        # During fallback the miss pages ran first. Restore registration
        # order within shared files, keeping import-time definitions first.
        order: dict[str | None, int] = {
            page.route: index for index, page in enumerate(all_pages)
        }
        definitions.sort(key=lambda memo: order.get(memo.owner_route, -1))
    memos = [
        scope_memo_body_hooks(memo, compile_ctx)
        if isinstance(memo, MemoComponentDefinition)
        else memo
        for memo in definitions
    ]
    memo_component_files, memo_components_imports, memo_body_imports = (
        _compile_memo_components((
            *memos,
            *compile_ctx.auto_memo_components.values(),
        ))
    )
    _check_no_state_reads(app, state_roots, memo_body_imports)
    compile_results.extend(memo_component_files)
    all_imports = utils.merge_imports(all_imports, memo_components_imports)
    progress.advance(task)

    compile_results.append(
        compile_document_root(
            head_components,
            html_lang=app.html_lang,
            html_custom_attrs=(
                {"suppressHydrationWarning": True, **app.html_custom_attrs}
                if app.html_custom_attrs
                else {"suppressHydrationWarning": True}
            ),
            default_color_mode=_resolve_default_color_mode(
                radix_themes_plugin.get_theme()
            ),
            scroll_restoration=app.scroll_restoration,
        )
    )
    progress.advance(task)

    if not dry_run:
        with (
            log.timing(logger, "Copy assets"),
            otel.span("reflex.compile.copy_assets"),
            page_cache.untracked(),
        ):
            utils._sync_app_assets()

    with page_cache.untracked():
        save_tasks, modify_files_tasks = _plugin_output_tasks(
            config.plugins, radix_themes_plugin, all_pages
        )

    if save_tasks:
        _set_progress_total(progress, task, base_total + len(save_tasks))

    progress.advance(task, advance=len(config.plugins))

    with page_cache.untracked():
        compile_results.append(
            compile_root_stylesheet(
                app.stylesheets,
                app.reset_style,
                plugins=compiler_plugins,
            )
        )
    progress.advance(task)

    # Reinitialize vite config in case runtime options have changed. Like the
    # other untracked outputs, every compile regenerates it, after linking both
    # page and global stylesheets for its allowlist.
    with page_cache.untracked():
        compile_results.append((
            constants.ReactRouter.VITE_CONFIG_FILE,
            frontend_skeleton._compile_vite_config(config),
        ))
    compile_results.append(compile_theme(app.style))
    progress.advance(task)

    for task_fn, args, kwargs in save_tasks:
        with page_cache.untracked():
            result = task_fn(*args, **kwargs)
        if result is None:
            progress.advance(task)
            continue
        if isinstance(result, list):
            compile_results.extend(result)
        else:
            compile_results.append(result)
        progress.advance(task)

    contexts_snapshot = (
        utils.compile_contexts_snapshot(app._state)
        if cache_on and app._state is not None
        else None
    )
    compile_results.extend([
        compile_contexts(
            app._state,
            radix_themes_plugin.get_theme(),
            component_imports=all_imports,
            contexts_snapshot=contexts_snapshot,
        ),
        utils._compile_bundled_libraries(),
    ])
    progress.advance(task)

    compile_results.append(compile_app_root(app_root, hydrate_fallback_export))
    progress.advance(task)
    # The rest regenerates its outputs on every compile.
    app_settings = dict(settings or {})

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

    plugin_sources = _apply_plugin_outputs(
        output_mapping, config.plugins, modify_files_tasks
    )

    inventory: publication.Inventory = {}
    with log.timing(logger, "Write to Disk"), otel.span("reflex.compile.write"):
        if cache_on:
            publication.publish(output_mapping, inventory)
        else:
            for output_path, code in output_mapping.items():
                utils.write_file(output_path, code)

    _run_post_frontend_compile(app)
    if cache_on:
        disk_cache.write_manifest(
            compile_ctx,
            all_pages,
            all_imports,
            plugin_sources=plugin_sources,
            outputs=inventory,
            root_memos=root_memos,
            contexts_snapshot=contexts_snapshot,
            registrations=registrations,
            settings=app_settings,
            root_reads=root_reads,
        )

    return True
