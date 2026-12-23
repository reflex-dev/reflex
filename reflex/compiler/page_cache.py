"""Per-page dependency discovery for the incremental compile cache.

Each page records the first-party Python import closure of its page callable,
files read during page evaluation, component modules in its rendered tree, and
fine-grained state files it references. ``disk_cache`` persists hashes of that
set so only pages whose dependencies changed need to be recompiled.

Reads are tracked through ``open``, ``io.open``, ``Path.open``,
``Path.read_text``/``read_bytes``, ``tokenize.open`` (``linecache`` and
``inspect.getsource``) and ``io.open_code`` (``pkgutil.get_data``), on the
thread that evaluates the page. ``Path.exists`` checks, environment lookups
and directory scans are fingerprinted separately. A page depending on anything else
(a read from a C extension or a worker thread, the clock, a subprocess)
calls :func:`mark_volatile` while it
evaluates, and is then recompiled by every compile.
"""

from __future__ import annotations

import builtins
import contextlib
import dataclasses
import errno
import functools
import glob
import hashlib
import importlib
import importlib.util
import io
import os
import re
import sys
import threading
import time
import tokenize
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextvars import ContextVar
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from typing import TYPE_CHECKING, Any

from reflex_base import constants
from reflex_base.environment import environment

from reflex.compiler import observations
from reflex.compiler.analysis import ModuleAnalysis
from reflex.compiler.manifest import ABSENT_ENTRY, RACY_ENTRY, FileEntry
from reflex.compiler.queries import fingerprint

if TYPE_CHECKING:
    from reflex_base.components.component import BaseComponent
    from reflex_base.plugins import PageContext

#: Metadata used for file fingerprints, parsed sources and watcher snapshots.
StatKey = tuple[int, int, int, int]

#: The dependency a volatile page records (see :func:`mark_volatile`). It has
#: no file-table entry, so the page misses on every compile.
VOLATILE_DEP = "<volatile>"

#: Genuinely-global files: a change here can affect every page's output, so it
#: is a global input rather than part of any single page's dependency set.
#: ``reflex.lock/`` is deliberately absent: its lockfiles are derived from
#: inputs tracked elsewhere (``rxconfig.py`` frontend packages, page imports,
#: the Reflex version) and are rewritten by every install, so treating them as
#: inputs made every reload fall back to a full compile.
_GLOBAL_FILES = (
    "rxconfig.py",
    "uv.lock",
    "pyproject.toml",
    "requirements.txt",
    "package.json",
)

#: Matches a JS state-context identifier in compiled page output.
STATE_CONTEXT_RE = re.compile(r"reflex___state[A-Za-z0-9_]+")


@functools.lru_cache(maxsize=2048)
def _package_digest(path: str, _key: StatKey) -> str:
    """Hash a package record once per file identity and modification.

    Args:
        path: The installed metadata file.
        _key: Its stat key, used to invalidate cached digests.

    Returns:
        The digest of the record contents.
    """
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _package_record(info: str) -> tuple[str, StatKey | None]:
    """Read a wheel record or fall back to the available installation metadata.

    Args:
        info: A distribution's dist-info directory or egg-info path.

    Returns:
        The file digest and, for directories without RECORD, the directory stamp.
    """
    names = (
        ("RECORD", "METADATA")
        if info.endswith(".dist-info")
        else ("RECORD", "PKG-INFO", "")
    )
    for name in names:
        # Avoid allocating a Path for every distribution on each watcher timeout.
        path = os.path.join(info, name) if name else info  # noqa: PTH118
        try:
            stat = os.stat(path)  # noqa: PTH116
            if S_ISREG(stat.st_mode):
                digest = _package_digest(path, _metadata(stat))
                if name in ("METADATA", "PKG-INFO"):
                    return digest, _stat_key(info)
                return digest, None
        except OSError:
            continue
    return "", _stat_key(info)


def installed_packages() -> str:
    """Fingerprint the distributions installed on ``sys.path`` in import order.

    A wheel reinstall can replace RECORD without changing the version.
    For source edits outside the project use REFLEX_HOT_RELOAD_INCLUDE_PATHS.

    Returns:
        A digest of distribution metadata paths and installation records.
    """
    records = []
    with _suspend_tracking():
        for entry in dict.fromkeys(sys.path):
            try:
                with os.scandir(entry or ".") as entries:
                    records.extend(
                        sorted(
                            (item.path, _package_record(item.path))
                            for item in entries
                            if item.name.endswith((".dist-info", ".egg-info"))
                        )
                    )
            except OSError:
                continue
    return fingerprint(records)


def first_party_roots(root: Path | None = None) -> tuple[Path, ...]:
    """The directories whose Python files count as the app's own source.

    The project root plus ``REFLEX_HOT_RELOAD_INCLUDE_PATHS`` (a sibling local
    package the backend reloader also watches). Files under any of these are
    hashed into page dependency sets; everything else is an installed
    dependency whose change flows through the version/epoch instead.

    Args:
        root: Project root. Defaults to cwd.

    Returns:
        The resolved roots, project root first.
    """
    root = (root or Path.cwd()).resolve()
    include = tuple(
        Path(p).resolve() for p in environment.REFLEX_HOT_RELOAD_INCLUDE_PATHS.get()
    )
    return (root, *(p for p in include if p != root))


def _containing_root(path: Path, roots: Iterable[Path]) -> Path | None:
    """Find the root that contains (or is) ``path``.

    Compares path strings: this runs for every import and read under a
    recorder, and ``root in path.parents`` builds a Path per ancestor.

    Args:
        path: Absolute path to test.
        roots: Absolute root paths.

    Returns:
        The first root containing ``path``, or None.
    """
    path_str = str(path)
    for root in roots:
        root_str = str(root)
        if path_str == root_str or path_str.startswith(
            root_str if root_str.endswith(os.sep) else root_str + os.sep
        ):
            return root
    return None


def under_roots(path: Path, roots: Iterable[Path]) -> bool:
    """Whether ``path`` is nested below (or is) one of ``roots``.

    Args:
        path: Absolute path to test.
        roots: Absolute root paths.

    Returns:
        True when some root contains ``path``.
    """
    return _containing_root(path, roots) is not None


class SourceReads(set[str]):
    """File reads plus value fingerprints captured at the point of observation."""

    def __init__(self, *, settings_only: bool = False) -> None:
        """Start a new recording.

        Args:
            settings_only: Limit global recording to compiler settings.
        """
        super().__init__()
        self.settings_only = settings_only
        self.observed: dict[str, str] = {}
        self.enabled_upload = False
        #: Members added to states registered before the page evaluated
        #: (see ``state_cache.members_added``).
        self.added_members: dict[str, list[list[str]]] = {}


def observation(key: str) -> str:
    """Fingerprint an environment lookup or directory enumeration.

    Args:
        key: Input kind and variable name or absolute directory path.

    Returns:
        A digest that distinguishes absence, enumeration order and entry types.
    """
    with _suspend_tracking():
        return observations.current(key)


def _observe(key: str, digest: str) -> list[dict[str, str]]:
    """Retain the earliest direct and shared value of each observed input.

    Args:
        key: Input kind and name.
        digest: Observed value digest, empty while a scan is in progress.

    Returns:
        New observation tables to update when a lazy scan finishes.
    """
    reads = _active_reads.get()
    if reads is None:
        return []
    if reads.settings_only:
        # Shared settings are already global. No need to find the calling
        # module or forward these observations to other pages.
        if key.startswith(("env:", "config:")):
            reads.observed.setdefault(key, digest)
        return []
    targets = []
    if key not in reads.observed:
        reads.observed[key] = digest
        targets.append(reads.observed)
    # Module initialization and cached helpers may run only for the first
    # consumer. Preserve their reads for the whole import closure.
    with _suspend_tracking():
        frame = sys._getframe(1)
        while frame is not None:
            # Framework setup reads configuration and scans its own working
            # directories while importing an app. Those are not page inputs.
            package = frame.f_globals.get("__package__")
            if (
                frame.f_code.co_filename != _THIS_FILE
                and isinstance(package, str)
                and package.partition(".")[0] in {"reflex", "reflex_base"}
            ):
                break
            name = frame.f_code.co_name
            if (
                name == "<module>"
                or hasattr(type(frame.f_globals.get(name)), "cache_info")
            ) and (module := _recordable_module_file(frame.f_code.co_filename)):
                shared = _shared_observations.setdefault(module, {})
                if key not in shared:
                    shared[key] = reads.observed[key]
                    targets.append(shared)
            frame = frame.f_back
    return targets


def observed_inputs(reads: set[str], deps: Iterable[str]) -> dict[str, str]:
    """Combine direct observations with those shared through imported modules.

    Args:
        reads: Page source recorder.
        deps: Complete dependencies, including function slices.

    Returns:
        Input names and their observed digests.
    """
    observed = reads.observed.copy() if isinstance(reads, SourceReads) else {}
    if _shared_observations:
        for dep in deps:
            if shared := _shared_observations.get(dep_file(dep)):
                for key, digest in shared.items():
                    observed.setdefault(key, digest)
    return observed


_active_reads: ContextVar[SourceReads | None] = ContextVar(
    "_active_reads", default=None
)
# The hooks belong to the interpreter, while reads belong to a task. Overlapping
# recorders share one installation and the last one restores the original APIs.
_hook_lock = threading.Lock()
_hook_users = 0
_read_hooks: list[tuple[Any, str, Any, Any]] = []
_recorder_root: Path | None = None
#: The first-party roots of ``_recorder_root``, resolved once per root.
_recorder_roots: tuple[Path, ...] = ()
#: ``time.time_ns()`` when the current compile started importing the app.
#: A dependency modified at or after it is recorded as :data:`RACY_ENTRY`.
_compile_start_ns: int | None = None

#: Path parts that mark a dependency/build location whose files are never a
#: page's own source dependency (a change there flows through the version or
#: the global inputs). Tested against the parts below the first-party root a
#: file is under, so a project living in a directory of such a name is not
#: excluded wholesale; a file outside every root is tested by its full path.
_EXCLUDE_PARTS = frozenset({
    constants.Dirs.WEB,
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".git",
    "site-packages",
    "dist-packages",
})


def _excluded(path: Path, roots: tuple[Path, ...]) -> bool:
    """Whether ``path`` lies in a dependency/build location.

    Args:
        path: Absolute path to test.
        roots: The first-party roots.

    Returns:
        True when a part of the path (below its root, if any) names an
        excluded directory.
    """
    parts = path.parts
    if (root := _containing_root(path, roots)) is not None:
        parts = parts[len(root.parts) :]
    return not _EXCLUDE_PARTS.isdisjoint(parts)


#: Suffixes of content files a page may read from *outside* the project root
#: (e.g. the docs app reads its markdown from a sibling directory). Reads under
#: the project root are tracked regardless of suffix; reads elsewhere only if
#: they look like content, so stdlib/site reads of other types are ignored.
_CONTENT_SUFFIXES = {
    ".md",
    ".mdx",
    ".py",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".txt",
    ".csv",
    ".html",
    ".rst",
}

_PYTHON_PREFIXES = tuple(
    Path(prefix).resolve()
    for prefix in {sys.base_exec_prefix, sys.base_prefix, sys.exec_prefix, sys.prefix}
    if prefix
)
#: Maps a module's raw ``__file__`` value to its recordable resolved path (or
#: None). Cleared by ``enable_read_tracking`` when the recorder root changes.
_module_file_cache: dict[object, str | None] = {}
_app_import_reads: dict[Path, set[str]] = {}

#: Maps a first-party module file to the files code in it read under a
#: recorder, whichever page (or the app import) was running. A read behind a
#: shared cache (``functools.cache``, a module-level loader) happens once per
#: process, for the first caller only, so a page depends on the reads of every
#: module in its import closure, not only on the reads its own evaluation
#: performed. The over-approximation is safe.
_module_reads: dict[str, set[str]] = {}
_shared_observations: dict[str, dict[str, str]] = {}
_THIS_FILE = __file__


def forget_module_reads() -> None:
    """Drop the reads attributed to modules (before first-party code reloads)."""
    _module_reads.clear()
    _shared_observations.clear()


@contextlib.contextmanager
def _suspend_tracking():
    """Ignore read/import hooks caused by dependency bookkeeping.

    Yields:
        None.
    """
    token = _active_reads.set(None)
    try:
        yield
    finally:
        _active_reads.reset(token)


def _reading_module_file() -> str | None:
    """Find the first-party module whose code performed the current read.

    Walks the stack from the read hook's caller up to the first frame whose
    code lives in a first-party module file, so a read made by a library on
    a page's behalf is attributed to the page's code.

    Returns:
        The resolved module file, or None when no first-party code is on the
        stack.
    """
    frame = sys._getframe(2)
    while frame is not None:
        file = frame.f_code.co_filename
        if file != _THIS_FILE and (module_file := _recordable_module_file(file)):
            return module_file
        frame = frame.f_back
    return None


def _record_read(path: object, *, explicit: bool = False) -> None:
    """Add a first-party file read to the active read set, if any.

    The read is also attributed to the first-party module that performed it
    (see :data:`_module_reads`).

    Args:
        path: The path the code read.
        explicit: A declared input, even if outside automatic read tracking.
    """
    target = _active_reads.get()
    if target is None:
        return
    with _suspend_tracking():
        try:
            logical = Path(path).absolute()  # type: ignore[arg-type]
            resolved = logical.resolve()
        except (OSError, TypeError, ValueError):
            return
        if not explicit and _excluded(resolved, _recorder_roots):
            return
        if (
            not explicit
            and not under_roots(resolved, _recorder_roots)
            and not under_roots(logical, _recorder_roots)
            and resolved.suffix.lower() not in _CONTENT_SUFFIXES
        ):
            return
        # A change to the original name (link replacement) and a change
        # at its destination (editing the target) are independent inputs.
        reads = (
            (str(resolved), str(logical)) if logical != resolved else (str(resolved),)
        )
        target.update(reads)
        if (module_file := _reading_module_file()) is not None:
            _module_reads.setdefault(module_file, set()).update(reads)


def mark_volatile() -> None:
    """Make the page being evaluated recompile on every compile.

    Use for inputs the cache cannot see, such as the clock or a subprocess.
    A helper may cache its result, so this also marks pages that depend on
    the calling module. To limit recompilation to one page, decorate its
    function with ``@rx._x.compile_dependencies(volatile=True)``.

    This has no effect outside a compile that records dependencies.
    """
    if (target := _active_reads.get()) is not None:
        target.add(VOLATILE_DEP)
        if (module_file := _reading_module_file()) is not None:
            _module_reads.setdefault(module_file, set()).add(VOLATILE_DEP)


def _is_python_install_file(path: Path) -> bool:
    """Return whether ``path`` is under this interpreter's install roots.

    Args:
        path: Absolute path to test.

    Returns:
        True when ``path`` is under the interpreter or virtualenv prefix.
    """
    return any(prefix in path.parents for prefix in _PYTHON_PREFIXES)


def _recordable_module_file(file: object) -> str | None:
    """Resolve a module file only when it can be a first-party dependency.

    Args:
        file: The imported module's ``__file__`` value.

    Returns:
        The resolved module file path to record, or None when it is outside the
        project root or otherwise not recordable.
    """
    root = _recorder_root
    if root is None:
        return None
    # Hot path: every import statement under an active recorder lands here, so
    # look up the raw ``__file__`` value before any Path construction. Keying
    # by the raw value is safe because ``enable_read_tracking`` clears the
    # cache whenever the recorder root changes.
    try:
        return _module_file_cache[file]
    except KeyError:
        pass
    except TypeError:
        return None

    with _suspend_tracking():
        try:
            path = Path(file).absolute()  # type: ignore[arg-type]
        except (OSError, TypeError, ValueError):
            return None

        roots = _recorder_roots
        resolved_str = None
        if not _excluded(path, roots) and (
            under_roots(path, roots) or not _is_python_install_file(path)
        ):
            try:
                resolved = path.resolve()
            except (OSError, TypeError, ValueError):
                pass
            else:
                if under_roots(resolved, roots) and not _excluded(resolved, roots):
                    resolved_str = str(resolved)
        _module_file_cache[file] = resolved_str
        return resolved_str


def _record_module_file(module: object, target: set[str]) -> None:
    """Record the source file for an imported module, if it has one.

    Args:
        module: The imported module object.
        target: The active read set.
    """
    _record_module_path(getattr(module, "__file__", None), target)


def _record_module_path(file: Any, target: set[str]) -> None:
    """Keep both the source path and its resolved symlink target.

    Args:
        file: Origin of a module, if present.
        target: The active read set.
    """
    if file and (resolved_file := _recordable_module_file(file)):
        paths = (
            (resolved_file,)
            if file == resolved_file
            else (resolved_file, str(Path(file).absolute()))
        )
        target.update(paths)
        # An importer can be cached or disappear from sys.modules on failure.
        # Attribute imports even when the loader never had to read the file.
        if isinstance(target, SourceReads) and (importer := _reading_module_file()):
            _module_reads.setdefault(importer, set()).update(paths)


def _record_failed_import(error: Exception) -> None:
    """Retain origins that Python removes from sys.modules on import failure.

    A page may catch this exception and display fallback content. The loader
    may have read only bytecode, leaving the traceback as the only source of
    the failing module's path.

    Args:
        error: Exception propagated by the import machinery.
    """
    if (target := _active_reads.get()) is None:
        return
    origins: set[str] = set()
    if isinstance(error, SyntaxError):
        _record_module_path(error.filename, origins)
    elif isinstance(error, ModuleNotFoundError) and error.name:
        # A missing local module has no frame. Track both possible source
        # locations so creating the module or package invalidates a fallback.
        parts = error.name.split(".")
        if all(part.isidentifier() for part in parts):
            for root in _recorder_roots:
                path = root.joinpath(*parts)
                _record_module_path(str(path.with_suffix(".py")), origins)
                _record_module_path(str(path / "__init__.py"), origins)
    tb = error.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        if frame.f_code.co_name == "<module>":
            _record_module_path(frame.f_globals.get("__file__"), origins)
        tb = tb.tb_next
    if origins:
        target.update(origins)
        if (importer := _reading_module_file()) is not None:
            _module_reads.setdefault(importer, set()).update(origins)


def _absolute_import_name(
    name: str, globals_: dict[str, object] | None, level: int
) -> str:
    """Resolve an import name relative to the caller package.

    Args:
        name: The import name passed to ``__import__``.
        globals_: The caller globals passed to ``__import__``.
        level: The relative import level.

    Returns:
        The absolute module name when it can be resolved, else ``name``.
    """
    if not level:
        return name
    package = None
    if globals_ is not None:
        package = globals_.get("__package__")
        if not package and (module := globals_.get("__name__")):
            package = (
                module
                if isinstance(module, str) and globals_.get("__path__") is not None
                else module.rpartition(".")[0]
                if isinstance(module, str)
                else None
            )
    if not isinstance(package, str):
        return name
    with contextlib.suppress(Exception):
        return importlib.util.resolve_name(f"{'.' * level}{name}", package)
    return name


def _record_imported_modules(
    name: str,
    result: object,
    target: set[str],
    fromlist: Sequence[str] | None = None,
) -> None:
    """Record source files for modules imported while a recorder is active.

    Args:
        name: The absolute requested module name.
        result: The object returned by ``__import__`` or ``import_module``.
        target: The active read set.
        fromlist: The ``fromlist`` passed to ``__import__``.
    """
    _record_module_file(result, target)
    result_id = id(result)
    if (module := sys.modules.get(name)) and id(module) != result_id:
        _record_module_file(module, target)
    parent = name
    while "." in parent:
        parent = parent.rsplit(".", 1)[0]
        if (module := sys.modules.get(parent)) is not None:
            _record_module_file(module, target)
    if not fromlist:
        return
    for item in fromlist:
        if (
            item != "*"
            and (module := sys.modules.get(f"{name}.{item}"))
            and id(module) != result_id
        ):
            _record_module_file(module, target)


def _install_config_hook() -> None:
    """Observe config field reads made while a recorder is active.

    A field's value can come from the environment (or an env file) without
    any tracked file changing. Installed once: patching a class repeatedly
    exhausts its type version tags (see :func:`_install_read_hooks`).
    """
    from reflex_base.config import Config

    if "__getattribute__" in vars(Config):
        return
    fields = frozenset(field.name for field in dataclasses.fields(Config))
    original = Config.__getattribute__

    def recording_getattribute(self: Config, name: str) -> Any:
        value = original(self, name)
        if name in fields and _active_reads.get() is not None:
            _observe("config:" + name, observations.setting(value))
        return value

    Config.__getattribute__ = recording_getattribute


@contextlib.contextmanager
def record_settings() -> Iterator[dict[str, str]]:
    """Observe Reflex environment settings and config fields read in the block.

    Files and imports are not recorded, and a page evaluated in the block
    records its own reads. Reads by the producers of outputs every compile
    regenerates belong in :func:`untracked` blocks.

    Yields:
        The first observed value of each setting, keyed as in :func:`observation`.
    """
    reads = SourceReads(settings_only=True)
    environ = type(os.environ)
    token = _active_reads.set(reads)
    os.environ.__class__ = _RecordingEnviron
    try:
        yield reads.observed
    finally:
        os.environ.__class__ = environ
        _active_reads.reset(token)


def untracked() -> contextlib.AbstractContextManager[None]:
    """Record nothing in the block.

    Returns:
        A context manager suspending the active recorder.
    """
    return _suspend_tracking()


@functools.cache
def _setting_names() -> frozenset[str]:
    """The environment variables Reflex reads its own settings from.

    Internal variables pass state between Reflex processes.

    Returns:
        Their names.
    """
    from reflex_base.environment import EnvVar, environment

    return frozenset(
        "env:" + var.name
        for name in vars(type(environment))
        if isinstance(var := getattr(environment, name), EnvVar)
        and not var.name.startswith("__")
    )


def enable_read_tracking(root: Path | None = None) -> None:
    """Set the roots for source tracking during app import and page evaluation.

    Args:
        root: Project root. Defaults to cwd.
    """
    global _recorder_root, _recorder_roots
    _install_config_hook()
    resolved_root = (root or Path.cwd()).resolve()
    if _recorder_root != resolved_root:
        _module_file_cache.clear()
        forget_module_reads()
        _recorder_roots = first_party_roots(resolved_root)
    _recorder_root = resolved_root


class _RecordingEnviron(os._Environ[str]):
    """Record string lookups while retaining existing references to os.environ."""

    __slots__ = ()

    def __getitem__(self, key: str) -> str:
        reads = _active_reads.get()
        if reads is None or not isinstance(key, str):
            return super().__getitem__(key)
        name = "env:" + key
        # Progress reporting repeatedly reads terminal settings. Filter those
        # before hashing, but retain arbitrary environment reads by user code.
        if reads.settings_only and (
            name in reads.observed or name not in _setting_names()
        ):
            return super().__getitem__(key)
        try:
            value = super().__getitem__(key)
        except KeyError:
            _observe(name, fingerprint(None))
            raise
        _observe(name, fingerprint(value))
        return value


def _hook_value(obj: Any, name: str) -> Any:
    """Read a hook without invoking descriptors such as staticmethod.

    Args:
        obj: Object being instrumented.
        name: Attribute holding the hook.

    Returns:
        The installed object, or None for a removed attribute.
    """
    return type(obj) if name == "__class__" else vars(obj).get(name)


def _install_read_hooks() -> None:
    """Wrap Python read and import APIs until the last recorder exits."""
    orig_exists = Path.exists
    orig_listdir = os.listdir
    orig_scandir = os.scandir

    def path_key(path: Any, kind: str) -> str | None:
        reads = _active_reads.get()
        if reads is None:
            return None
        if isinstance(path, int):
            mark_volatile()
            return None
        if isinstance(path, Path):
            target = path.absolute()
        else:
            with _suspend_tracking():
                target = Path(os.fsdecode(path) if path is not None else ".").absolute()
        key = kind + str(target)
        if key in reads.observed:
            return key
        if _excluded(target, _recorder_roots) or (
            not under_roots(target, _recorder_roots) and _is_python_install_file(target)
        ):
            return None
        return key

    def exists(path: Path, **kwargs: Any) -> bool:
        present = orig_exists(path, **kwargs)
        kind = "exists:" if kwargs.get("follow_symlinks", True) else "lexists:"
        if (key := path_key(path, kind)) is not None:
            _observe(key, "present" if present else "absent")
        return present

    def listdir(path: Any = None):
        key = path_key(path, "list:")
        if key is None:
            return orig_listdir(path)
        try:
            names = orig_listdir(path)
        except OSError as exc:
            _observe(key, fingerprint(exc.errno))
            raise
        _observe(key, observations.listing(names))
        return names

    def scandir(path: Any = None) -> Any:
        key = path_key(path, "dir:")
        if key is None:
            return orig_scandir(path)
        try:
            entries = orig_scandir(path)
        except OSError as exc:
            _observe(key, fingerprint(exc.errno))
            raise
        targets = _observe(key, "")
        if not targets:
            return entries
        return observations.ObservedScandir(entries, key, targets)

    orig_open_code = io.open_code
    orig_tokenize_open = tokenize.open
    orig_import = builtins.__import__
    orig_import_module = importlib.import_module

    def track_open(original: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap a file opener while preserving the host's own implementation.

        Args:
            original: Opener to call after recording.

        Returns:
            An opener that records read access.
        """

        def open_(file: object, mode: str = "r", *args: object, **kwargs: object):
            if "r" in mode and not ("w" in mode or "a" in mode or "x" in mode):
                _record_read(file)
            return original(file, mode, *args, **kwargs)

        return open_

    # ``importlib`` loaders (``pkgutil.get_data``) read through the C module.
    def open_code(path: str):
        _record_read(path)
        return orig_open_code(path)

    # ``linecache`` (``inspect.getsource``) opens source through ``tokenize``,
    # which bound ``builtins.open`` when it was imported.
    def tokenize_open(filename: object):
        _record_read(filename)
        return orig_tokenize_open(filename)  # type: ignore[arg-type]

    def import_(
        name: str,
        globals: dict[str, object] | None = None,
        locals: dict[str, object] | None = None,
        fromlist: Sequence[str] | None = (),
        level: int = 0,
    ):
        try:
            result = orig_import(name, globals, locals, fromlist, level)
        except Exception as error:
            _record_failed_import(error)
            raise
        if (target := _active_reads.get()) is not None:
            absolute = _absolute_import_name(name, globals, level)
            _record_imported_modules(absolute, result, target, fromlist)
        return result

    def import_module(name: str, package: str | None = None):
        try:
            result = orig_import_module(name, package)
        except Exception as error:
            _record_failed_import(error)
            raise
        if (target := _active_reads.get()) is not None:
            _record_imported_modules(result.__name__, result, target)
        return result

    # Path.open (including read_text and read_bytes) delegates to io.open.
    # Wrapping it separately would record and resolve the same file twice.
    hooks: list[tuple[Any, str, Any]] = [
        # Repeatedly patching the mapping class can exhaust CPython 3.13's
        # type version tags and leave specialized lookups calling a stale
        # method. Switch between two stable types on the same mapping.
        (os.environ, "__class__", _RecordingEnviron),
        (Path, "exists", exists),
        (os, "listdir", listdir),
        (os, "scandir", scandir),
        (builtins, "open", track_open(builtins.open)),
        (io, "open", track_open(io.open)),
        (io, "open_code", open_code),
        (sys.modules["_io"], "open_code", open_code),
        (tokenize, "open", tokenize_open),
        (builtins, "__import__", import_),
        (importlib, "import_module", import_module),
    ]
    if sys.version_info < (3, 13):
        # Older pathlib checks is_dir() and skips scandir for absent roots.
        # Capture that negative lookup when the generator first runs.
        def track_glob(method: Callable[..., Any]) -> Callable[..., Any]:
            """Observe a missing search root without consuming the glob early.

            Args:
                method: Original Path.glob or Path.rglob implementation.

            Returns:
                A lazy glob with the original iteration order.
            """

            def glob_(self: Path, *args: Any, **kwargs: Any):
                if (key := path_key(self, "dir:")) is not None:
                    try:
                        if not S_ISDIR(self.stat().st_mode):
                            _observe(key, fingerprint(errno.ENOTDIR))
                    except OSError as exc:
                        _observe(key, fingerprint(exc.errno))
                yield from method(self, *args, **kwargs)

            return glob_

        hooks.extend([
            (Path, "glob", track_glob(Path.glob)),
            (Path, "rglob", track_glob(Path.rglob)),
        ])
    # Python 3.13's pathlib binds scandir once when glob is imported.
    globber = getattr(glob, "_StringGlobber", None)
    if (
        globber is not None
        and vars(globber).get("scandir") is not None
        and globber.scandir is orig_scandir
    ):
        hooks.append((globber, "scandir", staticmethod(scandir)))
    for obj, name, wrapper in hooks:
        _read_hooks.append((obj, name, _hook_value(obj, name), wrapper))
        setattr(obj, name, wrapper)


@contextlib.contextmanager
def record_reads():
    """Record source-file reads on the current task into a fresh set.

    Yields:
        The set of resolved source-file path strings read within the block.
    """
    global _hook_users
    with _hook_lock:
        if not _hook_users:
            _install_read_hooks()
        _hook_users += 1
    reads = SourceReads()
    token = _active_reads.set(reads)
    try:
        yield reads
    finally:
        _active_reads.reset(token)
        with _hook_lock:
            _hook_users -= 1
            if not _hook_users:
                for obj, name, original, wrapper in reversed(_read_hooks):
                    if _hook_value(obj, name) is not wrapper:
                        continue
                    if original is None:
                        delattr(obj, name)
                    else:
                        setattr(obj, name, original)
                _read_hooks.clear()


@contextlib.contextmanager
def record_app_import(root: Path | None = None):
    """Record files read/imported while importing the app module.

    Also marks the start of the compile, for the racy-edit rule of
    :func:`file_entry`: everything the compile reads is read after this.

    Args:
        root: Project root. Defaults to cwd.

    Yields:
        None.
    """
    global _compile_start_ns
    root = (root or Path.cwd()).resolve()
    _compile_start_ns = time.time_ns()
    recorded: set[str] = set()
    success = False
    try:
        with record_reads() as reads:
            yield
            recorded = set(reads)
            success = True
    finally:
        if success:
            _app_import_reads[root] = recorded


def _is_racy(mtime_ns: int) -> bool:
    """Whether a file modified at ``mtime_ns`` may have changed during the compile.

    A file modified at or after the compile started may hold other content
    than the compile read. A whole-second timestamp comes from a file system
    with coarse timestamps, where a change in the compile's first second is
    indistinguishable from one just before it.

    Args:
        mtime_ns: The file's modification time.

    Returns:
        True when the content the compile read cannot be vouched for.
    """
    if (start := _compile_start_ns) is None:
        return False
    if sys.platform == "win32":
        # Windows file timestamps can lag the precise wall clock by one
        # system timer tick (normally 15.625 ms).
        start -= 16_000_000
    elif sys.platform == "linux":
        # Linux filesystems can use the coarse realtime clock. A 100 Hz
        # kernel can date a concurrent write up to one 10 ms tick earlier.
        start -= 10_000_000
    if mtime_ns % 1_000_000_000 == 0:
        start -= start % 1_000_000_000
    return mtime_ns >= start


#: Separates a module file from a module-level function name in a dependency
#: on the parts of the module that function can read (see
#: :func:`function_slice_digest`).
SLICE_SEPARATOR = "::"


def dep_file(dep: str) -> str:
    """Return the file a dependency reads.

    Args:
        dep: A file path, or a function slice (``<file>::<function>``).

    Returns:
        The file path.
    """
    file, separator, _ = dep.rpartition(SLICE_SEPARATOR)
    return file if separator else dep


_module_cache: dict[str, tuple[StatKey, ModuleAnalysis]] = {}


def _module_analysis(path: str, key: StatKey | None) -> ModuleAnalysis | None:
    """Share a single parse of a source version between all compiler queries.

    Args:
        path: Source file.
        key: Fresh file metadata or None if missing.

    Returns:
        Analysis of this file version, or None on failure.
    """
    if key is None:
        return None
    cached = _module_cache.get(path)
    if cached is not None and cached[0] == key:
        return cached[1]
    module = ModuleAnalysis.parse(path)
    if module is not None:
        _module_cache[path] = key, module
    return module


def function_slice_digest(path: str, name: str) -> str | None:
    """Fingerprint the import-time effects and all code reachable from a page.

    Args:
        path: Source file.
        name: Module-level definition.

    Returns:
        Slice digest or None when only a whole-file dependency is safe.
    """
    analysis = _module_analysis(path, _stat_key(path))
    return analysis.slices.functions.get(name) if analysis is not None else None


def entrypoint_digest(path: str) -> str | None:
    """Fingerprint the app entry module separately from its pages.

    Args:
        path: Source file.

    Returns:
        Import-time digest or None when only a whole-file dependency is safe.
    """
    analysis = _module_analysis(path, _stat_key(path))
    return analysis.slices.entrypoint if analysis is not None else None


def _app_entrypoint_file(root: Path | None = None) -> Path | None:
    """Resolve the user's app entrypoint module file (where ``rx.App`` is built).

    App-wide inputs like theme, app wraps, the toaster, stylesheets, and head
    components are configured here, not in any single page's
    dependency set. This is the root of :func:`app_dependency_files`, which walks
    its imports (stopping at page modules) to find the config-only modules whose
    change must invalidate the reused on-disk app-wide files.

    Args:
        root: Project root; only a file under it is returned. Defaults to cwd.

    Returns:
        The resolved entrypoint file path under ``root``, or None if it can't be
        determined (no app module imported, or it lives outside ``root``).
    """
    try:
        from reflex.config import get_config

        module = get_config().module
    except Exception:
        return None
    file = getattr(sys.modules.get(module), "__file__", None)
    if not file:
        return None
    rf = Path(file).resolve()
    root = (root or Path.cwd()).resolve()
    return rf if root in rf.parents else None


def global_input_paths(
    root: Path | None = None,
    *,
    pages: Sequence[object] | None = None,
    sources: PageSources | None = None,
    factories: Iterable[tuple[object, dict[str, str] | None]] = (),
) -> dict[str, str]:
    """Map each file-backed global input label to its path.

    These can affect every page's output but belong to no single page, so they
    gate the whole cache rather than any one page's dependency set: the
    config/lockfiles and the app-level config files, i.e. the app entrypoint
    module plus the config-only modules it imports (theme, app-wraps,
    stylesheets, head components; see :func:`app_dependency_files`). Kept small
    on purpose; per-file edits flow through per-page dependency sets instead.
    The manifest stores these labels with their paths and keeps the content
    entries in its file table, so validation is stat-first like page deps.

    Args:
        root: Project root. Defaults to cwd.
        pages: The current page definitions, used as barriers so page modules
            (tracked per page) are excluded from the app-level config files.
        sources: Already discovered page sources, if available.
        factories: App-wide wrapper and hydration factories used on a full build.

    Returns:
        ``{label: path}`` for every global input except the Reflex version.
    """
    root = (root or Path.cwd()).resolve()
    paths = {name: str(root / name) for name in _GLOBAL_FILES}
    files = app_dependency_files(pages, root, sources=sources)
    if sources is not None:
        # These factories don't run on cache hits. Their imports can supply
        # global values even when those same modules also define pages.
        starts: set[str] = set()
        for factory, modules in factories:
            defining_files = _component_source_files(factory, sources)
            if not defining_files:
                continue
            files.update(defining_files)
            if modules is None:
                starts.update(defining_files)
            else:
                # The registration also records each module binding. A page
                # can re-export a different module under the same local name.
                for module in modules.values():
                    filename = getattr(sys.modules.get(module), "__file__", None)
                    if filename and (path := sources.resolve(filename)):
                        starts.add(path)
        files.update(_walk_import_closure(sources.graph, starts))
    paths.update({f"app:{path}": path for path in files})
    return paths


def _module_file(component: object) -> str | None:
    """Look up the source filename of a component, state or callable.

    Args:
        component: An object defined by a loaded module.

    Returns:
        Its module's filename if available.
    """
    module = sys.modules.get(getattr(component, "__module__", ""))
    return getattr(module, "__file__", None)


def _class_module_file(cls: type, roots: tuple[Path, ...]) -> Path | None:
    """Resolve the first-party source without retaining generated classes.

    Args:
        cls: The component or state class.
        roots: The first-party roots.

    Returns:
        The resolved module file under one of the roots, else None.
    """
    file = _module_file(cls)
    return _first_party_module_file(file, roots) if file else None


def component_tree_classes(root_component: object) -> set[type]:
    """Collect the class of every component in a rendered tree.

    Args:
        root_component: The page's root component (its rendered tree).

    Returns:
        The distinct component classes.
    """
    classes: set[type] = set()
    seen: set[int] = set()
    stack: list[object] = [root_component]
    while stack:
        comp = stack.pop()
        if id(comp) in seen:
            continue
        seen.add(id(comp))
        classes.add(type(comp))
        children = getattr(comp, "children", None)
        if children:
            stack.extend(children)
    return classes


#: Cache of the first-party import graph, keyed by project root.
_import_graph_cache: dict[Path, dict[str, set[str]]] = {}


def first_party_modules(roots: tuple[Path, ...]) -> dict[str, str]:
    """Index loaded modules by name, keeping aliases for import resolution.

    Args:
        roots: Resolved source directories or files.

    Returns:
        Module names mapped to their resolved first-party filenames.
    """
    modules = {}
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if file and (path := _first_party_module_file(file, roots)) is not None:
            modules[name] = str(path)
    return modules


@functools.lru_cache(maxsize=16384)
def _first_party_module_file(file: str, roots: tuple[Path, ...]) -> Path | None:
    """Share module resolution across the daemon, source graph and classes.

    Args:
        file: The module's source filename.
        roots: Resolved first-party roots.

    Returns:
        Its resolved path within a first-party root, or None.
    """
    try:
        resolved = Path(file).resolve()
    except (OSError, RuntimeError):
        return None
    return resolved if under_roots(resolved, roots) else None


#: file -> (stat key, imported dotted names). Parsing every
#: first-party module on every hot reload is the cost this avoids; the daemon
#: persists it in the manifest so a fresh process only parses changed files.
_import_names_cache: dict[str, tuple[StatKey, list[str]]] = {}


def changed_paths(paths: Iterable[Path | str]) -> set[str]:
    """Keep both names when a watcher reports a symlink edit.

    Args:
        paths: Watcher paths, which may already have disappeared.

    Returns:
        Logical names and their current targets.
    """
    changed = set()
    for path in paths:
        logical = Path(path).absolute()
        changed.add(str(logical))
        with contextlib.suppress(OSError, RuntimeError):
            resolved = logical.resolve()
            changed.add(str(resolved))
            if logical != resolved and logical.suffix == ".py":
                # The warm daemon may have resolved this module before forking.
                _first_party_module_file.cache_clear()
                _module_file_cache.pop(str(logical), None)
    return changed


def _metadata(st: os.stat_result) -> StatKey:
    """Fingerprint file identity as well as its timestamp and size.

    Args:
        st: Metadata of the file being read.

    Returns:
        The mtime, size, change time and inode. Restoring mtime after an
        in-place edit changes ctime on POSIX. Replacements change the inode.
    """
    # On Windows stat() can report creation time as ctime while fstat()
    # reports the change time. Use the explicit creation time where available.
    identity_time = (
        getattr(st, "st_birthtime_ns", st.st_ctime_ns)
        if sys.platform == "win32"
        else st.st_ctime_ns
    )
    return st.st_mtime_ns, st.st_size, identity_time, st.st_ino


def _stat_key(path: str | Path) -> StatKey | None:
    """Return the metadata for ``path``, or None if unreadable.

    Args:
        path: The file path.

    Returns:
        The stat key, or None.
    """
    try:
        return _metadata((path if isinstance(path, Path) else Path(path)).stat())
    except OSError:
        return None


def load_import_names_cache(data: Mapping[str, Sequence[Any]]) -> None:
    """Seed the import-name parse cache from its persisted form.

    Args:
        data: ``{path: [[mtime_ns, size, ctime_ns, ino], [names...]]}`` as written by
            :func:`export_import_names_cache`.
    """
    # manifest.validate has already checked every stat key and name.
    _import_names_cache.clear()
    for path, (stat_key, names) in data.items():
        mtime, size, ctime, ino = stat_key
        _import_names_cache[path] = ((mtime, size, ctime, ino), names)


def export_import_names_cache() -> dict[str, list[object]]:
    """Return the import-name parse cache in its persisted form.

    Returns:
        ``{path: [[mtime_ns, size, ctime_ns, ino], [names...]]}``.
    """
    return {
        path: [list(key), names] for path, (key, names) in _import_names_cache.items()
    }


def _module_import_names(file: str, modname: str) -> list[str]:
    """Return the dotted names one module imports (statically).

    Cached by the file's stat key, so an unchanged file is never re-parsed.

    Args:
        file: The resolved module file path.
        modname: The module's dotted name.

    Returns:
        The imported dotted-name candidates (see :func:`_import_from_targets`).
    """
    key = _stat_key(file)
    cached = _import_names_cache.get(file)
    if cached is not None and key is not None and cached[0] == key:
        return cached[1]
    module = _module_analysis(file, key)
    if module is None:
        return []
    names = module.import_names(modname, is_package=Path(file).name == "__init__.py")
    if key is not None:
        _import_names_cache[file] = (key, names)
    return names


def build_import_graph(root: Path | None = None) -> dict[str, set[str]]:
    """Build the first-party import graph (file -> files it imports).

    Parses already-imported first-party modules and resolves their imports to
    files under ``root`` via ``sys.modules``. Cached per root for the duration of
    the process.

    Args:
        root: Project root. Defaults to cwd.

    Returns:
        A mapping of resolved file path -> the set of first-party files it imports.
    """
    root = (root or Path.cwd()).resolve()
    cached = _import_graph_cache.get(root)
    if cached is not None:
        return cached

    modules = first_party_modules(first_party_roots(root))
    graph = {
        file: {
            target
            for name in _module_import_names(file, modname)
            if (target := modules.get(name)) is not None
        }
        for modname, file in modules.items()
    }
    _import_graph_cache[root] = graph
    return graph


def refresh_module_edges(root: Path) -> None:
    """Discard import edges after page evaluation can load new modules.

    Keep parsed source versions and the files read during app import. The
    next graph request resolves edges against the updated module registry.

    Args:
        root: Resolved project root.
    """
    _import_graph_cache.pop(root, None)


def clear_import_graph() -> None:
    """Drop cached import graphs (e.g. after modules are reloaded)."""
    _import_graph_cache.clear()
    _module_cache.clear()
    _app_import_reads.clear()


def _walk_import_closure(
    graph: dict[str, set[str]],
    starts: set[str],
    barriers: set[str] | None = None,
) -> set[str]:
    """Walk a first-party import graph from ``starts``.

    Args:
        graph: Mapping of source file to imported source files.
        starts: Source files where traversal begins.
        barriers: Files included elsewhere and not traversed into.

    Returns:
        The reachable source files, excluding barriers.
    """
    barriers = barriers or set()
    seen: set[str] = set()
    stack = list(starts - barriers)
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(dep for dep in graph.get(cur, ()) if dep not in barriers)
    return seen


class PageSources:
    """Share resolved paths and import closures across one set of evaluated pages."""

    def __init__(self, root: Path | None = None):
        """Capture the import graph after evaluation has loaded any new modules.

        Args:
            root: Project directory, defaulting to the working directory.
        """
        self.roots = first_party_roots(root)
        self.graph = build_import_graph(self.roots[0])
        # For pages, follow static imports and observed reads in a single
        # walk. Keep the original graph for the app's page barriers.
        self.page_graph = self.graph
        if _module_reads:
            self.page_graph = self.graph.copy()
            for owner, reads in _module_reads.items():
                self.page_graph[owner] = self.graph.get(owner, set()) | reads
        self.barriers: set[str] = set()
        self._resolved: dict[str, str | None] = {}
        self._imports: dict[str, set[str]] = {}
        self._memo_states: dict[tuple[str, str | None], set[str] | None] = {}

    def used_state_files(
        self, page: PageContext, state_index: dict[str, Path]
    ) -> set[Path]:
        """Find state references in page code and shared auto memo bodies.

        Args:
            page: Evaluated page including its content-addressed memos.
            state_index: Frontend identifiers mapped to pure state modules.

        Returns:
            State files used by this page, or all if a memo cannot be inspected.
        """
        names = set(STATE_CONTEXT_RE.findall(page.output_code or ""))
        for key, memo in page.memo_uses.items():
            if key not in self._memo_states:
                try:
                    self._memo_states[key] = set(
                        STATE_CONTEXT_RE.findall(str(memo.component.render()))
                    )
                except Exception:
                    self._memo_states[key] = None
            states = self._memo_states[key]
            if states is None:
                return set(state_index.values())
            names.update(states)
        return {state_index[name] for name in names if name in state_index}

    def resolve(self, filename: str) -> str | None:
        """Resolve a callable's file once per build, including symlink targets.

        Args:
            filename: Code or module filename.

        Returns:
            Resolved first-party source, or None outside the app.
        """
        if filename not in self._resolved:
            path = Path(filename).resolve()
            self._resolved[filename] = (
                str(path) if under_roots(path, self.roots) else None
            )
        return self._resolved[filename]

    def imports(self, file: str) -> set[str]:
        """Find transitive imports, including the source itself only on a cycle.

        Args:
            file: Resolved module path.

        Returns:
            Files reachable through its imports.
        """
        if file not in self._imports:
            self._imports[file] = _walk_import_closure(
                self.page_graph, self.page_graph.get(file, set())
            )
        return self._imports[file]


def _component_source_files(component: object, sources: PageSources) -> set[str]:
    """Find a callable's real code file and potentially reassigned module.

    Args:
        component: Registered page callable or component.
        sources: This compilation's shared path resolver.

    Returns:
        First-party files serving both as roots for page dependencies and
        as barriers for the app-config walk.
    """
    while isinstance(component, functools.partial):
        component = component.func
    filename = getattr(getattr(component, "__code__", None), "co_filename", None)
    module = _module_file(component)
    return {
        path
        for name in (filename, module)
        if name and (path := sources.resolve(name)) is not None
    }


def module_py_dependencies(module_file: str, root: Path | None = None) -> set[str]:
    """Return the transitive first-party ``.py`` files a module depends on.

    Args:
        module_file: The module's resolved source file path.
        root: Project root. Defaults to cwd.

    Returns:
        The reachable first-party dependency file paths, including
        ``module_file`` itself.
    """
    roots = first_party_roots(root)
    if not under_roots(Path(module_file), roots):
        return {module_file}
    return _walk_import_closure(build_import_graph(roots[0]), {module_file})


def app_dependency_files(
    pages: Sequence[object] | None = None,
    root: Path | None = None,
    *,
    sources: PageSources | None = None,
) -> set[str]:
    """First-party files whose change affects app-level config (not any page).

    Walks the first-party import graph from the app entrypoint
    (:func:`_app_entrypoint_file`), treating each page-defining module as a
    barrier (not entered), then folds in files read/imported while the app module
    loaded. Static page dependency closures are removed from that dynamic set so
    regular page edits still invalidate per-page rather than globally. A config
    module shared with a page is still captured when it is reached from the
    entrypoint directly.

    These configure the app-wide files an incremental rebuild reuses on disk
    (app root, contexts, theme, stylesheet), so they are folded into
    :func:`global_input_paths`: editing one forces a full recompile instead of leaving
    those files stale.

    Args:
        pages: The current page definitions, used as traversal barriers. When
            None (no page set available), no barriers apply.
        root: Project root. Defaults to cwd.
        sources: Recorded page barriers, or None to discover them from pages.

    Returns:
        The set of resolved app-config dependency file path strings, or empty if
        the entrypoint can't be resolved.
    """
    root = (root or Path.cwd()).resolve()
    entrypoint = _app_entrypoint_file(root)
    if entrypoint is None:
        return set()
    if sources is None:
        sources = PageSources(root)
        for page in pages or ():
            sources.barriers.update(
                _component_source_files(getattr(page, "component", None), sources)
            )

    start = str(entrypoint)
    static_deps = _walk_import_closure(
        sources.graph, {start}, sources.barriers - {start}
    )
    page_deps = _walk_import_closure(sources.graph, sources.barriers)
    dynamic_deps = _app_import_reads.get(root, set()) - page_deps
    return static_deps | dynamic_deps


def file_entry(path: str) -> FileEntry | None:
    """Read a file once and describe it for the manifest file table.

    Args:
        path: The file path.

    Returns:
        ``[sha256, *stat_key]``, or None if unreadable. For a
        function slice (see :data:`SLICE_SEPARATOR`), the slice digest and
        the stat of its file. :data:`RACY_ENTRY` for a file modified since
        the compile started (see :func:`_is_racy`).
    """
    file, separator, name = path.rpartition(SLICE_SEPARATOR)
    if separator:
        key = _stat_key(file)
        module = _module_analysis(file, key)
        if (
            key is None
            or module is None
            or (digest := module.slices.functions.get(name)) is None
        ):
            return None
        return RACY_ENTRY if _is_racy(key[0]) else [digest, *key]
    try:
        with Path(path).open("rb") as fh:
            st = os.fstat(fh.fileno())
            digest = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None
    if _is_racy(st.st_mtime_ns):
        return RACY_ENTRY
    return [digest, *_metadata(st)]


def make_hasher() -> Callable[[str], FileEntry | None]:
    """Return a file-table entry builder that memoizes each path within one compile.

    Shared component files appear in many pages' dependency sets; reading each
    file at most once keeps manifest writes cheap.

    Returns:
        A function mapping a path string to its :func:`file_entry` (None if
        unreadable).
    """
    return functools.cache(file_entry)


class FileValidator:
    """Decide whether recorded files still match their manifest entries.

    Validation is stat-first except for files the watcher saw change. A
    touch that left the content identical counts as unchanged
    (its refreshed entry is exposed in ``refreshed`` so the manifest can stop
    re-hashing it). Each path is examined at most once per compile.
    """

    def __init__(
        self,
        files: Mapping[str, Sequence[object]],
        *,
        changed_hint: set[str] | None = None,
    ) -> None:
        """Bind the validator to a manifest file table.

        Args:
            files: Manifest file table.
            changed_hint: Recheck these paths even on a matching stat.
        """
        self._files = files
        # Windows stat exposes creation time, which cannot detect an in-place
        # edit that restores size and mtime. Without a watcher, check content.
        self._force = (
            {dep_file(path) for path in files}
            if sys.platform == "win32" and changed_hint is None
            else changed_hint or set()
        )
        # A watcher event can be the only indication of an edit on a
        # filesystem with coarse timestamps. Drop derived data as well.
        if self._force:
            _import_graph_cache.clear()
            for file in self._force:
                _module_cache.pop(file, None)
                _import_names_cache.pop(file, None)
        self._changed: dict[str, bool] = {}
        self.refreshed: dict[str, FileEntry] = {}

    def changed(self, path: str) -> bool:
        """Whether ``path`` differs from its recorded entry (or has none).

        Args:
            path: The file path.

        Returns:
            True if the file changed, is unreadable, or is not in the table.
            A recorded-absent file is unchanged while it is still absent; a
            racy entry (see :data:`RACY_ENTRY`) always counts as changed.
        """
        cached = self._changed.get(path)
        if cached is not None:
            return cached
        entry = self._files.get(path)
        result = True
        if entry == ABSENT_ENTRY:
            result = SLICE_SEPARATOR in path or Path(path).exists()
        elif entry is not None and len(entry) == 5:
            file = dep_file(path)
            key = None if file in self._force else _stat_key(file)
            if key is not None and key == tuple(entry[1:]):
                result = False
            elif (
                (fresh := file_entry(path)) is not None
                and fresh[0] == entry[0]
                # Equal bytes at a new symlink destination must still refresh
                # the watch set so future edits there trigger a rebuild.
                and (fresh[4] == entry[4] or str(Path(file).resolve()) == file)
            ):
                self.refreshed[path] = fresh
                result = False
        self._changed[path] = result
        return result

    def unchanged(self, paths: Iterable[str]) -> bool:
        """Whether every file in ``paths`` is unchanged.

        Args:
            paths: The recorded dependency paths of one page.

        Returns:
            True if no file changed.
        """
        return not any(self.changed(path) for path in paths)


def _subclasses(root_cls: type) -> list[type]:
    """List a class and every subclass below it.

    Args:
        root_cls: The class to start from.

    Returns:
        The classes, each once.
    """
    seen: set[type] = set()
    out: list[type] = []
    stack = [root_cls]
    while stack:
        cls = stack.pop()
        if cls in seen:
            continue
        seen.add(cls)
        out.append(cls)
        stack.extend(cls.__subclasses__())
    return out


def state_dependency_index(
    root: Path | None = None,
) -> dict[str, Path]:
    """Build the state-context -> file index for fine-grained invalidation.

    A page references the JS state-context identifier
    ``format_state_name(state.get_full_name())`` in its output; mapping that to
    the state's module file lets a state edit invalidate only its dependents.
    Only *pure* state modules under ``root`` (no Component defined in them) are
    fine-grained; mixed state/component modules stay coarse (in the shared
    fingerprint) so a component edit there is never missed.

    Args:
        root: Project root. Defaults to cwd.

    Returns:
        State identifiers mapped to the pure state modules that define them.
    """
    roots = first_party_roots(root)
    from reflex_base.components.component import Component
    from reflex_base.utils import format as fmt

    from reflex.state import BaseState

    component_files = {
        rf for cls in _subclasses(Component) if (rf := _class_module_file(cls, roots))
    }
    id_to_file: dict[str, Path] = {}
    for cls in _subclasses(BaseState):
        rf = _class_module_file(cls, roots)
        if rf is not None and rf not in component_files:
            with contextlib.suppress(Exception):
                id_to_file[fmt.format_state_name(cls.get_full_name())] = rf
    return id_to_file


def page_dependency_files(
    page_ctx: PageContext,
    component: BaseComponent | object,
    state_index: dict[str, Path],
    root: Path | None = None,
    sources: PageSources | None = None,
    classes: set[type] | None = None,
) -> set[str]:
    """Return the full set of source files a compiled page depends on.

    The union of: the page's own defining module, the files read while it was
    evaluated (markdown/data, via the read recorder), the component modules in
    its rendered tree, and the fine-grained state files it references. A change
    to any file *outside* this set cannot change the page's output, except the
    genuinely-global inputs tracked by :func:`global_input_paths` and route additions
    (shared nav). This is the dependency set that makes invalidation precise.

    Args:
        page_ctx: The compiled page context (tree, output, recorded reads).
        component: The page's component/callable (for its defining module).
        state_index: The state-context identifier -> file index.
        root: Project root; only files under it are included. Defaults to cwd.
        sources: The source index shared by this set of pages.
        classes: Collected page classes, extended here with classes in memo bodies.

    Returns:
        The set of resolved dependency file path strings.
    """
    sources = sources or PageSources(root)
    if classes is None:
        classes = component_tree_classes(page_ctx.root_component)
    # Snapshot boundaries remove their descendants from the visible page.
    for memo in page_ctx.memo_uses.values():
        classes.update(component_tree_classes(memo.component))
    files = {
        path
        for cls in classes
        if (path := _class_module_file(cls, sources.roots)) is not None
    }
    if state_index:
        files.update(sources.used_state_files(page_ctx, state_index))
    deps = {str(f) for f in files}
    starts = _component_source_files(component, sources)
    sources.barriers.update(starts)
    deps.update(starts)
    # Follow static and dynamic imports together. If one returns to the
    # page module, the entire file is observable, even via a cached import.
    reads = page_ctx.source_files
    deps.update(reads)
    dynamic = {path for path in reads if path.endswith(".py")}
    # Classes and state files can also have shared reads, without needing
    # unrelated imports from the rest of their defining modules.
    if _module_reads:
        for path in files:
            dynamic.update(_module_reads.get(str(path), ()))
    imports = _walk_import_closure(sources.page_graph, dynamic) if dynamic else set()
    for file in starts:
        imports.update(sources.imports(file))
    deps.update(imports)
    name = getattr(component, "__name__", None)
    if (
        len(starts) == 1
        and isinstance(name, str)
        and getattr(component, "__qualname__", None) == name
    ):
        (file,) = starts
        if (
            file not in reads
            and file not in imports
            and function_slice_digest(file, name) is not None
        ):
            deps.discard(file)
            deps.add(f"{file}{SLICE_SEPARATOR}{name}")
    return deps


def page_dependency_entries(
    page_ctx: PageContext,
    component: BaseComponent | object,
    state_index: dict[str, Path],
    hasher: Callable[[str], FileEntry | None],
    files: dict[str, FileEntry],
    root: Path | None = None,
    sources: PageSources | None = None,
    classes: set[type] | None = None,
) -> list[str]:
    """Record a page's dependency set into the manifest file table.

    Args:
        page_ctx: The compiled page context.
        component: The page's component/callable.
        state_index: The state-context identifier -> file index.
        hasher: A memoized path -> :func:`file_entry` function.
        files: The manifest file table, extended in place.
        root: Project root. Defaults to cwd.
        sources: The source index shared by this set of pages.
        classes: Collected page classes, extended here with classes in memo bodies.

    Returns:
        The sorted dependency paths, including missing files (the page's ``deps``).
    """
    deps = sorted(
        page_dependency_files(page_ctx, component, state_index, root, sources, classes)
    )
    for path in deps:
        if path != VOLATILE_DEP:
            entry = hasher(path)
            files[path] = ABSENT_ENTRY if entry is None else entry
    return deps
