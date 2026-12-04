"""Bridge the ``reflex`` logger to the OpenTelemetry logs pipeline.

Under the reflex CLI the ``reflex`` logger does not propagate to the root
logger, so a handler the SDK or ``opentelemetry-instrumentation-logging``
installs there never sees a Reflex record. The instrumentor attaches
:class:`ReflexLogHandler` to the ``reflex`` logger itself in that case.
"""

from __future__ import annotations

import logging
import time
import traceback
from typing import TYPE_CHECKING, Any

from opentelemetry._logs import LogRecord, SeverityNumber, get_logger
from opentelemetry.context import get_current
from reflex_base.utils.log import strip_markup

if TYPE_CHECKING:
    from opentelemetry._logs import Logger, LoggerProvider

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
        The code location, the exception when there is one, and the record's
        extras: Reflex's renamed, rendering hints and values that are not
        valid attribute values (a rich ``Progress``) dropped.
    """
    attrs: dict[str, Any] = {
        "code.file.path": record.pathname,
        "code.function.name": record.funcName,
        "code.line.number": record.lineno,
    }
    for key, value in vars(record).items():
        if key in _DROPPED_FIELDS or value is None or not _is_attribute_value(value):
            continue
        attrs[_RENAMED_FIELDS.get(key, key)] = value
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
    that span's trace and span ids.
    """

    def __init__(self, logger_provider: LoggerProvider | None = None):
        """Create the handler.

        Args:
            logger_provider: The provider to emit through. Defaults to the
                global provider.
        """
        super().__init__()
        self._logger_provider = logger_provider
        self._loggers: dict[str, Logger] = {}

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
