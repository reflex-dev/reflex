"""Bridge the ``reflex`` logger to the OpenTelemetry logs pipeline.

Under the reflex CLI the ``reflex`` logger does not propagate to the root
logger, so a handler the SDK or ``opentelemetry-instrumentation-logging``
installs there never sees a Reflex record. The instrumentor attaches
:class:`ReflexLogHandler` to the ``reflex`` logger itself, which emits only
while that logger does not propagate.
"""

from __future__ import annotations

import logging
import time
import traceback
from typing import TYPE_CHECKING, Any

from opentelemetry.context import get_current
from reflex_base.utils.log import DedupeFilter, is_managed_mode, strip_markup

from reflex_otel._logs_api import (
    LogRecord,
    SeverityNumber,
    get_logger,
    get_logger_provider,
)

if TYPE_CHECKING:
    from reflex_otel._logs_api import Logger, LoggerProvider

# Fields every stdlib record carries, plus the ones a Formatter adds; the
# bridge maps the useful ones (message, level, code location, exception).
_STDLIB_FIELDS = frozenset(
    vars(logging.LogRecord("", logging.NOTSET, "", 0, "", (), None))
) | {"message", "asctime"}
# Rendering hints for Reflex's terminal sinks, meaningless in a log pipeline.
_RENDERING_FIELDS = frozenset({
    "rich",
    "rich_kwargs",
    "progress",
    "end",
    "dedupe",
    "dedupe_key",
})
_DROPPED_FIELDS = _STDLIB_FIELDS | _RENDERING_FIELDS
# Extras Reflex itself attaches, renamed into its own attribute namespace.
_RENAMED_FIELDS = {
    "kind": "reflex.log.kind",
    "location": "reflex.log.location",
    "feature_name": "reflex.deprecation.feature_name",
    "deprecation_version": "reflex.deprecation.version",
    "removal_version": "reflex.deprecation.removal_version",
}
# OTel's severity text where it differs from the stdlib level name.
_SEVERITY_TEXT = {"WARNING": "WARN", "CRITICAL": "FATAL"}
_PRIMITIVES = (str, bool, int, float)
# How long a flush waits for the logger provider to export.
_FLUSH_TIMEOUT_MILLIS = 5000


def severity_number(levelno: int) -> SeverityNumber:
    """Map a stdlib level to an OpenTelemetry severity number.

    Each stdlib decade (DEBUG=10 ... CRITICAL=50) is one OTel band of four, so
    a custom level between two standard ones (Reflex's SUCCESS=25) lands in
    the band of the level below it, as the SDK's own handler maps it.

    Args:
        levelno: The stdlib level number.

    Returns:
        The severity number.
    """
    if levelno < logging.DEBUG:
        return SeverityNumber.UNSPECIFIED
    if levelno > logging.CRITICAL + 3:
        return SeverityNumber.FATAL4
    return SeverityNumber(4 * (levelno // 10) + 1 + min(levelno % 10, 3))


def _is_attribute_value(value: object) -> bool:
    """Check whether a value can be exported as an attribute as it is.

    Args:
        value: An extra from a log record.

    Returns:
        Whether it is a primitive or a list/tuple of primitives.
    """
    if isinstance(value, _PRIMITIVES):
        return True
    return isinstance(value, (list, tuple)) and all(
        isinstance(item, _PRIMITIVES) for item in value
    )


def attributes(record: logging.LogRecord) -> dict[str, Any]:
    """Build the OTel attributes of a record.

    Args:
        record: The log record.

    Returns:
        The record's extras (Reflex's renamed; rendering hints and values that
        are not valid attribute values, such as a rich ``Progress``, dropped),
        then its code location and the exception when there is one, which win
        over an extra of the same name.
    """
    attrs: dict[str, Any] = {
        _RENAMED_FIELDS.get(key, key): value
        for key, value in vars(record).items()
        if key not in _DROPPED_FIELDS
        and value is not None
        and _is_attribute_value(value)
    }
    attrs["code.file.path"] = record.pathname
    attrs["code.function.name"] = record.funcName
    attrs["code.line.number"] = record.lineno
    if record.exc_info and (exc_type := record.exc_info[0]) is not None:
        attrs["exception.type"] = exc_type.__qualname__
        if (exc := record.exc_info[1]) is not None:
            attrs["exception.message"] = str(exc)
        attrs["exception.stacktrace"] = "".join(
            traceback.format_exception(*record.exc_info)
        )
    return attrs


class ReflexLogHandler(logging.Handler):
    """Send ``reflex`` logger records to an OpenTelemetry logger provider.

    Each record is emitted on an OTel logger named after the record's stdlib
    logger, in the current context, so a record written inside a span carries
    that span's trace and span ids. Nothing is emitted while the logger the
    handler is attached to propagates, or outside the reflex CLI: the root
    logger's handlers see those records already, or the application routes
    them itself. That is checked per record, because the reflex CLI turns
    propagation off after ``opentelemetry-instrument`` may have instrumented.
    While silent, a record no other handler sees goes to
    ``logging.lastResort``, as it would without this handler.

    The level it exports is its own, ``INFO`` unless given, and independent of
    the CLI log level: the reflex CLI lowers the ``reflex`` logger to the
    lowest level any of its handlers sets, and the terminal filters at the CLI
    level itself. Records that opt into deduplication are exported once, as they are printed
    once; the handler keeps its own seen-set, because the terminal's filter
    marks a record seen as it passes and would drop it here.
    """

    def __init__(
        self,
        source: logging.Logger,
        logger_provider: LoggerProvider | None = None,
        level: int = logging.INFO,
    ):
        """Create the handler.

        Args:
            source: The logger the handler is attached to.
            logger_provider: The provider to emit through. Defaults to the
                global provider.
            level: The lowest level exported.
        """
        # Logger.callHandlers counts a handler even when it skips it for its
        # level, which then suppresses lastResort, so a silent bridge has to
        # see everything lastResort prints. An export level above that is
        # applied by a filter instead.
        last_resort = logging.lastResort
        # A NOTSET lastResort (a plain StreamHandler) prints everything; the
        # handler then takes 1, since NOTSET on the logger would mean inherit.
        super().__init__(
            level if last_resort is None else max(min(level, last_resort.level), 1)
        )
        self._source = source
        self._logger_provider = logger_provider
        self._loggers: dict[str, Logger] = {}
        self._export_level = level
        # Ahead of the dedupe filter, so a record dropped for its level never
        # marks its key as seen.
        self.addFilter(self._at_export_level)
        self.addFilter(DedupeFilter())

    def _at_export_level(self, record: logging.LogRecord) -> bool:
        """Check a record against the level the handler exports.

        Args:
            record: The log record.

        Returns:
            Whether the record is at or above the level the handler exports.
        """
        return record.levelno >= self._export_level

    @property
    def emitting(self) -> bool:
        """Whether the handler exports, rather than standing aside.

        Returns:
            True under the reflex CLI while the source logger does not propagate.
        """
        return not self._source.propagate and is_managed_mode()

    def flush(self) -> None:
        """Export the records the logger provider still holds."""
        self.force_flush()

    def force_flush(self, timeout_millis: int = _FLUSH_TIMEOUT_MILLIS) -> None:
        """Export the records the logger provider still holds, within a timeout.

        ``reflex_base.otel.flush`` calls it before a worker exits without
        running ``atexit``, where a batch processor would drop what it queues.

        Args:
            timeout_millis: How long to wait for the provider to export.
        """
        provider = self._logger_provider or get_logger_provider()
        force_flush = getattr(provider, "force_flush", None)
        if force_flush is not None:
            force_flush(timeout_millis=timeout_millis)

    def _logger(self, name: str) -> Logger:
        """Get the OTel logger for a stdlib logger name, created once.

        Args:
            name: The stdlib logger name.

        Returns:
            The OTel logger.
        """
        logger = self._loggers.get(name)
        if logger is None:
            logger = self._loggers[name] = get_logger(
                name, logger_provider=self._logger_provider
            )
        return logger

    def _fall_back_to_last_resort(self, record: logging.LogRecord):
        """Print a record the way Python would if this handler were not attached.

        A logger hierarchy with any handler skips ``logging.lastResort``, so a
        silent bridge would swallow the warnings an app without logging set up
        sees on stderr.

        Args:
            record: The log record.
        """
        logger: logging.Logger | None = logging.getLogger(record.name)
        while logger is not None:
            if any(handler is not self for handler in logger.handlers):
                return
            logger = logger.parent if logger.propagate else None
        last_resort = logging.lastResort
        if last_resort is not None and record.levelno >= last_resort.level:
            last_resort.handle(record)

    def handle(self, record: logging.LogRecord) -> bool:
        """Export a record, or stand aside while the bridge is silent.

        Args:
            record: The log record.

        Returns:
            Whether the record was exported.
        """
        if not self.emitting:
            self._fall_back_to_last_resort(record)
            return False
        return bool(super().handle(record))

    def emit(self, record: logging.LogRecord):
        """Translate a record and emit it to the logs pipeline.

        Args:
            record: The log record.
        """
        try:
            message = record.getMessage()
            if getattr(record, "rich", False):
                message = strip_markup(message)
            self._logger(record.name).emit(
                LogRecord(
                    # Seconds since the epoch, as nanoseconds.
                    timestamp=int(record.created * 1e9),
                    observed_timestamp=time.time_ns(),
                    context=get_current(),
                    severity_text=_SEVERITY_TEXT.get(
                        record.levelname, record.levelname
                    ),
                    severity_number=severity_number(record.levelno),
                    body=message,
                    attributes=attributes(record),
                )
            )
        except Exception:
            self.handleError(record)


__all__ = ["ReflexLogHandler"]
