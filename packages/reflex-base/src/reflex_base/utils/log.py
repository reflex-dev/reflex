"""Standard-library logging pipeline with rich rendering and JSON output.

Reflex modules log through plain ``logging.getLogger(__name__)`` loggers.
When this module first loads (``reflex_base.utils.console`` imports it at
module scope, so that happens the moment reflex does anything) :func:`bootstrap`
parents every workspace package logger (``reflex_base``, ``reflex_cli``,
``reflex_components_*``) under the single ``reflex`` logger, so downstream
code tunes all reflex logging in one place
(``logging.getLogger("reflex")``) or per package, with standard stdlib APIs.

Handlers attach only in *managed* mode, i.e. when running under the reflex
CLI (or one of its worker subprocesses, which inherit the marker through the
environment). The sinks are: a rich-rendering console handler (colored, same
look as the legacy ``console`` helpers), a JSON-lines handler for machine
consumption (``REFLEX_LOG_JSON`` / ``--json``), and an optional file handler
(``REFLEX_ENABLE_FULL_LOGGING`` / ``REFLEX_LOG_FILE``). Outside the CLI no
sink is attached: records propagate to the root logger and the application's
own logging configuration (or ``logging.lastResort``) applies. Only the rich
console sink renders markup, so until the sinks attach a
:class:`_PlainTextHandler` on the ``reflex`` logger strips it from the records
that opted into it (``extra={"rich": True}``) on their way to the application.
"""

from __future__ import annotations

import contextlib
import datetime
import functools
import json
import logging
import os
import shutil
import sys
import time
import zipimport
from collections.abc import Generator
from pathlib import Path
from types import FrameType, ModuleType
from typing import TYPE_CHECKING, Any, cast

from rich.console import Console
from rich.errors import MarkupError
from rich.markup import escape
from rich.text import Text

from reflex_base import otel
from reflex_base.constants import LogLevel
from reflex_base.constants.base import Reflex
from reflex_base.utils.decorator import once

if TYPE_CHECKING:
    from collections.abc import Hashable, Iterator
    from typing import TextIO

# Level between INFO and WARNING for user-facing success messages.
SUCCESS = 25
logging.addLevelName(SUCCESS, "SUCCESS")

# Package-root loggers reparented under the top-level ``reflex`` logger.
# Every distribution that logs needs its root here: loggers do not propagate
# across the ``reflex_*`` top-level names, so an omitted root escapes the
# hierarchy entirely (no level gating, no reflex sinks, no file capture).
PACKAGE_LOGGER_NAMES = (
    "reflex_base",
    "reflex_cli",
    "reflex_components_core",
    "reflex_components_dataeditor",
    "reflex_components_lucide",
    "reflex_components_plotly",
    "reflex_components_react_player",
    "reflex_otel",
    "reflex_build_sdk",
    "reflex_workflow",
)

# The extra that names a record's event: the OTLP event_name of the record the
# reflex-otel log bridge exports. Like any other extra, it is also a key of the
# --json line and an attribute of the exported record.
EVENT_NAME_EXTRA = "otel.event.name"

# Loggers whose records the terminal sinks show only at --loglevel debug,
# whatever their level: each writes one record per unit of work, for a log
# pipeline (which sees it at its own level) more than for a terminal.
_TERMINAL_DEBUG_LOGGERS = frozenset({"reflex_workflow.attempts"})

# The single logger the reflex sinks attach to; parent of every package logger.
_REFLEX_LOGGER = logging.getLogger("reflex")

# Marker inherited by worker subprocesses: handlers attach only when running
# under the reflex CLI. Read with os.environ so bootstrap stays import-light.
_MANAGED_ENV_VAR = "REFLEX_MANAGED_LOGGING"
_RICH_KWARGS_FIELD = "rich_kwargs"

# Fields every stdlib record carries, plus the ones a Formatter adds.
_STDLIB_FIELDS = frozenset(
    vars(logging.LogRecord("", logging.NOTSET, "", 0, "", (), None))
) | {"message", "asctime"}
# Rendering hints for the terminal sinks, meaningless anywhere else.
_RENDERING_FIELDS = frozenset({
    "rich",
    _RICH_KWARGS_FIELD,
    "progress",
    "end",
    "dedupe",
    "dedupe_key",
})
_NOT_EXTRAS = _STDLIB_FIELDS | _RENDERING_FIELDS

# Consoles for pretty printing (shared with reflex_base.utils.console).
_console = Console(highlight=False)
_console_stderr = Console(stderr=True, highlight=False)

# Console that renders nowhere, backing interactive rich features in JSON mode.
_quiet_console = Console(quiet=True)

# Whether stdout carries a machine-readable document rather than human output.
_stdout_reserved = False

# The current log level.
_log_level = LogLevel.INFO

# Formatter kept only for its exception rendering, which is stateless.
_EXC_FORMATTER = logging.Formatter()

# (style, prefix) per level for the rich console sink.
_LEVEL_STYLES: dict[int, tuple[str, str]] = {
    logging.DEBUG: ("purple", "Debug: "),
    logging.INFO: ("cyan", "Info: "),
    SUCCESS: ("green", "Success: "),
    logging.WARNING: ("orange1", "Warning: "),
    logging.ERROR: ("red", ""),
    logging.CRITICAL: ("red", ""),
}

# Style and prefix for records carrying ``kind="deprecation"``.
DEPRECATION_STYLE = ("yellow", "DeprecationWarning: ")


def style_for_level(levelno: int) -> tuple[str, str]:
    """Resolve the rich style and message prefix for a log level.

    Args:
        levelno: The stdlib logging level number.

    Returns:
        A (style, prefix) tuple.
    """
    levelno = min(logging.CRITICAL, max(logging.DEBUG, levelno))
    # Round down to the nearest known level.
    while levelno not in _LEVEL_STYLES:
        levelno -= 1
    return _LEVEL_STYLES[levelno]


def _style_for(record: logging.LogRecord) -> tuple[str, str]:
    """Resolve the rich style and message prefix for a record.

    Args:
        record: The log record being rendered.

    Returns:
        A (style, prefix) tuple.
    """
    if getattr(record, "kind", None) == "deprecation":
        return DEPRECATION_STYLE
    return style_for_level(record.levelno)


def strip_markup(msg: str) -> str:
    """Remove rich markup tags from a message.

    Emoji codes are left as written: in plain text ``user:id:5`` is far more
    often a key than an emoji.

    Args:
        msg: The message, possibly containing rich markup.

    Returns:
        The plain-text message.
    """
    if "[" not in msg:
        return msg
    try:
        return Text.from_markup(msg, emoji=False).plain
    except MarkupError:
        return msg


class _PlainTextHandler(logging.Handler):
    """Hand markup-enabled records to the application as plain text.

    Attached to the ``reflex`` logger while the reflex sinks are not. It
    prints nothing: it rewrites a record that opted into rich markup
    (``extra={"rich": True}``) to its plain-text message, with the opt-in
    cleared, before the record propagates to the handlers of the root logger.
    Those cannot render markup, and would print its tags and backslash escapes
    literally.

    It goes ahead of the handlers the ``reflex`` logger already has, so one an
    application attached before importing reflex gets plain text too. Handlers
    on a logger below ``reflex`` run before this one and still see the markup.
    A ``logging.config.dictConfig`` that configures the ``reflex`` logger
    itself removes this handler along with the logger's others.
    """

    def handle(self, record: logging.LogRecord) -> bool:
        """Strip a record's markup, then let it carry on to other handlers.

        Args:
            record: The log record, rewritten in place.

        Returns:
            False, since nothing is emitted here.
        """
        # Logger.callHandlers does not guard this call, and the handler is
        # attached in every process outside the CLI, so nothing here may raise
        # into the caller's logging call.
        try:
            if getattr(record, "rich", False):
                try:
                    message = record.getMessage()
                except Exception:
                    # The args do not fit the message. The handler that formats
                    # the record reports that through its own handleError, as
                    # it does for a record without markup, so reporting it here
                    # as well would print the error twice.
                    pass
                else:
                    record.msg = strip_markup(message)
                    record.args = ()
                    record.rich = False
            self._fall_back_to_last_resort(record)
        except Exception:
            self.handleError(record)
        return False

    def _fall_back_to_last_resort(self, record: logging.LogRecord):
        """Print a record the way Python would if this handler were not attached.

        A logger hierarchy with any handler skips ``logging.lastResort``, so
        this handler would otherwise swallow the warnings an app without
        logging set up sees on stderr. A handler that declares it is standing
        aside (``emitting`` is False, as on the reflex-otel log bridge outside
        the CLI) prints nothing either, and leaves the fallback to this one.

        Args:
            record: The log record.
        """
        logger: logging.Logger | None = logging.getLogger(record.name)
        while logger is not None:
            for handler in logger.handlers:
                if handler is not self and getattr(handler, "emitting", True):
                    return
            logger = logger.parent if logger.propagate else None
        last_resort = logging.lastResort
        if last_resort is not None and record.levelno >= last_resort.level:
            last_resort.handle(record)


# Attached to the ``reflex`` logger whenever the reflex sinks are not.
_PLAIN_TEXT_HANDLER = _PlainTextHandler()


def _attach_plain_text_handler():
    """Put the plain-text handler first among the ``reflex`` logger's handlers.

    A logger calls its handlers in order, and an application may have attached
    its own to the ``reflex`` logger before this module loaded (a server's
    ``--log-config``, or logging set up at the top of its entry point).
    ``Logger.addHandler`` only appends, which would leave those ahead of the
    handler and reading the markup.
    """
    handlers = _REFLEX_LOGGER.handlers
    if handlers[:1] != [_PLAIN_TEXT_HANDLER]:
        _REFLEX_LOGGER.removeHandler(_PLAIN_TEXT_HANDLER)
        handlers.insert(0, _PLAIN_TEXT_HANDLER)


class DedupeFilter(logging.Filter):
    """Drop repeat records that opted into deduplication."""

    def __init__(self):
        """Initialize the filter with an empty seen-set."""
        super().__init__()
        # Hashes only, so deduped messages are not retained for the process
        # lifetime.
        self.seen: set[int] = set()

    def register(self, key: Hashable) -> bool:
        """Record a dedupe key, reporting whether it is new.

        Args:
            key: A hashable dedupe key.

        Returns:
            True the first time the key is seen, False afterwards.
        """
        hashed = hash(key)
        if hashed in self.seen:
            return False
        self.seen.add(hashed)
        return True

    def filter(self, record: logging.LogRecord) -> bool:
        """Decide whether a record should be emitted.

        Args:
            record: The log record.

        Returns:
            False if an identical record was already emitted with dedupe set.
        """
        key = getattr(record, "dedupe_key", None)
        if key is None:
            if not getattr(record, "dedupe", False):
                return True
            key = (record.levelno, record.getMessage())
        return self.register(key)


class RichConsoleHandler(logging.Handler):
    """Render log records with rich, matching the legacy console look."""

    def emit(self, record: logging.LogRecord):
        """Print a record to the terminal.

        Args:
            record: The log record.
        """
        try:
            style, prefix = _style_for(record)
            console = (
                _console_stderr if record.levelno >= logging.ERROR else human_console()
            )
            # Records may carry a rich Progress to print through, so the
            # message lands above an active progress bar.
            progress = getattr(record, "progress", None)
            if progress is not None:
                console = progress.console
            end = getattr(record, "end", "\n")
            # Markup is opt-in per record (``extra={"rich": True}``); plain
            # messages keep their literal brackets.
            markup = bool(getattr(record, "rich", False))
            print_kwargs = {
                "style": style,
                "end": end,
                "markup": markup,
                **getattr(record, _RICH_KWARGS_FIELD, {}),
            }
            console.print(f"{prefix}{record.getMessage()}", **print_kwargs)
            if record.exc_info and record.exc_info[0] is not None:
                # Tracebacks may contain user data; never parse them as markup.
                # Never word-wrap them either: wrapping breaks file paths.
                console.print(
                    self.format_exception(record),
                    style=style,
                    markup=False,
                    soft_wrap=True,
                )
        except Exception:
            self.handleError(record)

    def format_exception(self, record: logging.LogRecord) -> str:
        """Format a record's exception info as text.

        Args:
            record: The log record with exc_info set.

        Returns:
            The formatted traceback.
        """
        return _EXC_FORMATTER.formatException(record.exc_info)  # pyright: ignore[reportArgumentType]


def _write_json(payload: dict, *, stderr: bool):
    """Write one JSON record to the output stream.

    A record written inside an OpenTelemetry span also carries the span's
    ``trace_id``, ``span_id`` and ``trace_flags``.

    Args:
        payload: The record fields.
        stderr: Whether the record targets stderr.
    """
    if (ids := otel.trace_fields()) is not None:
        payload.update(ids)
    stream = sys.stderr if stderr or _stdout_reserved else sys.stdout
    stream.write(json.dumps(payload, default=str) + "\n")
    stream.flush()


def record_extras(record: logging.LogRecord) -> Iterator[tuple[str, Any]]:
    """Iterate over the extras a record carries for whoever reads it.

    Args:
        record: The log record.

    Yields:
        Each extra that is set, as a (name, value) pair, leaving out the fields
        every record has and the terminal sinks' rendering hints.
    """
    for key, value in vars(record).items():
        if key not in _NOT_EXTRAS and value is not None:
            yield key, value


def is_reflex_logger(name: str) -> bool:
    """Check whether a logger is one of Reflex's own.

    Args:
        name: The logger's name.

    Returns:
        Whether it is ``reflex`` or below it, or below one of the package roots
        reparented under it (:data:`PACKAGE_LOGGER_NAMES`).
    """
    root = name.partition(".")[0]
    return root == "reflex" or root in PACKAGE_LOGGER_NAMES


class JsonHandler(logging.Handler):
    """Emit one JSON object per record for machine consumption.

    A record of one of Reflex's own loggers (:func:`is_reflex_logger`) also
    carries its extras (:func:`record_extras`) after the canonical keys, which
    win over an extra of the same name. Records of other loggers routed here,
    such as Granian's, keep the canonical keys only.
    """

    def emit(self, record: logging.LogRecord):
        """Write a record as a JSON line to stdout or stderr.

        Args:
            record: The log record.
        """
        try:
            message = record.getMessage()
            if getattr(record, "rich", False):
                message = strip_markup(message)
            payload = {
                "timestamp": datetime.datetime.fromtimestamp(
                    record.created, tz=datetime.UTC
                ).isoformat(),
                "level": logging.getLevelName(record.levelno).lower(),
                "logger": record.name,
                "message": message,
                # Records may carry an explicit location (e.g. deprecations
                # point at the user call site, not the framework frame).
                "location": getattr(record, "location", None)
                or f"{record.pathname}:{record.lineno}",
                "pid": record.process,
            }
            if is_reflex_logger(record.name):
                for key, value in record_extras(record):
                    payload.setdefault(key, value)
            if record.exc_info and record.exc_info[0] is not None:
                payload["exception"] = _EXC_FORMATTER.formatException(
                    record.exc_info  # pyright: ignore[reportArgumentType]
                )
            _write_json(payload, stderr=record.levelno >= logging.ERROR)
        except Exception:
            self.handleError(record)


class _FileFormatter(logging.Formatter):
    """Formatter that removes rich markup from markup-enabled messages."""

    def format(self, record: logging.LogRecord) -> str:
        """Format a record, stripping markup from records that opted into it.

        Args:
            record: The log record.

        Returns:
            The formatted line.
        """
        if not getattr(record, "rich", False):
            return super().format(record)
        msg, args = record.msg, record.args
        try:
            record.msg = strip_markup(record.getMessage())
            record.args = ()
            return super().format(record)
        finally:
            record.msg, record.args = msg, args


def _log_file_path() -> Path:
    """Resolve the path of the full-logging file.

    Returns:
        The log file path (parent directory created).
    """
    from reflex_base.environment import environment

    if not (log_file := environment.REFLEX_LOG_FILE.get()):
        subseconds = int((time.time() % 1) * 1000)
        timestamp = time.strftime("%Y-%m-%d_%H-%M-%S") + f"_{subseconds:03d}"
        log_file = Reflex.DIR / "logs" / (timestamp + ".log")
    log_file.parent.mkdir(parents=True, exist_ok=True)
    return log_file


@once
def _file_handler() -> logging.FileHandler:
    """Create the full-logging file handler.

    The file is truncated up front and the handler opened in append mode:
    appended writes land atomically at the end of the file, and a closed
    handler reopens on the next record — the stdlib refuses to reopen only
    ``mode="w"`` handlers. Both matter in granian workers, whose post-fork
    ``logging.config.dictConfig`` closes every fork-inherited handler.

    Returns:
        A file handler writing every record with markup stripped.
    """
    path = _log_file_path()
    path.write_bytes(b"")
    handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    handler.setFormatter(
        _FileFormatter("[{asctime}] {levelname}: {message}", style="{")
    )
    return handler


@contextlib.contextmanager
def log_file_stream() -> Generator[TextIO]:
    """Return the live stream of the full-logging file, reopening if needed.

    An external ``logging.config.dictConfig`` (granian runs one in each
    worker process) closes every existing handler; reopen the file in append
    mode rather than handing writers a dead stream.

    Yields:
        The writable stream of the full-logging file.
    """
    handler = _file_handler()
    handler.acquire()
    try:
        stream = handler.stream
        if stream is None:
            # FileHandler._open is private stdlib API, but it is the only way
            # to reopen the file with the handler's own mode/encoding, and
            # FileHandler.emit itself reopens a closed handler the same way.
            stream = handler.stream = handler._open()
        yield cast("TextIO", stream)
    finally:
        handler.release()


class _LogFileStreamProxy:
    """Writable file-like object always targeting the live log-file stream.

    Long-lived writers (the legacy console file writer) hold this proxy
    instead of a raw stream, so they stay valid when an external logging
    re-config closes the file handler and the pipeline reopens it.
    """

    __slots__ = ()

    def write(self, text: str) -> int:
        """Write to the current log-file stream.

        Args:
            text: The text to write.

        Returns:
            The number of characters written.
        """
        with log_file_stream() as stream:
            return stream.write(text)

    def flush(self):
        """Flush the current log-file stream."""
        with log_file_stream() as stream:
            stream.flush()

    def isatty(self) -> bool:
        """Report that the log file is not a terminal.

        Returns:
            False.
        """
        return False


_LOG_FILE_PROXY = _LogFileStreamProxy()


def log_file_proxy() -> TextIO:
    """Return a stable writable proxy for the full-logging file.

    Returns:
        A file-like object resolving the live stream on every write.
    """
    return cast("TextIO", _LOG_FILE_PROXY)


def _shown_on_terminal(record: logging.LogRecord) -> bool:
    """Check whether the terminal sinks show a record at the CLI log level.

    Args:
        record: The log record, which already passed the handler's level.

    Returns:
        False for a record of a logger in ``_TERMINAL_DEBUG_LOGGERS`` unless the
        CLI log level is DEBUG or below; True for any other record.
    """
    return (
        record.name not in _TERMINAL_DEBUG_LOGGERS
        or _log_level.to_logging_level() <= logging.DEBUG
    )


@once
def _console_handler() -> RichConsoleHandler:
    """Create the rich console handler.

    Returns:
        The handler, with the terminal and dedupe filters attached.
    """
    handler = RichConsoleHandler()
    # Ahead of the dedupe filter, so a hidden record never marks its key seen.
    handler.addFilter(_shown_on_terminal)
    handler.addFilter(_dedupe_filter())
    return handler


@once
def _json_handler() -> JsonHandler:
    """Create the JSON-lines handler.

    Returns:
        The handler, with the terminal and dedupe filters attached.
    """
    handler = JsonHandler()
    handler.addFilter(_shown_on_terminal)
    handler.addFilter(_dedupe_filter())
    return handler


@once
def _dedupe_filter() -> DedupeFilter:
    """Create the shared dedupe filter.

    Returns:
        The dedupe filter used by the console and JSON handlers.
    """
    return DedupeFilter()


def is_json_mode() -> bool:
    """Check whether logs should be emitted as JSON records.

    Returns:
        True if REFLEX_LOG_JSON is enabled.
    """
    from reflex_base.environment import environment

    return environment.REFLEX_LOG_JSON.get()


def reserve_stdout(reserved: bool = True):
    """Reserve stdout for a machine-readable document.

    A command that writes structured output (``--json``) owns stdout for the
    duration, so every human-readable message -- log records, tables, spinners
    -- renders to stderr instead and cannot land in the middle of the document.

    Args:
        reserved: Whether stdout carries data rather than human output.
    """
    global _stdout_reserved
    _stdout_reserved = reserved


def is_stdout_reserved() -> bool:
    """Check whether stdout is reserved for a machine-readable document.

    Returns:
        True if human-readable output has to go to stderr.
    """
    return _stdout_reserved


def human_console() -> Console:
    """Get the console human-readable output renders to.

    Returns:
        The stderr console while stdout is reserved, the stdout one otherwise.
    """
    return _console_stderr if _stdout_reserved else _console


def set_json_mode(enabled: bool):
    """Enable or disable machine-readable JSON log output.

    Sets the environment variable so subprocesses inherit the mode, then
    re-attaches the sinks (in managed mode; outside the CLI no sink exists).

    Args:
        enabled: Whether to emit JSON records.
    """
    from reflex_base.environment import environment

    environment.REFLEX_LOG_JSON.set(enabled)
    if is_managed_mode():
        configure()


def dedupe_once(key: Hashable) -> bool:
    """Register a dedupe key, reporting whether it is new.

    Args:
        key: A hashable dedupe key.

    Returns:
        True the first time the key is seen, False afterwards.
    """
    return _dedupe_filter().register(key)


def emit_json_print(
    msg: str,
    *,
    level: str = "info",
    dedupe: bool = False,
    stderr: bool = False,
    **fields,
):
    """Emit a plain console message as a JSON record.

    Used by ``console.print`` in JSON mode so the output stream stays
    machine-readable. Not routed through a logger: plain prints are not
    level-gated.

    Args:
        msg: The message.
        level: The severity to report, matching the calling console helper.
        dedupe: If True, suppress repeats of the same message.
        stderr: Whether the message targets stderr.
        fields: Extra fields to include in the record.
    """
    if dedupe and not dedupe_once(("print", msg)):
        return
    _write_json(
        {
            # Extras first: the canonical fields below always win.
            **fields,
            "timestamp": datetime.datetime.now(tz=datetime.UTC).isoformat(),
            "level": level,
            "logger": "reflex.console",
            "message": strip_markup(msg),
            "pid": os.getpid(),
        },
        stderr=stderr,
    )


_configured = False
_configured_json_mode: bool | None = None
_configured_full_logging: bool | None = None
_active_file_handler: logging.FileHandler | None = None


def is_managed_mode() -> bool:
    """Check whether this process runs under the reflex CLI.

    Returns:
        True if the reflex CLI (or a worker it spawned) owns log rendering.
    """
    return os.environ.get(_MANAGED_ENV_VAR) == "true"


def enable_managed_logging():
    """Mark this process (and its subprocesses) as CLI-managed and attach sinks.

    Called from the reflex CLI entry point. Worker subprocesses inherit the
    marker through the environment and attach their sinks through
    ensure_configured() once configuration is loaded.
    """
    os.environ[_MANAGED_ENV_VAR] = "true"
    configure()


def bootstrap():
    """Parent the package loggers under the top-level ``reflex`` logger.

    Runs at the bottom of this module, so importing the pipeline is enough to
    fix up the hierarchy. The manual parent assignment is permanent: the
    logging manager only fixes up parents when it creates a logger, and
    loggers created later under a package root chain to the existing root.
    Sinks are never attached here: that needs :mod:`reflex_base.environment`
    (and with it the component tree), which is not safe to import from
    within this module's own import. Managed processes attach them through
    :func:`enable_managed_logging` (the CLI) or :func:`ensure_configured`
    (workers, from ``get_config``). Until then the :class:`_PlainTextHandler`
    attached here keeps rich markup out of the application's handlers.
    """
    _attach_plain_text_handler()
    for name in PACKAGE_LOGGER_NAMES:
        child = logging.getLogger(name)
        child.parent = _REFLEX_LOGGER
        # Re-set the level a logger already has: that leaves an application's
        # own configuration untouched while clearing the isEnabledFor caches,
        # which reparenting alone does not do.
        child.setLevel(child.level)


def configure():
    """Attach the reflex sinks to the top-level ``reflex`` logger.

    Idempotent: handler instances are cached and re-attached, never stacked.
    Propagation to the root logger is cut while the sinks are attached, so an
    application-side ``basicConfig`` cannot double-emit reflex records or
    break the ``--json`` only-JSON output contract. The
    :class:`_PlainTextHandler` is detached, since the sinks handle markup
    themselves.

    The terminal sink filters at the CLI log level itself, and the logger
    passes the lowest level any of its handlers sets, so a handler attached
    with a lower level of its own (the OpenTelemetry log bridge) receives
    records the terminal does not print.
    """
    global \
        _active_file_handler, \
        _configured, \
        _configured_full_logging, \
        _configured_json_mode
    from reflex_base.environment import environment

    json_mode = environment.REFLEX_LOG_JSON.get()
    sink, other = (
        (_json_handler(), _console_handler())
        if json_mode
        else (_console_handler(), _json_handler())
    )
    cli_level = _log_level.to_logging_level()
    sink.setLevel(cli_level)
    full_logging = environment.REFLEX_ENABLE_FULL_LOGGING.get()
    file_handler = _active_file_handler
    if full_logging:
        file_handler = _active_file_handler = _file_handler()
    # addHandler/removeHandler are no-ops when the handler is already in the
    # desired state, so no membership checks are needed here.
    _REFLEX_LOGGER.propagate = False
    _REFLEX_LOGGER.removeHandler(_PLAIN_TEXT_HANDLER)
    _REFLEX_LOGGER.removeHandler(other)
    _REFLEX_LOGGER.addHandler(sink)
    if file_handler is not None:
        if full_logging:
            _REFLEX_LOGGER.addHandler(file_handler)
        else:
            _REFLEX_LOGGER.removeHandler(file_handler)
    _REFLEX_LOGGER.setLevel(
        min([
            logging.DEBUG if full_logging else cli_level,
            *(h.level for h in _REFLEX_LOGGER.handlers if h.level > logging.NOTSET),
        ])
    )
    _configured = True
    _configured_full_logging = full_logging
    _configured_json_mode = json_mode


def ensure_configured():
    """Attach the sinks in managed mode if that has not happened yet.

    Outside the CLI this is a no-op: no sink is attached and records
    propagate to the root logger for the application to handle.
    """
    if not is_managed_mode():
        return
    from reflex_base.environment import environment

    json_mode = environment.REFLEX_LOG_JSON.get()
    full_logging = environment.REFLEX_ENABLE_FULL_LOGGING.get()
    expected_sink = _json_handler() if json_mode else _console_handler()
    if (
        not _configured
        or _configured_json_mode != json_mode
        or _configured_full_logging != full_logging
        or expected_sink not in _REFLEX_LOGGER.handlers
    ):
        configure()


def _reset():
    """Detach the sinks and restore library mode (test teardown helper)."""
    global \
        _configured, \
        _configured_full_logging, \
        _configured_json_mode, \
        _stdout_reserved
    _stdout_reserved = False
    for handler in (_console_handler(), _json_handler(), _active_file_handler):
        if handler is not None:
            _REFLEX_LOGGER.removeHandler(handler)
    _attach_plain_text_handler()
    _REFLEX_LOGGER.propagate = True
    _REFLEX_LOGGER.setLevel(logging.NOTSET)
    _configured = False
    _configured_full_logging = None
    _configured_json_mode = None


def set_log_level(log_level: LogLevel | None):
    """Set the log level.

    Args:
        log_level: The log level to set.

    Raises:
        TypeError: If the log level is not a LogLevel enum value.
    """
    if log_level is None:
        return
    if not isinstance(log_level, LogLevel):
        msg = f"log_level must be a LogLevel enum value, got {log_level} of type {type(log_level)} instead."
        raise TypeError(msg)
    global _log_level
    if log_level != _log_level:
        # Set the loglevel persistently for subprocesses.
        os.environ["REFLEX_LOGLEVEL"] = log_level.value
    _log_level = log_level
    if is_managed_mode():
        configure()
    else:
        # Library mode: adjust the level like any stdlib API would, but never
        # attach handlers behind the application's back.
        _REFLEX_LOGGER.setLevel(log_level.to_logging_level())


def get_log_level() -> LogLevel:
    """Get the current log level.

    Returns:
        The current log level.
    """
    return _log_level


def is_debug() -> bool:
    """Check if the log level is debug.

    Returns:
        True if the log level is debug.
    """
    return _log_level <= LogLevel.DEBUG


@contextlib.contextmanager
def timing(logger: logging.Logger, msg: str) -> Iterator[None]:
    """Time a block of code and log the duration at debug level.

    Args:
        logger: The logger to emit the timing record on.
        msg: The message to display.

    Yields:
        None.
    """
    start = time.time()
    try:
        yield
    finally:
        logger.debug("[timing] %s: %.2fs", msg, time.time() - start)


def _component_package_names() -> list[str]:
    """List the component packages split out of reflex, e.g. reflex_components_core, on sys.path.

    Returns:
        The package names, each once.
    """
    import pkgutil

    prefix = "reflex_components_"
    names: dict[str, None] = {}
    for entry in sys.path:
        importer = pkgutil.get_importer(entry)
        if isinstance(importer, zipimport.zipimporter):
            # From Python 3.13, importlib.invalidate_caches() drops the archive's
            # cached directory, which pkgutil reads without refilling; a lookup
            # through the importer refills it.
            importer.find_spec(prefix)
        try:
            names.update(
                (info.name, None)
                for info in pkgutil.iter_modules([entry])
                if info.name.startswith(prefix)
            )
        except KeyError:
            # zipimport caches no directory for an archive it cannot read.
            continue
    return list(names)


@once
def _exclude_paths_from_frame_info() -> list[Path]:
    import importlib.util

    import click
    import granian
    import socketio
    import typing_extensions

    import reflex_base

    try:
        import reflex as rx
    except ImportError:
        rx = None

    # Exclude utility modules that should never be the source of deprecated reflex usage.
    exclude_modules: list[ModuleType | None] = [
        click,
        rx,
        typing_extensions,
        socketio,
        granian,
        reflex_base,
    ]

    modules_paths = [file for m in exclude_modules if m and (file := m.__file__)] + [
        spec.origin
        for m in [
            *sys.builtin_module_names,
            *sys.stdlib_module_names,
            *_component_package_names(),
        ]
        if (spec := importlib.util.find_spec(m)) and spec.origin
    ]
    exclude_roots = [
        p.parent.resolve() if (p := Path(file)).name == "__init__.py" else p.resolve()
        for file in modules_paths
    ]
    # Specifically exclude the reflex cli module.
    if reflex_bin := shutil.which(b"reflex"):
        exclude_roots.append(Path(reflex_bin.decode()))

    return exclude_roots


@functools.cache
def _is_framework_filename(filename: str) -> bool:
    """Check if a code filename belongs to an excluded framework/stdlib root.

    Cached per filename: module file locations do not move within a process,
    but resolving a path and comparing it against every exclude root is far
    too expensive to repeat for each frame on every deprecation check.

    Args:
        filename: The ``co_filename`` of a frame's code object.

    Returns:
        Whether the file lives under one of the excluded framework roots.
    """
    # Generated code carries a pseudo-name rather than a path: `<string>` for
    # `exec` and a dataclass's generated `__init__`, `<frozen ...>` for the
    # import machinery. Neither is a user call site, and treating one as a path
    # would resolve it against the cwd, so whether it counted as framework code
    # would depend on where the app was started from. Other bracketed names are
    # left alone on purpose: `<stdin>` and an `<ipython-input-N-...>` cell are
    # exactly where an interactive user would look for their own call.
    if filename == "<string>" or filename.startswith("<frozen "):
        return True
    frame_path = Path(filename).resolve()
    return any(
        frame_path.is_relative_to(root) for root in _exclude_paths_from_frame_info()
    )


def _get_first_non_framework_frame() -> FrameType | None:
    frame = sys._getframe()
    while frame := frame and frame.f_back:
        if not _is_framework_filename(frame.f_code.co_filename):
            break
    return frame


_deprecation_logger = logging.getLogger("reflex.deprecation")


def deprecate(
    *,
    feature_name: str,
    reason: str = "",
    deprecation_version: str = "",
    removal_version: str,
    dedupe: bool = True,
    **kwargs,
):
    """Log a deprecation warning.

    Args:
        feature_name: The feature to deprecate.
        reason: The reason for deprecation, left out of the message when empty.
        deprecation_version: The version the feature was deprecated, left out of the message when empty.
        removal_version: The version the deprecated feature will be removed
        dedupe: If True, suppress multiple warnings of the same deprecation.
        kwargs: Legacy Rich print kwargs for the console sink. Unless
            ``markup=False`` is among them the reason is rich markup; the
            feature name and the call site are always text.
    """
    dedupe_key = feature_name
    loc = ""
    user_location = None

    # See if we can find where the deprecation exists in "user code"
    origin_frame = _get_first_non_framework_frame()
    if origin_frame is not None:
        filename = Path(origin_frame.f_code.co_filename)
        cwd = Path.cwd()
        if filename.is_relative_to(cwd):
            filename = filename.relative_to(cwd)
        user_location = f"{filename}:{origin_frame.f_lineno}"
        loc = f" ({user_location})"
        dedupe_key = f"{dedupe_key} {loc}"

    # Claim the key up front so repeat warnings skip formatting and emission
    # entirely, rather than building a record for the filter to drop.
    if dedupe and not dedupe_once(f"deprecation:{dedupe_key}"):
        return

    since = f" in version {deprecation_version}" if deprecation_version else ""
    reason = reason.rstrip(".").lstrip(". ")
    markup = kwargs.get("markup", True)
    # The name and the call site are data: read as markup, ``list[str]`` or a
    # ``[slug]`` directory would be taken for a tag and dropped.
    name, where = (escape(feature_name), escape(loc)) if markup else (feature_name, loc)
    msg = (
        f"{name} has been deprecated{since}. "
        f"{reason + '. ' if reason else ''}"
        f"It will be completely removed in {removal_version}.{where}"
    )
    _deprecation_logger.warning(
        msg,
        extra={
            "kind": "deprecation",
            "feature_name": feature_name,
            "deprecation_version": deprecation_version or None,
            "removal_version": removal_version,
            # Machine consumers need the user call site, not this frame.
            "location": user_location,
            "rich": markup,
            _RICH_KWARGS_FIELD: kwargs,
        },
    )


# Reparenting is permanent, so it happens the moment the pipeline loads —
# keeping ``import reflex`` itself free of this module (and rich).
bootstrap()
