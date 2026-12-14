"""Read JavaScript signatures and update generated Python stubs."""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from collections.abc import Iterable, Mapping, Sequence, Set
from pathlib import Path
from typing import TypedDict

from reflex_base import constants
from reflex_base.constants.base import Javascript
from reflex_base.js.stubs import (
    _SIGNATURES_SCRIPT,
    Signatures,
    _header_module,
    _is_generated,
    _module_digest,
    _render_stub,
)

from reflex.compiler import utils

logger = logging.getLogger(__name__)
_SIGNATURES_TIMEOUT = 120


def _read_header(stub: Path) -> str | None:
    """Read the first line of a stub.

    A stub that cannot be read is warned about, and read as an empty line, so
    that it is left alone as one written by hand is. Reflex writes its stubs in
    UTF-8, so a line in another encoding is not its header.

    Args:
        stub: The stub.

    Returns:
        The line, or None if there is no such file.
    """
    try:
        with stub.open("rb") as file:
            return file.readline().decode(errors="replace").rstrip("\r\n")
    except FileNotFoundError:
        return None
    except OSError as error:
        logger.warning(
            f"Reflex could not read the type stub {stub}: {error.strerror}. It "
            "leaves the file as it is, as it does a stub written by hand. Make "
            "the file readable, or delete it so that the next compile writes it."
        )
        return ""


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
        process = utils._run_web_script(_SIGNATURES_SCRIPT, paths, _SIGNATURES_TIMEOUT)
    except subprocess.TimeoutExpired as error:
        detail = str(error)
    else:
        if process.returncode:
            detail = process.stderr.strip()
        elif (signatures := utils._parse_json(process.stdout, Signatures)) is not None:
            return signatures
        else:
            detail = None
    _warn_untyped(
        paths,
        utils._unreadable_output(_SIGNATURES_SCRIPT)
        if detail is None
        else (
            f"{_SIGNATURES_SCRIPT} failed. If this repeats, delete "
            f"{utils.get_web_dir() / Javascript.NODE_MODULES} so that the next run reinstalls "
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
    logger.warning(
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
        module = _header_module(_read_header(stub))
        if not module or Path(module).name != module or Path(module).stem != stub.stem:
            continue
        if stub not in dropped and stub.with_name(module).exists():
            continue
        try:
            stub.unlink()
        except OSError as error:
            logger.warning(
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
        utils.write_file(stub, code, atomic=True)
    except OSError as error:
        reason = error.strerror
        fix = f"Make {module.parent} writable, and the next compile writes it."
    except UnicodeEncodeError as error:
        reason = error.reason
        fix = "Report the error at https://github.com/reflex-dev/reflex/issues."
    else:
        return True
    logger.warning(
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


def _stub_record(
    exports: utils._ScriptExports, files: list[str], stub: str
) -> _StubRecord:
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


def _current(
    path: Path, exports: utils._ScriptExports, made: _StubRecord | None
) -> bool:
    """Check whether the stub and all its inputs match the last compile.

    Args:
        path: The imported module.
        exports: The exports and dependencies found by the bundler.
        made: The previous record, if available.

    Returns:
        Whether the stub can be reused.
    """
    if made is None:
        return False
    try:
        stub = path.with_suffix(".pyi").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return made == _stub_record(exports, made["files"], stub)


def write_script_stubs(modules: Mapping[Path, utils._ScriptExports]) -> None:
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
    record_file = utils.get_web_dir() / constants.Dirs.SCRIPT_STUBS
    try:
        text = record_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        if not modules:
            return
        text = "{}"
    except UnicodeDecodeError:
        text = "{}"
    # A record of another shape, as another version can leave, or one that is
    # not UTF-8 reads as empty, as a fresh clone's missing one does: the types
    # are read again, and each stub that comes out the same is left as it is.
    old = utils._parse_json(text, dict[str, _StubRecord | None]) or {}
    # None for a module whose types the next compile reads again.
    record = {str(path): old.get(str(path)) for path in modules}
    _remove_orphan_stubs(record.keys(), old)

    # Whether each stale module has a stub.
    stale = {
        path: header is not None
        for path in modules
        if (header := _read_header(path.with_suffix(".pyi"))) is None
        # A stub without Reflex's header is the developer's own.
        or (
            _is_generated(header)
            and not _current(path, modules[path], record[str(path)])
        )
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
    utils.write_file(record_file, json.dumps(record), atomic=True)
