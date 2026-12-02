"""This module provides utilities for renaming directories and files in a Reflex app."""

import ast
import logging
import re
import sys
import tokenize
from functools import partial
from pathlib import Path

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.utils import console, log
from rich.markup import escape

from reflex.utils.misc import get_module_path

logger = logging.getLogger(__name__)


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
    process_directory(
        Path.cwd(),
        config.app_name,
        new_app_name,
        exclude_dirs=[constants.Dirs.WEB, constants.Dirs.APP_ASSETS],
        main_module=tuple(config.module.split(".")),
    )

    rename_path_up_tree(module_path, config.app_name, new_app_name)

    logger.log(
        log.SUCCESS,
        f"App directory renamed to [bold]{escape(new_app_name)}[/bold].",
        extra={"rich": True},
    )


_DOTTED_NAME = r"\w+(?:\.\w+)*"
# Whitespace inside a statement, including lines continued with a backslash.
_GAP = r"(?:[ \t]|\\\r?\n)"
_IMPORT_ITEM = rf"{_DOTTED_NAME}(?:{_GAP}+as{_GAP}+\w+)?"
# Only a `from` import can have its names in parentheses.
_IMPORT_STATEMENT = re.compile(
    rf"(?<![\w.])(?:from(?:{_GAP}++|(?=\.))(?P<dots>\.*)(?:(?P<module>{_DOTTED_NAME}){_GAP}+|{_GAP}*))?"
    rf"import(?:{_GAP}+|(?=[(*]))"
    rf"(?P<names>(?(dots)\((?:[^)#]|#[^\n]*+)*+\)|(?!))|\*|{_IMPORT_ITEM}(?:{_GAP}*,{_GAP}*{_IMPORT_ITEM})*)"
)
# Inside parentheses, an alias can be on another line, after a comment.
_ALIAS_GAP = r"(?:\s|\\\r?\n|#[^\n]*+\n)++"
_IMPORTED_NAME = re.compile(
    rf"#[^\n]*|(?P<name>{_DOTTED_NAME})(?P<alias>{_ALIAS_GAP}as{_ALIAS_GAP}\w+)?"
)


def _import_starts(content: str) -> set[int]:
    """Get the offsets where the import statements of a Python source start.

    Args:
        content: The source of the file.

    Returns:
        The offset of the `import` or `from` that begins each import statement,
        or none if the source does not parse.
    """
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return set()
    lines = [0, *(match.end() for match in re.finditer(r"\r\n?|\n", content))]
    starts = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            line = lines[node.lineno - 1]
            # The column counts UTF-8 bytes, not characters.
            prefix = content[line : line + node.col_offset].encode()
            starts.add(line + len(prefix[: node.col_offset].decode()))
    return starts


def _renamed(
    path: tuple[str, ...], renames: dict[tuple[str, ...], tuple[str, ...]]
) -> tuple[str, ...]:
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


def _rename_module(
    name: re.Match[str], renames: dict[tuple[str, ...], tuple[str, ...]]
) -> str:
    """Rename a name in `import a.b as c, d`, an absolute module path.

    Args:
        name: The match of the name and its alias, or of a comment.
        renames: The renamed module paths, each mapped to its path after the rename.

    Returns:
        The renamed name and its alias.
    """
    if not name.group("name"):
        return name.group()
    path = _renamed(tuple(name.group("name").split(".")), renames)
    return ".".join(path) + (name.group("alias") or "")


def _rename_name(
    name: re.Match[str],
    path: tuple[str, ...],
    renames: dict[tuple[str, ...], tuple[str, ...]],
) -> str:
    """Rename y in `from x import y` when it is a renamed module of x.

    Args:
        name: The match of the name and its alias, or of a comment.
        path: The parts of the path of x.
        renames: The renamed module paths, each mapped to its path after the rename.

    Returns:
        The renamed name and its alias. A name without an alias keeps its old
        name as the alias, since the uses of it are not renamed.
    """
    if not name.group("name") or "." in name.group("name"):
        return name.group()
    old_name, alias = name.group("name", "alias")
    new_name = _renamed((*path, old_name), renames)[-1]
    if alias is None and new_name != old_name:
        alias = f" as {old_name}"
    return new_name + (alias or "")


def _rename_statement(
    statement: re.Match[str],
    package: tuple[str, ...],
    renames: dict[tuple[str, ...], tuple[str, ...]],
    starts: set[int] | None,
) -> str:
    """Point an import statement's imports of the app module at its new path.

    Absolute imports and imports relative to the file's package are renamed,
    including imports of the module's submodules when it is a package and
    imports of the module by name from its parent package.

    Args:
        statement: The match of the statement.
        package: The path parts of the package holding the file, from the app root.
        renames: The renamed module paths, each mapped to its path after the rename.
        starts: The offsets where the file's import statements start, or None
            to rename every match.

    Returns:
        The statement with its modules renamed.
    """
    start = statement.start()
    text = statement.group()
    if starts is not None and start not in starts:
        return text
    dots, module = statement.group("dots", "module")
    names_start = statement.start("names") - start

    if dots is None:
        return text[:names_start] + _IMPORTED_NAME.sub(
            partial(_rename_module, renames=renames), statement.group("names")
        )

    if len(dots) > len(package) + 1:
        return text
    base = package[: len(package) + 1 - len(dots)] if dots else ()
    path = base + (tuple(module.split(".")) if module else ())
    names = _IMPORTED_NAME.sub(
        partial(_rename_name, path=path, renames=renames), statement.group("names")
    )
    if module is None:
        return text[:names_start] + names
    # Renaming keeps each path the same length, so the dots stay valid.
    new_module = ".".join(_renamed(path, renames)[len(base) :])
    return (
        text[: statement.start("module") - start]
        + new_module
        + text[statement.end("module") - start : names_start]
        + names
    )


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
    if file_path.suffix == constants.Ext.PY:
        with file_path.open("rb") as source:
            encoding = tokenize.detect_encoding(source.readline)[0]
    else:
        encoding = "utf-8"
    with file_path.open("r", encoding=encoding, newline="") as source:
        content = source.read()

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
        rename = partial(_rename_statement, package=package, renames=renames)
        renamed = _IMPORT_STATEMENT.sub(partial(rename, starts=None), content)
        # In Python, only real imports are renamed, not text in strings or comments.
        # Parsing is slow, so only a file with something to rename is parsed.
        if renamed != content and file_path.suffix == constants.Ext.PY:
            starts = _import_starts(content)
            renamed = _IMPORT_STATEMENT.sub(partial(rename, starts=starts), content)
        content = renamed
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

    root_exclude_dirs = {directory / exclude_dir for exclude_dir in exclude_dirs}

    files = (
        p
        for p in directory.glob("**/*")
        if p.is_file() and p.suffix.lstrip(".") in extensions_set
    )

    for path in files:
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
