"""Common utility functions used in the compiler."""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import copy
import hashlib
import json
import operator
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import MISSING
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypedDict, TypeVar, get_args, get_origin
from urllib.parse import urlparse

from reflex_base import constants
from reflex_base.components.client_state_context import (
    local_client_state_names,
    scoped_memo_wrapper,
)
from reflex_base.components.component import BaseComponent, Component, ComponentStyle
from reflex_base.components.dynamic import _bundle_imports
from reflex_base.components.memo import (
    DEFAULT_MEMO_WRAPPER,
    MemoComponentDefinition,
    MemoFunctionDefinition,
    MemoParamKind,
)
from reflex_base.constants.base import Javascript
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.js.modules import _package_imports, _ScriptModule
from reflex_base.js.stubs import (
    _SIGNATURES_SCRIPT,
    _TYPESCRIPT_PACKAGE,
    Signatures,
    _header_module,
    _is_generated,
    _module_digest,
    _read_header,
    _render_stub,
)
from reflex_base.registry import RegistrationContext
from reflex_base.style import Style
from reflex_base.utils import console, format, imports, memo_paths, serializers, types
from reflex_base.utils.exceptions import ReflexRuntimeError, VarTypeError
from reflex_base.utils.imports import ImportVar, ParsedImportDict
from reflex_base.vars.base import Field, Var, VarData
from reflex_base.vars.function import DestructuredArg
from reflex_components_core.base import Description, Image, Scripts
from reflex_components_core.base.document import Links, ScrollRestoration
from reflex_components_core.base.document import Meta as ReactMeta
from reflex_components_core.el.elements.metadata import Head, Link, Meta, Title
from reflex_components_core.el.elements.other import Html
from reflex_components_core.el.elements.sectioning import Body

from reflex.assets import _unlinked_shared_assets
from reflex.istate.delta import _resolve_delta
from reflex.istate.storage import (
    ClientStorageBase,
    Cookie,
    LocalStorage,
    SessionStorage,
)
from reflex.state import BaseState, cache_initial_snapshot
from reflex.utils import path_ops
from reflex.utils.exec import is_prod_mode
from reflex.utils.prerequisites import get_web_dir

if TYPE_CHECKING:
    from reflex_base.components.memo import _MemoBodyAnalysis

# To re-export this function.
merge_imports = imports.merge_imports
write_file = path_ops.write_file

# How long reading the types of the app's JavaScript modules may take.
_SIGNATURES_TIMEOUT = 120

# The type of JSON that Reflex reads back, such as a TypedDict.
_Shape = TypeVar("_Shape")


def compile_import_statement(fields: list[ImportVar]) -> tuple[str, list[str]]:
    """Compile an import statement.

    Args:
        fields: The set of fields to import from the library.

    Returns:
        The libraries for default and rest.
        default: default library. When install "import def from library".
        rest: rest of libraries. When install "import {rest1, rest2} from library"

    Raises:
        ValueError: If there is more than one default import.
    """
    # ignore the ImportVar fields with render=False during compilation
    fields_set = {field for field in fields if field.render}

    # Check for default imports.
    defaults = {field for field in fields_set if field.is_default}
    if len(defaults) >= 2:
        msg = "Only one default import is allowed."
        raise ValueError(msg)

    # Get the default import, and the specific imports.
    default = next(iter({field.name for field in defaults}), "")
    rest = {field.name for field in fields_set - defaults}

    return default, sorted(rest)


def validate_imports(import_dict: ParsedImportDict):
    """Verify that the same Tag is not used in multiple import.

    Args:
        import_dict: The dict of imports to validate

    Raises:
        ValueError: if a conflict on "tag/alias" is detected for an import.
    """
    used_tags = {}
    for lib, imported_items in import_dict.items():
        for imported_item in imported_items:
            import_name = (
                f"{imported_item.tag}/{imported_item.alias}"
                if imported_item.alias
                else imported_item.tag
            )
            if import_name in used_tags:
                already_imported = used_tags[import_name]
                if (already_imported[0] == "$" and already_imported[1:] == lib) or (
                    lib[0] == "$" and lib[1:] == already_imported
                ):
                    used_tags[import_name] = lib if lib[0] == "$" else already_imported
                    continue
                msg = f"Can not compile, the tag {import_name} is used multiple time from {lib} and {used_tags[import_name]}"
                raise ValueError(msg)
            if import_name is not None:
                used_tags[import_name] = lib


class _ImportDict(TypedDict):
    lib: str
    default: str
    rest: list[str]


def compile_imports(import_dict: ParsedImportDict) -> list[_ImportDict]:
    """Compile an import dict.

    Args:
        import_dict: The import dict to compile.

    Returns:
        The list of import dict.

    Raises:
        ValueError: If an import in the dict is invalid.
    """
    collapsed_import_dict: ParsedImportDict = imports.collapse_imports(import_dict)
    validate_imports(collapsed_import_dict)
    import_dicts: list[_ImportDict] = []
    for lib, fields in collapsed_import_dict.items():
        # prevent lib from being rendered on the page if all imports are non rendered kind
        if not any(f.render for f in fields):
            continue

        lib_paths: dict[str, list[ImportVar]] = {}

        for field in fields:
            lib_paths.setdefault(field.package_path, []).append(field)

        compiled = {
            path: compile_import_statement(fields) for path, fields in lib_paths.items()
        }

        for path, (default, rest) in compiled.items():
            if not lib:
                if default:
                    msg = "No default field allowed for empty library."
                    raise ValueError(msg)
                if rest is None or len(rest) == 0:
                    msg = "No fields to import."
                    raise ValueError(msg)
                import_dicts.extend(get_import_dict(module) for module in sorted(rest))
                continue

            # remove the version before rendering the package imports
            formatted_lib = format.format_library_name(lib) + (
                path if path != "/" else ""
            )

            import_dicts.append(get_import_dict(formatted_lib, default, rest))
    return import_dicts


def get_import_dict(
    lib: str, default: str = "", rest: list[str] | None = None
) -> _ImportDict:
    """Get dictionary for import template.

    Args:
        lib: The importing react library.
        default: The default module to import.
        rest: The rest module to import.

    Returns:
        A dictionary for import template.
    """
    return _ImportDict(
        lib=lib,
        default=default,
        rest=rest or [],
    )


def save_error(error: Exception) -> str:
    """Save the error to a file.

    Args:
        error: The error to save.

    Returns:
        The path of the saved error.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d__%H-%M-%S")
    constants.Reflex.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = constants.Reflex.LOGS_DIR / f"error_{timestamp}.log"
    traceback.TracebackException.from_exception(error).print(file=log_path.open("w+"))
    return str(log_path)


def _sorted_keys(d: Mapping[str, Any]) -> dict[str, Any]:
    """Sort the keys of a dictionary.

    Args:
        d: The dictionary to sort.

    Returns:
        A new dictionary with sorted keys.
    """
    return dict(sorted(d.items(), key=operator.itemgetter(0)))


def compile_state(state: type[BaseState]) -> dict:
    """Compile the state of the app.

    Args:
        state: The app state object.

    Returns:
        A dictionary of the compiled state.
    """
    initial_state = state(_reflex_internal_init=True).dict(initial=True)
    try:
        _ = asyncio.get_running_loop()
    except RuntimeError:
        # Normally the compile runs before any event loop starts, we asyncio.run is available for calling.
        resolved_initial_state = asyncio.run(_resolve_delta(initial_state))
    else:
        with concurrent.futures.ThreadPoolExecutor() as pool:
            resolved_initial_state = pool.submit(
                asyncio.run, _resolve_delta(initial_state)
            ).result()
    # A backend in this process diffs first hydrates against these exact values.
    cache_initial_snapshot(state, resolved_initial_state)
    return _sorted_keys(resolved_initial_state)


def _compile_initial_state(
    state: type[BaseState], *, component_imports: ParsedImportDict | None = None
) -> tuple[dict, str]:
    """Serialize initial state while discovering its dynamic component imports.

    Args:
        state: The app state class.
        component_imports: Optional accumulator for frontend package installation.

    Returns:
        The initial state dictionary and its serialized JSON.
    """

    def serialize_initial_value(value: Any) -> Any:
        """Register a component's imports before serializing its initial value.

        Args:
            value: An initial state value requiring a custom serializer.

        Returns:
            The serialized value.
        """
        if isinstance(value, Component):
            value_imports = value._get_all_imports()
            _bundle_imports(value_imports)
            if component_imports is not None:
                for library, fields in value_imports.items():
                    component_imports.setdefault(library, []).extend(fields)
        return serializers.serialize(value)

    initial_state = compile_state(state)
    return initial_state, format.json_dumps(
        initial_state, default=serialize_initial_value
    )


def _compile_bundled_libraries() -> tuple[str, str]:
    """Return the bundled-library registry as a frontend build artifact.

    Returns:
        The output path and serialized registry.
    """
    bundled_libraries = RegistrationContext.ensure_context().bundled_libraries
    return constants.Dirs.BUNDLED_LIBRARIES, format.json_dumps(bundled_libraries)


# The script in ``.web`` that reads JavaScript modules with the bundler's parser.
_SCRIPT_MODULES_SCRIPT = "script-modules.js"


class _ScriptExports(TypedDict):
    """What ``script-modules.js`` reads of one module."""

    # The module and every local file it reaches, the module first, each by the
    # path its import names.
    files: list[str]
    functions: list[str]
    values: list[str]
    # Whether an `export * from` exports names the module does not list.
    exportsAll: bool


class _ScriptSyntaxError(TypedDict):
    """The first syntax error of a file."""

    file: str
    line: int
    column: int
    message: str


class _ScriptLinkLoop(TypedDict):
    """An import of a file that reaches itself again through a directory link."""

    importer: str
    file: str
    link: str


class _ScriptMissingImport(TypedDict):
    """A relative import of a file that does not exist."""

    importer: str
    specifier: str


class _ScriptModulesReport(TypedDict):
    """What ``script-modules.js`` prints."""

    # The version of this shape, which the script changes with it.
    format: Literal[1]
    modules: dict[str, _ScriptExports]
    # Per script or stylesheet, the specifiers it imports that are not local files.
    imports: dict[str, list[str]]
    errors: list[_ScriptSyntaxError]
    loops: list[_ScriptLinkLoop]
    missing: list[_ScriptMissingImport]


def _run_web_script(
    script: str, paths: Iterable[Path], timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a script of ``.web`` on JavaScript modules, with Node.js or Bun.

    Args:
        script: The script, such as ``script-modules.js``.
        paths: The modules.
        timeout: How long it may run, in seconds; unlimited if None.

    Returns:
        The finished process, with its output.

    Raises:
        FileNotFoundError: If neither Node.js nor Bun is installed to run it.
    """
    runtime = path_ops.get_node_path() or path_ops.get_bun_path()
    if runtime is None:
        msg = (
            "Node.js or Bun not found: Reflex runs one to read the JavaScript "
            "modules the app imports from Python. You might need to rerun "
            "`reflex init` or install either."
        )
        raise FileNotFoundError(msg)
    return subprocess.run(
        [str(runtime), script, *map(str, paths)],
        cwd=get_web_dir(),
        capture_output=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )


def _parse_json(text: str, shape: type[_Shape]) -> _Shape | None:
    """Parse JSON that Reflex wrote, if it has the shape this version reads.

    Args:
        text: The JSON, such as the output of a script of ``.web``.
        shape: Its type, such as the TypedDict of that output.

    Returns:
        The value, or None if the text is not JSON of that shape, as one that
        another Reflex version wrote can be.
    """
    try:
        value = json.loads(text)
    except ValueError:
        return None
    # Every level: the types in a signature nest as deep as the code's own do.
    return value if types._isinstance(value, shape, nested=sys.maxsize) else None


def _unreadable_output(script: str) -> str:
    """Say that a script of ``.web`` printed output of another shape, and the fix.

    Args:
        script: The script.

    Returns:
        The message.
    """
    web_dir = get_web_dir()
    return (
        f"{web_dir / script} printed output that this version of Reflex does not "
        "read, so it is likely left over from another version. Delete "
        f"{web_dir} so that the next run writes it again."
    )


def _read_script_modules(paths: Sequence[Path]) -> _ScriptModulesReport:
    """Read JavaScript modules with ``script-modules.js``, run in ``.web``.

    Args:
        paths: The modules.

    Returns:
        Each module's files and exports, each script's and stylesheet's
        imports, the first syntax error of each file, each import of a file
        that reaches itself again through a directory link, and each relative
        import of a file that does not exist.

    Raises:
        FileNotFoundError: If neither Node.js nor Bun is installed to run it.
        ReflexRuntimeError: If the script fails, or prints output of another
            shape, as one that another Reflex version left in ``.web`` can.
    """
    process = _run_web_script(_SCRIPT_MODULES_SCRIPT, paths)
    if process.returncode:
        msg = (
            "Reflex could not read the JavaScript modules the app imports from "
            f"Python: {_SCRIPT_MODULES_SCRIPT} failed. If this repeats, delete "
            f"{get_web_dir() / Javascript.NODE_MODULES} so that the next run "
            "reinstalls the frontend packages, or report the error at "
            "https://github.com/reflex-dev/reflex/issues:\n"
            f"{process.stderr.strip()}"
        )
        raise ReflexRuntimeError(msg)
    report = _parse_json(process.stdout, _ScriptModulesReport)
    if report is None:
        raise ReflexRuntimeError(_unreadable_output(_SCRIPT_MODULES_SCRIPT))
    return report


def _check_script_names(
    module: str, names: set[str], exports: _ScriptExports, shown: Path
) -> None:
    """Check that a JavaScript module exports a function of each name Python uses.

    Args:
        module: The module's Python name.
        names: The names Python looked up on it.
        exports: Its exports.
        shown: Its file, as the error names it.

    Raises:
        ReflexRuntimeError: If a name is exported as a value, or not exported.
    """
    for name in sorted(names.difference(exports["functions"])):
        if name in exports["values"]:
            msg = (
                f"`{name}` is used from {module} as a function, but {shown} "
                f"exports {name} as a value, and Python can only call functions. "
                f"Export a function instead, as in `export function {name}() "
                "{ ... }`."
            )
        elif exports["exportsAll"]:
            continue
        else:
            functions = ", ".join(exports["functions"]) or "none"
            msg = (
                f"`{name}` is used from {module}, but {shown} exports no "
                f"function named {name} (its functions: {functions}). Export it "
                f"from {shown}, as in `export function {name}() {{ ... }}`, or "
                "correct the name in Python."
            )
        raise ReflexRuntimeError(msg)


def _check_script_files(module: str, files: list[str], package_dir: Path) -> None:
    """Check that a JavaScript module reaches no file outside the app's package.

    The bundler reads the package through a link in ``.web`` and resolves each
    import from the path that names it, so a file outside the package would be
    looked for inside ``.web``.

    Args:
        module: The module's Python name.
        files: The module and the local files it reaches, by the paths their
            imports name.
        package_dir: The directory of the app's package.

    Raises:
        ReflexRuntimeError: If a file is outside the package's directory.
    """
    for file in files:
        if not Path(file).is_relative_to(package_dir):
            msg = (
                f"The JavaScript module {module} imports {file}, which is outside "
                f"{package_dir}, the directory of the app's package, and only that "
                "directory is linked into the compiled app. Move the file into it, "
                "or publish it as an npm package and import it by name."
            )
            raise ReflexRuntimeError(msg)


def _link_directory(link: Path, target: Path) -> None:
    """Make a path a link to a directory, unless it is one already.

    Whatever else is at the path, a link elsewhere or a directory, is replaced.
    On Windows, where a symbolic link needs a privilege most users lack, the
    link is a directory junction.

    Args:
        link: The path.
        target: The directory, by its absolute path.
    """
    if os.path.realpath(link) == os.path.realpath(target):
        return
    try:
        # Removes a link of either kind; a directory raises.
        link.unlink()
    except FileNotFoundError:
        link.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        shutil.rmtree(link)
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def compile_script_modules(
    modules: Mapping[str, _ScriptModule],
) -> tuple[
    list[tuple[str, str]], dict[str, list[ImportVar]], dict[Path, _ScriptExports]
]:
    """Compile the JavaScript modules the app imports from Python.

    They are read with the bundler's parser, so the frontend packages must be
    installed. ``utils/script_modules/<package>`` is linked to the app's
    package directory, so the bundler reads the modules and the files they
    import where they are, and ``utils/scripts.js`` maps each module's Python
    name to a function that loads it through that link. An app that imports
    none runs nothing.

    Args:
        modules: The modules, by name.

    Returns:
        The (path, code) outputs; the npm packages to install, which are those
        the modules import and typescript, which reads their types for
        ``write_script_stubs``; and what was read of each module, by its file.

    Raises:
        ReflexRuntimeError: If a file does not parse, imports a relative path
            of no file, or reaches itself again through a directory link, and
            as the checks this calls do, if
            Python uses a name a module does not export as a function, or a
            module reaches a file outside the app's package.
    """
    web_dir = get_web_dir()
    index = str(web_dir / (constants.Dirs.SCRIPTS_PATH + constants.Ext.JS))
    if not modules:
        return [(index, "export default {};\n")], {}, {}
    # Not resolved: the bundler reads each file where the path Python imports
    # names it, through any link on the way.
    paths = {
        name: Path(os.path.abspath(module.path))  # noqa: PTH100
        for name, module in modules.items()
    }
    report = _read_script_modules(list(paths.values()))
    if report["errors"]:
        error = report["errors"][0]
        msg = (
            f"Syntax error at {error['file']}:{error['line']}:{error['column']}: "
            f"{error['message']}. Fix the code there: the app imports this file "
            "from Python, directly or through another JavaScript module."
        )
        raise ReflexRuntimeError(msg)
    if report["missing"]:
        missing = report["missing"][0]
        importer = Path(missing["importer"])
        msg = (
            f"The file {importer} imports {missing['specifier']!r}, which names no "
            f"file relative to {importer.parent}, so the bundler cannot build it. "
            "Create the file, or correct the path in the import."
        )
        raise ReflexRuntimeError(msg)
    if report["loops"]:
        loop = report["loops"][0]
        msg = (
            f"The JavaScript file {loop['importer']} imports {loop['file']} "
            f"through {loop['link']}, a link back to a directory its imports were "
            "already in, so the bundler would import the same files again one link "
            "deeper, without end. Import the file by a path that does not go "
            f"through {loop['link']}, or replace {loop['link']} with a real "
            "directory."
        )
        raise ReflexRuntimeError(msg)
    modules_dir = web_dir / constants.Dirs.SCRIPT_MODULES_PATH
    read: dict[Path, _ScriptExports] = {}
    loaders = ""
    for name, module in modules.items():
        path = paths[name]
        exports = report["modules"][str(path)]
        package_dir = path.parents[name.count(".") - 1]
        _check_script_files(name, exports["files"], package_dir)
        shown = path.relative_to(package_dir.parent)
        _check_script_names(name, module.names, exports, shown)
        _link_directory(modules_dir / package_dir.name, package_dir)
        read[module.path] = exports
        specifier = json.dumps(
            f"$/{constants.Dirs.SCRIPT_MODULES_PATH}/{shown.as_posix()}"
        )
        loaders += f"  {json.dumps(name)}: () => import({specifier}),\n"
    package_imports = {
        package: [ImportVar(tag=None, render=False)]
        for file, specifiers in report["imports"].items()
        for package in _package_imports(Path(file), specifiers)
    }
    # In every mode, so that the app's lockfile is the same in each. The browser
    # bundle never imports it.
    package_imports[_TYPESCRIPT_PACKAGE] = [ImportVar(tag=None, render=False)]
    outputs = [(index, f"export default {{\n{loaders}}};\n")]
    return outputs, package_imports, read


def _read_script_signatures(paths: Sequence[Path]) -> Signatures | None:
    """Read the signatures of the exports of JavaScript modules.

    Runs ``script-signatures.js`` in ``.web``, where typescript is installed.

    Args:
        paths: The modules.

    Returns:
        The signatures and the files they were read from, or None if they could
        not be read, which this warns about: the script failed, timed out, or
        printed output of another shape.
    """
    try:
        process = _run_web_script(_SIGNATURES_SCRIPT, paths, _SIGNATURES_TIMEOUT)
    except subprocess.TimeoutExpired as error:
        detail = str(error)
    else:
        if process.returncode:
            detail = process.stderr.strip()
        elif (signatures := _parse_json(process.stdout, Signatures)) is not None:
            return signatures
        else:
            detail = None
    _warn_untyped(
        paths,
        _unreadable_output(_SIGNATURES_SCRIPT)
        if detail is None
        else (
            f"{_SIGNATURES_SCRIPT} failed. If this repeats, delete "
            f"{get_web_dir() / Javascript.NODE_MODULES} so that the next run reinstalls "
            "typescript, or report the error at "
            f"https://github.com/reflex-dev/reflex/issues:\n{detail}"
        ),
    )
    return None


def _warn_untyped(paths: Iterable[Path | str], reason: str) -> None:
    """Warn that the types of JavaScript modules could not be read, and why.

    Args:
        paths: The modules.
        reason: Why, and the fix.
    """
    console.warn(
        "Reflex could not read the argument types of the JavaScript modules "
        f"{', '.join(map(str, paths))}; the app still runs. Their type stubs are "
        "left as they are, and a module without one gets a stub that accepts any "
        f"arguments, until a compile reads them. {reason}"
    )


def _remove_orphan_stubs(imported: Set[str], recorded: Iterable[str]) -> None:
    """Remove the stubs Reflex wrote for modules the app no longer imports.

    That is the stub of each module the record lists that the app no longer
    imports and, in the directories of the modules it imports or the record
    lists, each stub whose header names a module that no longer exists, as
    one deleted after the record was. Only the directories of those modules
    are looked in. A stub of a module the app imports is kept, as is one that
    has no header of Reflex's, such as one written by hand.

    Args:
        imported: The modules the app imports.
        recorded: The modules the record lists.
    """
    recorded = set(recorded)
    dropped = {Path(module).with_suffix(".pyi") for module in recorded - imported}
    stubs = dropped | {
        stub
        for directory in {Path(module).parent for module in imported | recorded}
        for stub in directory.glob("*.pyi")
    }
    for stub in stubs - {Path(module).with_suffix(".pyi") for module in imported}:
        header = _read_header(stub)
        if stub in dropped:
            orphan = _is_generated(header)
        else:
            module = _header_module(header)
            orphan = module is not None and not stub.with_name(module).exists()
        if not orphan:
            continue
        try:
            stub.unlink()
        except OSError as error:
            console.warn(
                f"Reflex could not remove the type stub {stub}, which it wrote for "
                "a JavaScript module the app no longer imports: "
                f"{error.strerror}. Delete the file."
            )


def _write_stub(module: Path, code: str) -> bool:
    """Write the type stub of a module, or warn that it cannot be written.

    A stub that already has that code is left as it is.

    Args:
        module: The module.
        code: Its stub.

    Returns:
        Whether the stub has that code now.
    """
    stub = module.with_suffix(".pyi")
    try:
        write_file(stub, code, atomic=True)
    except OSError as error:
        reason = error.strerror
        fix = f"Make {module.parent} writable, and the next compile writes it."
    except UnicodeEncodeError as error:
        reason = error.reason
        fix = "Report the error at https://github.com/reflex-dev/reflex/issues."
    else:
        return True
    console.warn(
        f"Reflex could not write the type stub {stub}: {reason}. Type checkers "
        f"do not see the functions of {module.name} until it is written; the "
        f"app still runs. {fix}"
    )
    return False


class _StubRecord(TypedDict):
    """What the type stub of a module was made from, and what was written."""

    # The digest of the module's files, the files its types were read from and
    # the code that makes stubs.
    digest: str
    # The files its types were read from.
    files: list[str]
    # The digest of the stub's text, so that a stub changed since, as by
    # restoring a committed one, is made again.
    stub: str


def _stub_record(exports: _ScriptExports, files: list[str], stub: str) -> _StubRecord:
    """Record what the type stub of a module is made from, and the stub.

    Args:
        exports: What was read of the module.
        files: The files its types were read from.
        stub: The stub's text.

    Returns:
        The record.
    """
    return {
        "digest": _module_digest([*exports["files"], *files]),
        "files": files,
        "stub": hashlib.sha256(stub.encode()).hexdigest()[:16],
    }


def write_script_stubs(modules: Mapping[Path, _ScriptExports]) -> None:
    """Write a type stub next to each JavaScript module the app imports.

    A stub declares the functions the module exports, typed from its
    TypeScript annotations or JSDoc. ``.web/script_stubs.json`` records what
    each stub was made from: the digest of the module's files, the files its
    types were read from and the code that makes stubs, and the digest of the
    stub written. typescript only reads the types of a module whose stub is
    missing, changed since, as by restoring a committed one, or whose digest
    changed, and the stub is only rewritten when its text changes, so a
    committed stub changes with its declarations alone. When the types cannot
    be read, which is warned about, a stub already there is left as it is and
    a missing one takes any arguments; when a stub cannot be written, which is
    warned about, the file is left as it is; either way the next compile reads
    the types again. A stub without Reflex's header, as one written by hand,
    is left alone, and a stub Reflex wrote for a module the app no longer
    imports is removed, as ``_remove_orphan_stubs`` finds them, or warned
    about if it cannot be. Each file is replaced whole: a compile killed while
    writing one leaves the old file and the old record, so the next compile
    reads the types again.

    Args:
        modules: What was read of each module, by the file Python imports, from
            ``compile_script_modules``.
    """
    record_file = get_web_dir() / constants.Dirs.SCRIPT_STUBS
    try:
        text = record_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        if not modules:
            return
        text = "{}"
    # A record of another shape, as another version can leave, reads as empty,
    # as a fresh clone's missing one does: the types are read again, and each
    # stub that comes out the same is left as it is.
    old = _parse_json(text, dict[str, _StubRecord | None]) or {}
    # None for a module whose types the next compile reads again.
    record = {str(path): old.get(str(path)) for path in modules}
    _remove_orphan_stubs(record.keys(), old)

    def current(path: Path) -> bool:
        """Whether a module's stub was made from the module as it is now, and is unchanged.

        Args:
            path: The module.

        Returns:
            Whether its record has the digests of what it is made from now and
            of the stub's text.
        """
        if (made := record[str(path)]) is None:
            return False
        try:
            # Read as text, so line endings written on Windows compare the same.
            stub = path.with_suffix(".pyi").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        return made == _stub_record(modules[path], made["files"], stub)

    # Whether each stale module has a stub.
    stale = {
        path: header is not None
        for path in modules
        if (header := _read_header(path.with_suffix(".pyi"))) is None
        # A stub without Reflex's header is the developer's own.
        or (_is_generated(header) and not current(path))
    }
    # Each module's types are read by the path the compile read it by, the
    # first of its files.
    source = {path: modules[path]["files"][0] for path in stale}
    signatures = (
        _read_script_signatures(list(map(Path, source.values()))) if stale else None
    )
    # The modules the script found no file for, as one deleted meanwhile.
    missing: list[str] = []
    for path, exists in stale.items():
        functions = modules[path]["functions"]
        if signatures is None or source[path] not in signatures["modules"]:
            if signatures is not None:
                missing.append(source[path])
            # The next compile reads its types again. A stub already there
            # keeps the types it has, rather than lose them to a failure that
            # can pass, such as a timeout.
            record[str(path)] = None
            if not exists:
                _write_stub(path, _render_stub(path, functions, {}))
            continue
        stub = _render_stub(path, functions, signatures["modules"][source[path]])
        made = _stub_record(modules[path], signatures["files"][source[path]], stub)
        record[str(path)] = made if _write_stub(path, stub) else None
    if missing:
        _warn_untyped(missing, f"{_SIGNATURES_SCRIPT} found no such files.")
    write_file(record_file, json.dumps(record), atomic=True)


def _restore_bundled_libraries() -> bool:
    """Restore the registry saved by the most recent compile.

    Returns:
        Whether a valid registry was restored.
    """
    path = get_web_dir() / constants.Dirs.BUNDLED_LIBRARIES
    try:
        bundled_libraries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(bundled_libraries, list) or not all(
        isinstance(library, str) for library in bundled_libraries
    ):
        return False
    context = RegistrationContext.ensure_context()
    context.bundled_libraries[:] = list(
        dict.fromkeys([*bundled_libraries, *context.bundled_libraries])
    )
    return True


def _save_bundled_libraries() -> None:
    """Save a registry derived by a backend start so later starts restore it."""
    path = get_web_dir() / constants.Dirs.BUNDLED_LIBRARIES
    # The registry only saves work: when a concurrent reader blocks the
    # replacement (Windows), the next start derives the libraries again.
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        path_ops._write_json_file(
            path, RegistrationContext.ensure_context().bundled_libraries
        )


def _compile_client_storage_field(
    field: Field,
    *,
    check_factory: bool = True,
) -> (
    tuple[
        type[Cookie] | type[LocalStorage] | type[SessionStorage],
        dict[str, Any],
    ]
    | tuple[None, None]
):
    """Compile the given cookie, local_storage or session_storage field.

    Args:
        field: The possible cookie field to compile.
        check_factory: Whether to call a default_factory to reject one that
            produces browser storage. Only the compile needs to check.

    Returns:
        A dictionary of the compiled cookie or None if the field is not cookie-like.
    """
    for field_type in (Cookie, LocalStorage, SessionStorage):
        if isinstance(field.default, field_type):
            cs_obj = field.default
        elif isinstance(field.type_, type) and issubclass(field.type_, field_type):
            if field.default is MISSING:
                _raise_factory_storage(field, field.type_)
            cs_obj = field.type_()
        else:
            continue
        return field_type, cs_obj.options()
    if (
        check_factory
        and not field._backend
        and field.default is MISSING
        and field.default_factory is not None
        and _may_hold_str(field.outer_type_)
    ):
        # A factory that only works at runtime declares no storage.
        try:
            produced = field.default_factory()
        except Exception:
            return None, None
        if isinstance(produced, ClientStorageBase):
            _raise_factory_storage(field, type(produced))
    return None, None


def _may_hold_str(type_: Any) -> bool:
    """Whether a value of the type can be a browser storage value, a str subclass.

    Args:
        type_: The field's annotated type.

    Returns:
        Whether the type accepts a str or a str subclass.
    """
    type_ = types.resolve_type_alias(type_)
    if type_ is Any:
        return True
    if types.is_union(type_):
        return any(_may_hold_str(arg) for arg in get_args(type_))
    if get_origin(type_) is Literal:
        return any(isinstance(arg, str) for arg in get_args(type_))
    return types.safe_issubclass(str, type_) or types.safe_issubclass(type_, str)


def _raise_factory_storage(field: Field, storage_type: type) -> None:
    """Reject a browser storage default produced by a default_factory.

    The storage name and options must be known when the app compiles, so a
    storage var declares them with a storage value as its default.

    Args:
        field: The field with a default_factory.
        storage_type: The browser storage type the field declares or produces.

    Raises:
        VarTypeError: Always.
    """
    owner = field._owner.__name__ if field._owner is not None else ""
    msg = (
        f"Browser storage var '{owner}.{field._name}' cannot use a default_factory."
        " Declare the storage as the default value instead, such as"
        f' `{field._name}: str = rx.{storage_type.__name__}("", name={field._name!r})`.'
    )
    raise VarTypeError(msg)


def _compile_client_storage_recursive(
    state: type[BaseState],
    *,
    check_factories: bool = True,
) -> tuple[
    dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]
]:
    """Compile the client-side storage for the given state recursively.

    Args:
        state: The app state object.
        check_factories: Whether to call the default factories to reject those
            that produce browser storage.

    Returns:
        A tuple of the compiled client-side storage info: (cookies, local_storage, session_storage).
    """
    cookies: dict[str, dict[str, Any]] = {}
    local_storage: dict[str, dict[str, Any]] = {}
    session_storage: dict[str, dict[str, Any]] = {}
    state_name = state.get_full_name()
    for name, field in state.__fields__.items():
        if field._owner is not state:
            # only include vars defined in this state
            continue
        state_key = f"{state_name}.{name}" + FIELD_MARKER
        field_type, options = _compile_client_storage_field(
            field, check_factory=check_factories
        )
        if field_type is None or options is None:
            continue
        if field_type is Cookie:
            cookies[state_key] = options
        elif field_type is LocalStorage:
            local_storage[state_key] = options
        elif field_type is SessionStorage:
            session_storage[state_key] = options
        else:
            continue
    for substate in state.get_substates():
        (
            substate_cookies,
            substate_local_storage,
            substate_session_storage,
        ) = _compile_client_storage_recursive(substate, check_factories=check_factories)
        cookies.update(substate_cookies)
        local_storage.update(substate_local_storage)
        session_storage.update(substate_session_storage)
    return cookies, local_storage, session_storage


def compile_client_storage(
    state: type[BaseState],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Compile the client-side storage for the given state.

    Args:
        state: The app state object.

    Returns:
        A dictionary of the compiled client-side storage info.
    """
    cookies, local_storage, session_storage = _compile_client_storage_recursive(state)
    return {
        constants.COOKIES: cookies,
        constants.LOCAL_STORAGE: local_storage,
        constants.SESSION_STORAGE: session_storage,
    }


def _apply_component_style_for_compile(component: Component) -> Component:
    """Apply the app style to a compiled component tree.

    Args:
        component: The component tree.

    Returns:
        The styled component tree.
    """
    component._add_style_recursive(_app_style())
    return component


def _apply_root_style(component: Component) -> None:
    """Merge app-level style into ``component.style`` without recursing.

    Used for passthrough memo bodies where descendants render (and are styled)
    in the page scope — only the root's style needs merging here.

    Args:
        component: The root component to style in place.
    """
    if type(component)._add_style != Component._add_style:
        msg = "Do not override _add_style directly. Use add_style instead."
        raise UserWarning(msg)
    style = _app_style()
    new_style = component._add_style()
    style_vars = [new_style._var_data]
    component_style = component._get_component_style(style)
    if component_style:
        new_style.update(component_style)
        style_vars.append(component_style._var_data)
    new_style.update(component.style)
    style_vars.append(component.style._var_data)
    new_style._var_data = VarData.merge(*style_vars)
    component.style = new_style


def _app_style() -> ComponentStyle | Style:
    """Return the active app-level component style map, or an empty one.

    Returns:
        The app-level style map.
    """
    app = RegistrationContext.ensure_context()._app
    return app.style if app is not None else {}


def _splice_transparent_root_props(
    rest_name: str | None,
    rendered: dict,
    imports: ParsedImportDict,
    ref_prop: str | None = None,
) -> str:
    """Make a memo wrapper transparent to props its parent injects at runtime.

    The wrapper's rest param collects everything the parent passes but the
    signature does not name, including ``ref`` under React 19 ref-as-prop. The
    root renders ``mergeSlotProps(rest, {...own})``, which applies Radix
    ``Slot`` semantics (own props win, ``on*`` handlers and refs compose,
    ``className`` concatenates, object-valued props deep-merge), so a Slot
    parent cloning the wrapper behaves as if it had cloned the root element.

    Args:
        rest_name: The rest param the definition declares, or ``None`` to
            synthesize one.
        rendered: The root's rendered tag, whose ``props`` are replaced in place.
        imports: The memo module's imports, extended with the helper import.
        ref_prop: The JS prop carrying the root's DOM ref when the root does
            not accept ``ref`` directly (e.g. DebounceInput's ``inputRef``);
            ``mergeSlotProps`` routes an injected ref there.

    Returns:
        The rest param name the wrapper signature must declare.
    """
    if rest_name is None:
        rest_name = "rest"
    ref_prop_arg = f', "{ref_prop}"' if ref_prop is not None else ""
    own_props = ", ".join(rendered["props"])
    rendered["props"] = [
        f"...mergeSlotProps({rest_name}, ({{ {own_props} }}){ref_prop_arg})"
    ]
    # The call is spliced into the rendered props rather than carried by any
    # Var, so its import is merged explicitly.
    imports.setdefault(f"$/{constants.Dirs.STATE_PATH}", []).append(
        ImportVar(tag="mergeSlotProps")
    )
    return rest_name


def compile_experimental_component_memo(
    definition: MemoComponentDefinition,
) -> tuple[dict, ParsedImportDict]:
    """Compile a memo component.

    Args:
        definition: The component memo definition.

    Returns:
        A tuple of the compiled component definition and its imports.
    """
    hole_child = definition.passthrough_hole_child
    if hole_child is not None:
        # Passthrough memo: shallow-copy the root only — ``render.children``
        # still aliases the user-authored descendants so root-level walkers
        # (e.g. ``Form._get_form_refs``) can introspect the real subtree, but
        # we skip the O(n) deepcopy + recursive style pass. Descendants are
        # rendered AND styled in the page scope, not here, so only the root
        # needs app-level style merged.
        render = copy.copy(definition.component)
        _apply_root_style(render)

        analysis = None
        if (key := definition.component.__dict__.get("_memo_analysis_key")) is not None:
            analysis = RegistrationContext.ensure_context()._memo_body_analyses.get(key)
            if analysis is not None and not analysis.can_reuse(render):
                analysis = None
        hooks = _root_only_hooks(render, analysis=analysis)
        custom_code = _root_only_custom_code(render, analysis=analysis)
        if analysis is None:
            dynamic_imports = _root_only_dynamic_imports(render)
        else:
            dynamic_imports = (
                {analysis.dynamic_import} if analysis.dynamic_import else set()
            )
            render._imports_cache = analysis.imports
        # Strings returned by the root's ``add_hooks`` can reference symbols
        # (``refs``, ``EventLoopContext``, etc.) that normally reach this module
        # through descendants' ``_get_hooks_imports`` / ``_get_imports``. JS
        # imports are side-effect-free and dedup cleanly, so pulling the
        # whole subtree's imports here is safe even when some go unused.
        # ``_get_all_imports`` is read-only on the descendants, so the shallow
        # aliasing above is fine.
        all_imports = render._get_all_imports()

        # Swap children for JSX render: the memo body template emits a
        # ``{children}`` hole in place of the real descendants.
        render.children = [hole_child]
        if analysis is None:
            rendered = render.render()
        else:
            rendered = analysis.rendered
            if definition.forward_root_props:
                # Prop forwarding replaces the root props during emission.
                rendered = rendered.copy()
    else:
        render = _apply_component_style_for_compile(copy.deepcopy(definition.component))
        hooks = render._get_all_hooks()
        rendered = render.render()
        custom_code = render._get_all_custom_code()
        dynamic_imports = render._get_all_dynamic_imports()
        all_imports = render._get_all_imports()

    # Each un-mirrored memo lives in ``web/utils/components/<name>.jsx`` and is
    # imported from ``$/utils/components/<name>``. Strip a self-import so a memo
    # body that references its own specifier doesn't recurse.
    self_module = memo_paths.unmirrored_library_specifier(definition.export_name)
    imports: ParsedImportDict = {
        lib: fields for lib, fields in all_imports.items() if lib != self_module
    }

    imports.setdefault("@emotion/react", []).append(ImportVar("jsx"))

    # The wrapper import (``memo`` from React by default) rides on the wrapper
    # var itself, so a custom wrapper brings its own imports and ``None``
    # pulls in nothing.
    wrapper = definition.wrapper
    if definition.is_instance_boundary and (
        f"$/{constants.Dirs.CLIENT_STATE_PATH}" in imports
        or definition.scoped_client_state_names
    ):
        # This memo is a real component instance boundary and its body uses
        # client state, so wrap it in a client state scope: names it declares are
        # owned per instance, and its descendants resolve to the same slots.
        # Gated on actual usage so pages don't pay a provider per memo.
        owns = local_client_state_names(hooks)
        if definition.scoped_client_state_names:
            # The wrappers generated inside the body took their hooks with
            # them, but their names still belong to this scope.
            owns = sorted({*owns, *definition.scoped_client_state_names})
        wrapper = scoped_memo_wrapper(wrapper, owns)
    if wrapper is not None and (wrapper_var_data := wrapper._get_all_var_data()):
        for lib, fields in wrapper_var_data.imports:
            imports.setdefault(lib, []).extend(fields)

    rest_param = next(
        (p for p in definition.params if p.kind is MemoParamKind.REST), None
    )
    rest_name = rest_param.placeholder_name if rest_param is not None else None
    if definition.forward_root_props:
        rest_name = _splice_transparent_root_props(
            rest_name, rendered, imports, definition.root_ref_prop
        )

    signature_fields = [
        field
        for param in definition.params
        if (field := param.signature_field()) is not None
    ]

    if any(p.kind is MemoParamKind.CHILDREN for p in definition.params):
        signature_fields.insert(0, "children")

    return (
        {
            "kind": "component",
            "name": memo_paths.library_and_symbol(
                definition.source_module, definition.export_name
            )[1],
            "display_name": definition.display_name or definition.export_name,
            "signature": DestructuredArg(
                fields=tuple(signature_fields),
                rest=rest_name,
            ).to_javascript(),
            "wrapper": str(wrapper) if wrapper is not None else None,
            "pure_wrapper": wrapper is not None
            and wrapper.equals(DEFAULT_MEMO_WRAPPER),
            "render": rendered,
            "hooks": hooks,
            "custom_code": custom_code,
            "dynamic_imports": dynamic_imports,
        },
        imports,
    )


def _root_only_hooks(
    component: Component, *, analysis: _MemoBodyAnalysis | None = None
) -> dict[str, VarData | None]:
    """Return hooks contributed by ``component`` itself, not its subtree.

    Used by the passthrough memo compile path where descendants render in the
    page scope — only the wrapper's own hooks (internal + ``add_hooks`` +
    explicit ``_get_hooks``) belong in the memo body.

    Args:
        component: The root component whose own hooks to collect.
        analysis: Previously collected artifacts for an unchanged root.

    Returns:
        The root-level hook map, keyed by hook source string.
    """
    if analysis is None:
        internal = component._get_hooks_internal()
        explicit = component._get_hooks()
        added = component._get_added_hooks()
    else:
        internal = analysis.internal_hooks
        explicit = analysis.hook
        added = analysis.added_hooks
    code: dict[str, VarData | None] = dict(internal)
    if explicit is not None:
        code[explicit] = None
    code.update(added)
    return code


def _root_only_custom_code(
    component: Component, *, analysis: _MemoBodyAnalysis | None = None
) -> dict[str, None]:
    """Return custom code contributed by ``component`` itself, not its subtree.

    Args:
        component: The root component whose own custom code to collect.
        analysis: Previously collected artifacts for an unchanged root.

    Returns:
        The root-level custom code snippets.
    """
    code: dict[str, None] = {}
    if analysis is None:
        own = component._get_custom_code()
        additions = (
            clz.add_custom_code(component)
            for clz in component._iter_parent_classes_with_method("add_custom_code")
        )
    else:
        own = analysis.custom_code
        additions = analysis.added_custom_code
    if own is not None:
        code[own] = None
    for items in additions:
        for item in items:
            code[item] = None
    return code


def _root_only_dynamic_imports(component: Component) -> set[str]:
    """Return dynamic imports contributed by ``component`` itself.

    Args:
        component: The root component whose own dynamic imports to collect.

    Returns:
        The root-level dynamic imports.
    """
    own = component._get_dynamic_imports()
    return {own} if own else set()


def compile_experimental_function_memo(
    definition: MemoFunctionDefinition,
) -> tuple[dict, ParsedImportDict]:
    """Compile a memo function.

    Args:
        definition: The function memo definition.

    Returns:
        A tuple of the compiled function definition and its imports.
    """
    imports: ParsedImportDict = {}
    # Reading ``.function`` evaluates a deferred function-memo body on first use.
    function = definition.function
    if var_data := function._get_all_var_data():
        # Un-mirrored per-file memo modules live at ``$/utils/components/<name>``;
        # strip only a self-import to this function memo's own module.
        self_module = memo_paths.unmirrored_library_specifier(definition.python_name)
        imports = {
            lib: list(fields)
            for lib, fields in dict(var_data.imports).items()
            if lib != self_module
        }

    return (
        {
            "kind": "function",
            "name": memo_paths.library_and_symbol(
                definition.source_module, definition.python_name
            )[1],
            "function": str(function),
        },
        imports,
    )


def _literalize_static_ids(component: BaseComponent) -> None:
    """Replace static component IDs with literal variables, recursively.

    Args:
        component: The component or nested component to update in place.
    """
    if not isinstance(component, Component):
        return
    if component.id is not None and not isinstance(component.id, Var):
        component.id = Var.create(component.id)
    for child in component.children:
        _literalize_static_ids(child)
    for child in component._get_components_in_props():
        _literalize_static_ids(child)


def _without_static_id_refs(component: Component) -> Component:
    """Copy a head component so its static IDs do not generate refs.

    Document roots cannot contain hooks, but a static component ID normally
    creates a ``useRef`` hook. Preserve the ID as an HTML attribute while making
    it a literal variable so it does not create a ref in the document root.

    Args:
        component: The head component to copy.

    Returns:
        A copied component with static IDs represented as literal variables.
    """
    if not component._get_all_refs():
        return component
    component = copy.deepcopy(component)
    _literalize_static_ids(component)
    return component


def create_document_root(
    head_components: Sequence[Component] | None = None,
    html_lang: str | None = None,
    html_custom_attrs: dict[str, Var | Any] | None = None,
    default_color_mode: str = "system",
) -> Component:
    """Create the document root.

    Args:
        head_components: The components to add to the head.
        html_lang: The language of the document, will be added to the html root element.
        html_custom_attrs: custom attributes added to the html root element.
        default_color_mode: The color mode applied before hydration when no theme
            is saved in the browser.

    Returns:
        The document root.
    """
    from reflex.utils.misc import preload_color_theme

    existing_meta_types = set()

    for component in head_components or []:
        if isinstance(component, Meta):
            if component.char_set is not None:  # pyright: ignore[reportAttributeAccessIssue]
                existing_meta_types.add("char_set")
            if (
                (name := component.name) is not None  # pyright: ignore[reportAttributeAccessIssue]
                and name.equals(Var.create("viewport"))
            ):
                existing_meta_types.add("viewport")

    global_styles_href = Var(
        "reflexGlobalStyles",
        _var_data=VarData(
            imports={
                "$/styles/__reflex_global_styles.css?url": [
                    ImportVar(tag="reflexGlobalStyles", is_default=True)
                ]
            }
        ),
    )
    # Always include the framework meta and link tags. The preload hint is a
    # production-only optimization: in dev, Vite's css-update swaps the first
    # link matching the stylesheet path, so it must be the stylesheet link.
    always_head_components = [
        ReactMeta.create(),
        *(
            [
                Link.create(
                    rel="preload",
                    custom_attrs={"as": "style"},
                    href=global_styles_href,
                )
            ]
            if is_prod_mode()
            else []
        ),
        Link.create(
            rel="stylesheet",
            type="text/css",
            href=global_styles_href,
        ),
        Links.create(),
    ]
    maybe_head_components = []
    # Only include these if the user has not specified them.
    if "char_set" not in existing_meta_types:
        maybe_head_components.append(Meta.create(char_set="utf-8"))
    if "viewport" not in existing_meta_types:
        maybe_head_components.append(
            Meta.create(name="viewport", content="width=device-width, initial-scale=1")
        )

    # Add theme preload script as the very first component to prevent FOUC
    theme_preload_components = [preload_color_theme(default_color_mode)]

    head_components = [
        *theme_preload_components,
        *(_without_static_id_refs(component) for component in head_components or []),
        *maybe_head_components,
        *always_head_components,
    ]
    html_component = Html.create(
        Head.create(*head_components),
        Body.create(
            Var("children"),
            ScrollRestoration.create(),
            Scripts.create(),
        ),
        lang=html_lang or "en",
        custom_attrs=html_custom_attrs or {},
    )
    hooks = html_component._get_all_hooks()
    if hooks:
        msg = "You cannot use stateful components or hooks in the document root. Check your head components."
        raise ValueError(msg)
    return html_component


def create_theme(style: ComponentStyle) -> dict:
    """Create the base style for the app.

    Args:
        style: The style dict for the app.

    Returns:
        The base style for the app.
    """
    # Get the global style from the style dict.
    style_rules = Style({k: v for k, v in style.items() if isinstance(k, str)})

    root_style = {
        # Root styles.
        ":root": Style({
            f"*{k}": v for k, v in style_rules.items() if k.startswith(":")
        }),
        # Body styles.
        "body": Style(
            {k: v for k, v in style_rules.items() if not k.startswith(":")},
        ),
    }

    # Return the theme.
    return {"styles": {"global": root_style}}


def _format_route_part(part: str) -> str:
    if part.startswith("[") and part.endswith("]"):
        if part.startswith(("[...", "[[...")):
            return "$"
        if part.startswith("[["):
            return "($" + part.removeprefix("[[").removesuffix("]]") + ")"
        # We don't add [] here since we are reusing them from the input
        return "$" + part
    return "[" + part + "]"


def _path_to_file_stem(path: str) -> str:
    if path == "index":
        return "_index"
    path = path if path != "index" else "/"
    name = ".".join([_format_route_part(part) for part in path.split("/")]).lstrip(".")
    return name + "._index" if not name.endswith("$") else name


def get_page_path(path: str) -> str:
    """Get the path of the compiled JS file for the given page.

    Args:
        path: The path of the page.

    Returns:
        The path of the compiled JS file.
    """
    return str(
        get_web_dir()
        / constants.Dirs.PAGES
        / constants.Dirs.ROUTES
        / (_path_to_file_stem(path) + constants.Ext.JSX)
    )


def get_page_import_specifier(path: str) -> str:
    """Get the ``$``-aliased module specifier for the given page.

    Args:
        path: The path of the page.

    Returns:
        The import specifier (e.g. ``"$/pages/routes/users.$id._index"``).
    """
    return (
        f"$/{constants.Dirs.PAGES}/{constants.Dirs.ROUTES}/{_path_to_file_stem(path)}"
    )


def get_theme_path() -> str:
    """Get the path of the base theme style.

    Returns:
        The path of the theme style.
    """
    return str(
        get_web_dir()
        / constants.Dirs.UTILS
        / (constants.PageNames.THEME + constants.Ext.JS)
    )


def get_root_stylesheet_path() -> str:
    """Get the path of the app root file.

    Returns:
        The path of the app root file.
    """
    return str(
        get_web_dir()
        / constants.Dirs.STYLES
        / (constants.PageNames.STYLESHEET_ROOT + constants.Ext.CSS)
    )


def get_context_path() -> str:
    """Get the path of the context / initial state file.

    The module is emitted as ``.jsx`` so the React fast-refresh transform
    registers its provider components; a ``.js`` file without JSX is skipped.

    Returns:
        The path of the context module.
    """
    return str(get_web_dir() / (constants.Dirs.CONTEXTS_PATH + constants.Ext.JSX))


def get_memo_components_dir() -> str:
    """Get the directory that holds un-mirrored per-memo module files.

    Returns:
        The directory used for memos that can't be mirrored to a source module.
        Pages import each wrapper directly from ``$/utils/components/<name>``.
    """
    return str(get_web_dir() / constants.Dirs.COMPONENTS_PATH)


def get_memo_module_path(segments: tuple[str, ...]) -> str:
    """Get the on-disk path for a memo module mirrored from a Python module.

    Args:
        segments: Mirrored path segments produced by
            :func:`reflex_base.utils.memo_paths.module_to_mirrored_segments`.

    Returns:
        The absolute path the compiler should write the combined memo file to.
    """
    return str(memo_paths.mirrored_jsx_path(get_web_dir(), segments))


def add_meta(
    page: Component,
    title: str | Var,
    image: str,
    meta: Sequence[Mapping[str, Any] | Component],
    description: str | Var | None = None,
) -> Component:
    """Add metadata to a page.

    Args:
        page: The component for the page.
        title: The title of the page.
        image: The URL of the page's og:image preview, none if empty.
        meta: The metadata list.
        description: The description of the page.

    Returns:
        The component with the metadata added.
    """
    from reflex.utils.misc import is_page_meta_set

    meta_tags = [
        item if isinstance(item, Component) else Meta.create(**item) for item in meta
    ]

    children: list[Any] = [Title.create(title)]
    if is_page_meta_set(description):
        children.append(Description.create(content=description))
    if is_page_meta_set(image):
        children.append(Image.create(content=image))

    page.children.extend(children)
    page.children.extend(meta_tags)

    return page


def resolve_path_of_web_dir(path: str | Path) -> Path:
    """Get the path under the web directory.

    Args:
        path: The path to get. It can be a relative or absolute path.

    Returns:
        The path under the web directory.
    """
    path = Path(path)
    web_dir = get_web_dir()
    if path.is_relative_to(web_dir):
        return path.absolute()
    return (web_dir / path).absolute()


_MEMO_MANIFEST_FILENAME = ".memo-manifest.json"
_ASSET_MANIFEST_FILENAME = ".asset-manifest.json"


def _read_file_manifest(manifest_path: Path) -> dict[str, str | None]:
    """Read relative file paths owned by the previous compile.

    Args:
        manifest_path: The manifest to read.

    Returns:
        Relative paths and optional fingerprints, or an empty mapping if invalid.
    """
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries: Iterable[tuple[object, object]]
    if isinstance(data, list):
        entries = ((entry, None) for entry in data)
    elif isinstance(data, dict):
        entries = data.items()
    else:
        return {}
    return {
        entry: fingerprint
        for entry, fingerprint in entries
        if isinstance(entry, str)
        and (fingerprint is None or isinstance(fingerprint, str))
        and (path := Path(entry)).parts
        and not path.is_absolute()
        and ".." not in path.parts
    }


def _write_file_manifest(
    manifest_path: Path, relative_paths: list[str] | dict[str, str]
) -> None:
    """Atomically write the new file manifest.

    Args:
        manifest_path: The manifest to write.
        relative_paths: Sorted relative paths or a mapping to their fingerprints.
    """
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=manifest_path.stem + ".", suffix=".json.tmp", dir=manifest_path.parent
    )
    # Close the raw fd immediately and reopen the file by path. Wrapping the
    # fd via os.fdopen() would leak it if the wrap itself raised.
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(relative_paths, fh, sort_keys=True)
        tmp_path.replace(manifest_path)
    except Exception:
        # Best-effort cleanup; manifest write is recoverable on the next run.
        tmp_path.unlink(missing_ok=True)
        raise


def _asset_file_fingerprint(path: Path) -> str:
    """Identify an asset copy by its modification time and size.

    Args:
        path: The file to fingerprint.

    Returns:
        The modification time and size of the file.
    """
    stat_result = path.stat()
    return f"{stat_result.st_mtime_ns}:{stat_result.st_size}"


def _prune_stale_files(
    directory: Path,
    relative_paths: set[str],
    *,
    fingerprints: Mapping[str, str | None] | None = None,
) -> None:
    """Remove owned files and their empty parents within an output directory.

    Args:
        directory: The root containing the owned files.
        relative_paths: Validated relative paths to remove.
        fingerprints: If provided, only remove copies matching their saved fingerprint.
    """
    resolved_directory = directory.resolve()
    for relative in relative_paths:
        target = resolved_directory / relative
        # A replaced parent symlink no longer identifies the owned file.
        if target.parent.resolve() != target.parent:
            continue
        if target.is_file() or target.is_symlink():
            if fingerprints is not None and (
                target.is_symlink()
                or fingerprints[relative] is None
                or _asset_file_fingerprint(target) != fingerprints[relative]
            ):
                continue
            target.unlink()
            parent = target.parent
            while parent != resolved_directory:
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent


def _sync_app_assets() -> None:
    """Copy app assets and remove previously copied files absent from the source.

    Track ownership outside ``public`` so plugin and generated files are kept
    and the manifest itself is never served. Follow source directory symlinks
    just like ``update_directory_tree`` does, and copy shared assets that could
    not be symlinked into the assets directory straight from their source.

    Raises:
        OSError: If the source cannot be scanned or the output cannot be updated.
    """
    assets = Path(constants.Dirs.APP_ASSETS)
    web_dir = get_web_dir()
    public = web_dir / constants.Dirs.PUBLIC
    manifest_path = web_dir / _ASSET_MANIFEST_FILENAME
    previous = _read_file_manifest(manifest_path)
    has_assets = assets.is_dir()
    current: set[str] = set()
    if has_assets:
        scan_errors: list[OSError] = []
        current = {
            path.relative_to(assets).as_posix()
            for directory, _, filenames in os.walk(
                assets, followlinks=True, onerror=scan_errors.append
            )
            for filename in filenames
            if (path := Path(directory) / filename).is_file()
        }
        if scan_errors:
            raise scan_errors[0]
    unlinked = {
        relative: path
        for relative, source in _unlinked_shared_assets.items()
        # An app reloaded in place keeps the records of sources deleted since.
        if (path := Path(source)).is_file()
    }
    current.update(unlinked)
    # Prune before copying to allow a removed file to become a directory.
    _prune_stale_files(public, previous.keys() - current, fingerprints=previous)
    fingerprints = {
        relative: fingerprint
        for relative in current
        if (fingerprint := previous.get(relative)) is not None
    }

    def record_copy(path: Path) -> None:
        """Record the fingerprint only after an asset is actually copied.

        Args:
            path: The destination file that was just copied.
        """
        fingerprints[path.relative_to(public).as_posix()] = _asset_file_fingerprint(
            path
        )

    if has_assets:
        path_ops.update_directory_tree(assets, public, on_copy=record_copy)
    for relative, source in unlinked.items():
        destination = public / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if path_ops.copy_file_if_newer(source, destination):
            record_copy(destination)
    # Adopt old copies from their source, never from skipped plugin output.
    for relative in current - fingerprints.keys():
        fingerprints[relative] = _asset_file_fingerprint(
            unlinked.get(relative) or assets / relative
        )
    if fingerprints != previous:
        _write_file_manifest(manifest_path, fingerprints)


def prune_stale_memo_files(emitted_paths: Iterable[str | Path]) -> None:
    """Delete memo files written previously that this compile no longer emits.

    Only paths that appear in the previous manifest are considered for
    deletion — never a fresh filesystem walk — so files this code did not
    emit are never touched. Empty parent directories created by mirrored
    output are removed up to (but not including) the ``.web`` root.

    Args:
        emitted_paths: Paths the current compile produced for the memo
            pipeline, as built by joining :func:`get_web_dir` (so they share
            its prefix — relative by default, absolute when overridden).
    """
    web_dir = get_web_dir()

    # Emitted paths are built by joining ``web_dir`` (see Args), so each is
    # always under it — no need to guard ``relative_to``.
    emitted_relative = {
        str(Path(path).relative_to(web_dir)).replace(os.sep, "/")
        for path in emitted_paths
    }

    manifest_path = web_dir / _MEMO_MANIFEST_FILENAME
    previous = set(_read_file_manifest(manifest_path))
    _prune_stale_files(web_dir, previous - emitted_relative)
    if emitted_relative != previous:
        _write_file_manifest(manifest_path, sorted(emitted_relative))


def empty_dir(path: str | Path, keep_files: list[str] | None = None):
    """Remove all files and folders in a directory except for the keep_files.

    Args:
        path: The path to the directory that will be emptied
        keep_files: List of filenames or foldernames that will not be deleted.
    """
    path = Path(path)

    # If the directory does not exist, return.
    if not path.exists():
        return

    # Remove all files and folders in the directory.
    keep_files = keep_files or []
    for element in path.iterdir():
        if element.name not in keep_files:
            path_ops.rm(element)


def is_valid_url(url: str) -> bool:
    """Check if a url is valid.

    Args:
        url: The Url to check.

    Returns:
        Whether url is valid.
    """
    result = urlparse(url)
    return all([result.scheme, result.netloc])
