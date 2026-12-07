"""The OpenTelemetry logs API, under whichever name the installed release uses.

opentelemetry-api 1.46 renamed ``opentelemetry._logs`` to ``opentelemetry.logs``
and warns on the old name; releases before it have only the old one.
"""

from __future__ import annotations

try:
    from opentelemetry.logs import (  # pyright: ignore[reportMissingImports]
        Logger,
        LoggerProvider,
        LogRecord,
        NoOpLoggerProvider,
        SeverityNumber,
        get_logger,
        get_logger_provider,
    )
except ImportError:  # opentelemetry-api < 1.46
    from opentelemetry._logs import (
        Logger,
        LoggerProvider,
        LogRecord,
        NoOpLoggerProvider,
        SeverityNumber,
        get_logger,
        get_logger_provider,
    )

__all__ = [
    "LogRecord",
    "Logger",
    "LoggerProvider",
    "NoOpLoggerProvider",
    "SeverityNumber",
    "get_logger",
    "get_logger_provider",
]
