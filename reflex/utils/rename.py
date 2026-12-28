"""This module provides utilities for renaming directories and files in a Reflex app."""

import ast
import logging
import os
import re
import sys
import tokenize
from collections.abc import Collection, Iterator
from pathlib import Path

from reflex_base import constants
from reflex_base.config import Config, get_config
from reflex_base.utils import console, log
from rich.markup import escape

from reflex.utils.misc import get_module_path

logger = logging.getLogger(__name__)

_CONFIG_DIR_FIELDS = ("assets_dir", "lockfile_dir")


def rename_path_up_tree(full_path: str | Path, old_name: str, new_name: str) -> Path:
    """Rename all instances of `old_name` in the path (file and directories) to `new_name`.
    The renaming stops when we reach the directory containing `rxconfig.py`.

    Args:
        full_path: The full path to start renaming from.
        old_name: The name to be replaced.
        new_name: The replacement name.

    Returns:
         The updated path after renaming.
    """
    current_path = Path(full_path)
    new_path = None

    while True:
        directory, base = current_path.parent, current_path.name
        # Stop renaming when we reach the root dir (which contains rxconfig.py)
        if current_path.is_dir() and (current_path / "rxconfig.py").exists():
            new_path = current_path
            break

        if old_name == base.removesuffix(constants.Ext.PY):
            new_base = base.replace(old_name, new_name)
            new_path = directory / new_base
            current_path.rename(new_path)
            logger.debug(f"Renamed {current_path} -> {new_path}")
            current_path = new_path
        else:
            new_path = current_path

        # Move up the directory tree
        current_path = directory

    return new_path


def rename_app(new_app_name: str, loglevel: constants.LogLevel):
    """Rename the app directory.

    Args:
        new_app_name: The new name for the app.
        loglevel: The log level to use.

    Raises:
        SystemExit: If the command is not ran in the root dir or the app module cannot be imported.
    """
    # Set the log level.
    console.set_log_level(loglevel)

    if not constants.Config.FILE.exists():
        logger.error(
            "No rxconfig.py found. Make sure you are in the root directory of your app."
        )
        raise SystemExit(1)

    sys.path.insert(0, str(Path.cwd()))

    config = get_config()
    module_path = get_module_path(config.module)
    if module_path is None:
        logger.error(f"Could not find module {config.module}.")
        raise SystemExit(1)

    logger.info(f"Renaming app directory to {new_app_name}.")
    moved_dirs = _config_dirs_moved_by_rename(config, module_path, new_app_name)
    process_directory(
        Path.cwd(),
        config.app_name,
        new_app_name,
        exclude_dirs=[constants.Dirs.WEB, config.assets_dir],
        main_module=tuple(config.module.split(".")),
    )

    rename_path_up_tree(module_path, config.app_name, new_app_name)
    _update_moved_config_dirs(moved_dirs)

    logger.log(
        log.SUCCESS,
        f"App directory renamed to [bold]{escape(new_app_name)}[/bold].",
        extra={"rich": True},
    )


_Renames = dict[tuple[str, ...], tuple[str, ...]]
# A fenced Python code block in a Markdown file.
_PYTHON_BLOCK = re.compile(
    r"(?P<open>^```[ \t]*py(?:thon)?\b[^\n]*\n)(?P<code>.*?)(?P<close>^```)",
    re.MULTILINE | re.DOTALL,
)


def _renamed(path: tuple[str, ...], renames: _Renames) -> tuple[str, ...]:
    """Get the path of a module after the rename.

    Args:
        path: The parts of the module's path.
        renames: The renamed module paths, each mapped to its path after the rename.

    Returns:
        The path after the rename, or the same path if it is not renamed.
    """
    for old in sorted(renames, key=len, reverse=True):
        if path[: len(old)] == old:
            return renames[old] + path[len(old) :]
    return path


def _offset(content: str, lines: list[int], lineno: int, col: int) -> int:
    """Get the offset in a source of a position the parser reported.

    Args:
        content: The source.
        lines: The offset where each line of the source starts.
        lineno: The line number, counted from 1.
        col: The column, which counts UTF-8 bytes rather than characters.

    Returns:
        The offset of the position in the source.
    """
    line = lines[lineno - 1]
    return line + len(content[line : line + col].encode()[:col].decode())


def _import_edits(
    content: str,
    lines: list[int],
    node: ast.Import | ast.ImportFrom,
    package: tuple[str, ...],
    renames: _Renames,
) -> Iterator[tuple[int, str, str]]:
    """Get the replacements that point an import statement at the renamed modules.

    Args:
        content: The source of the file.
        lines: The offset where each line of the source starts.
        node: The import statement.
        package: The path parts of the package holding the file, from the app root.
        renames: The renamed module paths, each mapped to its path after the rename.

    Yields:
        The start of each name to replace, the name, and the text to put there.
    """
    if isinstance(node, ast.Import):
        for alias in node.names:
            new = ".".join(_renamed(tuple(alias.name.split(".")), renames))
            if new != alias.name:
                start = _offset(content, lines, alias.lineno, alias.col_offset)
                yield start, alias.name, new
        return

    if node.level > len(package) + 1:
        return
    base = package[: len(package) + 1 - node.level] if node.level else ()
    path = base + (tuple(node.module.split(".")) if node.module else ())
    if node.module:
        # Renaming keeps each path the same length, so the dots stay valid.
        new = ".".join(_renamed(path, renames)[len(base) :])
        if new != node.module:
            start = _offset(content, lines, node.lineno, node.col_offset) + len("from")
            first = node.names[0]
            # Between `from` and the module are only spaces, dots and backslashes.
            gap = content[
                start : _offset(content, lines, first.lineno, first.col_offset)
            ]
            yield start + len(gap) - len(gap.lstrip(" \t\r\n\f\\.")), node.module, new
    for alias in node.names:
        new = _renamed((*path, alias.name), renames)[-1]
        if new != alias.name:
            start = _offset(content, lines, alias.lineno, alias.col_offset)
            # The uses of the name in the file keep their old name.
            alias_suffix = "" if alias.asname else f" as {alias.name}"
            yield start, alias.name, new + alias_suffix


def _rename_main_module_imports(
    content: str, package: tuple[str, ...], renames: _Renames
) -> str:
    """Point the imports of the app module in a Python file at its new path.

    Absolute imports and imports relative to the file's package are renamed,
    including imports of the module's submodules when it is a package and
    imports of the module by name from its parent package. Text in strings and
    comments is left alone, and so is a file that does not parse.

    Args:
        content: The source of the file.
        package: The path parts of the package holding the file, from the app root.
        renames: The renamed module paths, each mapped to its path after the rename.

    Returns:
        The source with the imports of the app module renamed.
    """
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return content
    lines = [0, *(match.end() for match in re.finditer(r"\r\n?|\n", content))]
    edits = sorted(
        edit
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for edit in _import_edits(content, lines, node, package, renames)
    )
    for start, old, new in reversed(edits):
        # A name written with spaces around its dots is left as it is.
        if content.startswith(old, start):
            content = content[:start] + new + content[start + len(old) :]
    return content


def rename_imports_and_app_name(
    file_path: str | Path,
    old_name: str,
    new_name: str,
    package: tuple[str, ...] = (),
    main_module: tuple[str, ...] = (),
):
    """Rename imports the file using string replacement as well as app_name in rxconfig.py.

    Args:
        file_path: The file to process.
        old_name: The old name to replace.
        new_name: The new name to use.
        package: The path parts of the package holding the file, from the app root.
        main_module: The parts of the app module's import path, which is renamed
            along with its file and directories.
    """
    file_path = Path(file_path)
    content, encoding = _read_source(file_path)

    if old_name in main_module:
        new_main_module = tuple(
            new_name if part == old_name else part for part in main_module
        )
        # The module's file and the directories named old_name above it are renamed.
        renames = {
            main_module[: i + 1]: new_main_module[: i + 1]
            for i, part in enumerate(main_module)
            if part == old_name
        }
        # Parsing is slow, so only a file that names the module is parsed.
        if re.search(rf"\b{re.escape(old_name)}\b", content):
            if file_path.suffix == constants.Ext.PY:
                content = _rename_main_module_imports(content, package, renames)
            else:
                # Markdown holds its Python samples in fenced code blocks.
                content = _PYTHON_BLOCK.sub(
                    lambda block: (
                        block["open"]
                        + _rename_main_module_imports(block["code"], package, renames)
                        + block["close"]
                    ),
                    content,
                )
        content = re.sub(
            rf"""(\bapp_module_import\s*=\s*["']){re.escape(".".join(main_module))}(["'])""",
            rf"\g<1>{'.'.join(new_main_module)}\g<2>",
            content,
        )

    # Replace `from old_name.` or `from old_name` with `from new_name`
    content = re.sub(
        rf"\bfrom {re.escape(old_name)}(\b|\.|\s)",
        lambda match: f"from {new_name}{match.group(1)}",
        content,
    )

    # Replace `import old_name` with `import new_name`, unless the step above already
    # did. That one leaves `from .pages import old_name` alone.
    if main_module[:1] != (old_name,):
        content = re.sub(
            rf"\bimport {re.escape(old_name)}\b",
            f"import {new_name}",
            content,
        )

    # Replace `app_name="old_name"` in rx.Config
    content = re.sub(
        rf'\bapp_name\s*=\s*["\']{re.escape(old_name)}["\']',
        f'app_name="{new_name}"',
        content,
    )

    # Replace positional argument `"old_name"` in rx.Config
    content = re.sub(
        rf'\brx\.Config\(\s*["\']{re.escape(old_name)}["\']',
        f'rx.Config("{new_name}"',
        content,
    )

    file_path.write_text(content, encoding=encoding, newline="")


def _config_dirs_moved_by_rename(
    config: Config, module_path: Path, new_app_name: str
) -> dict[str, tuple[Path, Path]]:
    """Find the configured directories inside the app directories a rename moves.

    Args:
        config: The app config.
        module_path: The path of the app module.
        new_app_name: The new name for the app.

    Returns:
        The old and new path, relative to the app root, of each moved directory by config field.
    """
    root = Path.cwd()
    if not module_path.is_relative_to(root):
        return {}
    module_dir_parts = module_path.parent.relative_to(root).parts
    moved = {}
    for field in _CONFIG_DIR_FIELDS:
        configured = root / getattr(config, field)
        if not configured.is_relative_to(root):
            continue
        old = configured.relative_to(root)
        new_parts = list(old.parts)
        for i, (part, module_dir_part) in enumerate(
            zip(old.parts, module_dir_parts, strict=False)
        ):
            if part != module_dir_part:
                break
            if part == config.app_name:
                new_parts[i] = new_app_name
        new = Path(*new_parts)
        if new != old:
            moved[field] = (old, new)
    return moved


def _update_moved_config_dirs(moved_dirs: dict[str, tuple[Path, Path]]):
    """Point configured directories that moved with the app at their new location.

    Only a string literal passed as the setting to ``Config()`` in rxconfig.py, bare or
    in ``Path()``, is rewritten; any other source is left to the user.

    Args:
        moved_dirs: The old and new path of each moved directory by config field.
    """
    if not moved_dirs:
        return
    config_file = constants.Config.FILE
    content, encoding = _read_source(config_file)
    # ast positions count lines like this and columns in UTF-8 bytes.
    lines = re.findall(r".*?(?:\r\n|\r|\n)|.+\Z", content, flags=re.DOTALL)
    updated = set()
    for field, value, literal in sorted(
        _config_dir_literals(content, moved_dirs),
        key=lambda item: (item[2].lineno, item[2].col_offset),
        reverse=True,
    ):
        old, new = moved_dirs[field]
        root = Path.cwd() if Path(value).is_absolute() else Path()
        if Path(value) != root / old or literal.end_lineno != literal.lineno:
            continue
        line = lines[literal.lineno - 1].encode()
        segment = line[literal.col_offset : literal.end_col_offset].decode()
        if value not in segment:
            continue
        segment = segment.replace(value, (root / new).as_posix(), 1)
        lines[literal.lineno - 1] = (
            line[: literal.col_offset]
            + segment.encode()
            + line[literal.end_col_offset :]
        ).decode()
        updated.add(field)
    for field, (old, new) in moved_dirs.items():
        if field not in updated:
            logger.warning(
                f"{field} {old.as_posix()} moved to {new.as_posix()} with the app "
                "directory. Update it in your config."
            )
    config_file.write_text("".join(lines), encoding=encoding, newline="")


def _config_dir_literals(
    source: str, fields: Collection[str]
) -> list[tuple[str, str, ast.Constant]]:
    """Find the string literals passed to ``Config()`` as the given settings, bare or in ``Path()``.

    Args:
        source: The config source.
        fields: The names of the settings.

    Returns:
        The setting, its value and its literal, for each one found.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    literals: list[tuple[str, str, ast.Constant]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _called_name(node) == "Config"):
            continue
        for keyword in node.keywords:
            value = keyword.value
            if (
                isinstance(value, ast.Call)
                and _called_name(value) == "Path"
                and len(value.args) == 1
                and not value.keywords
            ):
                value = value.args[0]
            if (
                keyword.arg is not None
                and keyword.arg in fields
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            ):
                literals.append((keyword.arg, value.value, value))
    return literals


def _called_name(call: ast.Call) -> str | None:
    """Get the name a call is made through, ``Config`` for both ``Config()`` and ``rx.Config()``.

    Args:
        call: The call.

    Returns:
        The name, or None if the callee is not a plain name or attribute.
    """
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _read_source(file_path: Path) -> tuple[str, str]:
    """Read a file in its declared encoding, keeping its line endings.

    Args:
        file_path: The file to read.

    Returns:
        The content and the encoding of the file.
    """
    if file_path.suffix == constants.Ext.PY:
        with file_path.open("rb") as source:
            encoding = tokenize.detect_encoding(source.readline)[0]
    else:
        encoding = "utf-8"
    with file_path.open("r", encoding=encoding, newline="") as source:
        return source.read(), encoding


def _source_files(directory: Path, extensions: set[str]) -> Iterator[Path]:
    """Find the files to rename imports in, skipping virtual environments.

    Args:
        directory: The root directory to search.
        extensions: The file extensions to include, without the dot.

    Yields:
        Each file under the directory with one of the extensions.
    """
    for root, dirs, names in os.walk(directory):
        root_path = Path(root)
        dirs[:] = [d for d in dirs if not (root_path / d / "pyvenv.cfg").exists()]
        for name in names:
            path = root_path / name
            if path.suffix.lstrip(".") in extensions and path.is_file():
                yield path


def process_directory(
    directory: str | Path,
    old_name: str,
    new_name: str,
    exclude_dirs: list | None = None,
    extensions: list | None = None,
    main_module: tuple[str, ...] = (),
):
    """Process files with specified extensions in a directory, excluding specified directories.

    Args:
        directory: The root directory to process.
        old_name: The old name to replace.
        new_name: The new name to use.
        exclude_dirs: List of directory names to exclude. Defaults to None.
        extensions: List of file extensions to process.
        main_module: The parts of the app module's import path, which is renamed
            along with its file and directories.
    """
    exclude_dirs = exclude_dirs or []
    extensions = extensions or [
        constants.Ext.PY,
        constants.Ext.MD,
    ]  # include .md files, typically used in reflex-web.
    extensions_set = {ext.lstrip(".") for ext in extensions}
    directory = Path(directory)

    root_exclude_dirs = {
        (directory / exclude_dir).resolve() for exclude_dir in exclude_dirs
    }

    for path in _source_files(directory, extensions_set):
        file_path = path.resolve()
        if not any(
            file_path.is_relative_to(exclude_dir) for exclude_dir in root_exclude_dirs
        ):
            rename_imports_and_app_name(
                file_path,
                old_name,
                new_name,
                # Taken before resolving, so a link to a file outside the app is fine.
                package=path.parent.relative_to(directory).parts,
                main_module=main_module,
            )
