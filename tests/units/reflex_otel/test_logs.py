"""Tests for the bridge from the reflex logger to the OpenTelemetry logs pipeline."""

import atexit
import importlib.util
import logging
import os
import subprocess
import sys
import traceback
import warnings
from collections.abc import Callable, Generator

import pytest
from opentelemetry import trace
from opentelemetry._logs import LoggerProvider as APILoggerProvider
from opentelemetry._logs import NoOpLoggerProvider, SeverityNumber
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import (
    BatchLogRecordProcessor,
    SimpleLogRecordProcessor,
)
from opentelemetry.sdk.trace import TracerProvider
from reflex_base.constants import LogLevel
from reflex_base.utils import log
from reflex_otel import ReflexInstrumentor
from reflex_otel import instrumentor as instrumentor_module
from reflex_otel.logs import ReflexLogHandler, severity_number

try:
    from opentelemetry.sdk._logs import (
        LoggingHandler,  # pyright: ignore[reportAttributeAccessIssue]
    )
except ImportError:  # opentelemetry-sdk 1.46 removed the SDK's own handler.
    LoggingHandler = None

try:
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
except ImportError:  # opentelemetry-sdk 1.37 names it InMemoryLogExporter.
    from opentelemetry.sdk._logs.export import (
        InMemoryLogExporter as InMemoryLogRecordExporter,  # pyright: ignore[reportAttributeAccessIssue]
    )

REFLEX_LOGGER = logging.getLogger("reflex")


@pytest.fixture
def exporter() -> InMemoryLogRecordExporter:
    """An exporter that keeps what it is given.

    Returns:
        The exporter.
    """
    return InMemoryLogRecordExporter()


@pytest.fixture
def logger_provider(exporter: InMemoryLogRecordExporter) -> LoggerProvider:
    """A logger provider exporting each record to ``exporter`` as it is emitted.

    Args:
        exporter: The exporter.

    Returns:
        The provider.
    """
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    return provider


@pytest.fixture
def instrumentor() -> Generator[ReflexInstrumentor, None, None]:
    """The instrumentor, uninstrumented again afterwards.

    Yields:
        The instrumentor.
    """
    inst = ReflexInstrumentor()
    yield inst
    if inst._is_instrumented_by_opentelemetry:
        inst.uninstrument()


@pytest.fixture
def managed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure logging as the reflex CLI does: the reflex logger stops propagating."""
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    log.configure()


def _bridges() -> list[logging.Handler]:
    """The log bridges attached to the reflex logger.

    Returns:
        The handlers.
    """
    return [h for h in REFLEX_LOGGER.handlers if isinstance(h, ReflexLogHandler)]


@pytest.mark.usefixtures("managed")
def test_reflex_and_workflow_records_reach_the_logs_pipeline(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """Records of reflex.* and reflex_workflow.* loggers are exported in a CLI process."""
    tracer_provider = TracerProvider()
    instrumentor.instrument(
        tracer_provider=tracer_provider, logger_provider=logger_provider
    )
    assert REFLEX_LOGGER.propagate is False
    progress = object()
    with tracer_provider.get_tracer("test").start_as_current_span("work") as span:
        line = sys._getframe().f_lineno + 1
        logging.getLogger("reflex.state").warning(
            "[bold]state[/bold] %s",
            "lost",
            extra={
                "rich": True,
                "progress": progress,
                "dedupe": True,
                "kind": "deprecation",
                "feature_name": "f",
                "deprecation_version": "0.9",
                "removal_version": "1.0",
                "location": "app.py:3",
                "custom": 3,
                "tags": ["a", "b"],
                "unset": None,
                "code.line.number": 0,
            },
        )
        logging.getLogger("reflex_workflow.engine.execute").error("commit failed")

    (state_record, workflow_record) = exporter.get_finished_logs()
    context = span.get_span_context()

    assert state_record.instrumentation_scope is not None
    assert state_record.instrumentation_scope.name == "reflex.state"
    assert state_record.log_record.body == "state lost"
    assert state_record.log_record.severity_text == "WARN"
    assert state_record.log_record.severity_number == SeverityNumber.WARN
    assert state_record.log_record.trace_id == context.trace_id
    assert state_record.log_record.span_id == context.span_id
    assert dict(state_record.log_record.attributes or {}) == {
        "code.file.path": __file__,
        "code.function.name": (
            "test_reflex_and_workflow_records_reach_the_logs_pipeline"
        ),
        "code.line.number": line,
        "reflex.log.kind": "deprecation",
        "reflex.log.location": "app.py:3",
        "reflex.deprecation.feature_name": "f",
        "reflex.deprecation.version": "0.9",
        "reflex.deprecation.removal_version": "1.0",
        "custom": 3,
        "tags": ("a", "b"),
    }

    assert workflow_record.instrumentation_scope is not None
    assert workflow_record.instrumentation_scope.name == (
        "reflex_workflow.engine.execute"
    )
    assert workflow_record.log_record.body == "commit failed"
    assert workflow_record.log_record.severity_text == "ERROR"
    assert workflow_record.log_record.severity_number == SeverityNumber.ERROR
    assert workflow_record.log_record.trace_id == context.trace_id

    instrumentor.uninstrument()
    assert _bridges() == []
    logging.getLogger("reflex.state").warning("after")
    assert len(exporter.get_finished_logs()) == 2


@pytest.mark.usefixtures("managed")
def test_exception_is_exported_as_attributes(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    exc = ValueError("boom")
    try:
        raise exc
    except ValueError:
        logging.getLogger("reflex.app").exception("[Reflex Backend Exception]")
    (record,) = exporter.get_finished_logs()
    attributes = dict(record.log_record.attributes or {})
    assert record.log_record.body == "[Reflex Backend Exception]"
    assert {k: v for k, v in attributes.items() if k.startswith("exception.")} == {
        "exception.type": "ValueError",
        "exception.message": "boom",
        "exception.stacktrace": "".join(traceback.format_exception(exc)),
    }


@pytest.mark.usefixtures("managed")
def test_the_event_name_is_exported(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """A record's ``otel.event.name`` extra is its event_name, and an attribute too."""
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    line = sys._getframe().f_lineno + 1
    logging.getLogger("reflex.app").info(
        "placed", extra={"otel.event.name": "order.placed", "order.id": 7}
    )
    (record,) = exporter.get_finished_logs()
    assert record.log_record.event_name == "order.placed"
    assert dict(record.log_record.attributes or {}) == {
        "code.file.path": __file__,
        "code.function.name": "test_the_event_name_is_exported",
        "code.line.number": line,
        "otel.event.name": "order.placed",
        "order.id": 7,
    }


@pytest.mark.usefixtures("managed")
def test_an_attempt_record_exports_the_same_attributes_through_the_sdk_handler(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """The bridge and the SDK's own handler export a workflow attempt's attributes alike.

    Only the bridge also sets the event name.
    """
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    if LoggingHandler is None:
        pytest.skip("this opentelemetry-sdk has no LoggingHandler")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        sdk_handler = LoggingHandler(logger_provider=logger_provider)
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    attempts = workflow_otel.attempt_logger
    attempts.addHandler(sdk_handler)
    try:
        workflow_otel.record_landed(
            workflow_otel.Attempt("expense", "submit", 2, "default"), "retry", "Boom"
        )
    finally:
        attempts.removeHandler(sdk_handler)
    bridged, direct = sorted(
        exporter.get_finished_logs(),
        key=lambda data: data.log_record.event_name is None,
    )
    assert bridged.log_record.event_name == workflow_otel.ATTEMPT_EVENT_NAME
    assert direct.log_record.event_name is None
    expected = {
        "code.file.path": workflow_otel.__file__,
        "code.function.name": "record_landed",
        "code.line.number": dict(direct.log_record.attributes or {})[
            "code.line.number"
        ],
        "reflex.workflow.table": "expense",
        "reflex.workflow.step": "submit",
        "reflex.workflow.attempt": 2,
        "reflex.workflow.lane": "default",
        "reflex.workflow.outcome": "retry",
        "error.type": "Boom",
        "otel.event.name": workflow_otel.ATTEMPT_EVENT_NAME,
    }
    assert dict(bridged.log_record.attributes or {}) == expected
    assert dict(direct.log_record.attributes or {}) == expected


@pytest.mark.usefixtures("managed")
@pytest.mark.parametrize("exporter_env", [None, "", "none"])
def test_no_bridge_without_a_logs_pipeline(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    exporter_env: str | None,
):
    if exporter_env is None:
        monkeypatch.delenv("OTEL_LOGS_EXPORTER", raising=False)
    else:
        monkeypatch.setenv("OTEL_LOGS_EXPORTER", exporter_env)
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert _bridges() == []


@pytest.mark.usefixtures("managed")
def test_no_bridge_without_the_sdk(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "otlp")
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *args: (
            None if name == "opentelemetry.sdk" else find_spec(name, *args)
        ),
    )
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert _bridges() == []


def test_bridge_is_silent_until_the_cli_cuts_propagation(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
):
    """A propagating reflex logger reaches the root handlers, so the bridge stays out.

    ``opentelemetry-instrument reflex run`` instruments before the CLI turns
    managed logging on; the records logged after that still reach the pipeline.
    """
    assert not log.is_managed_mode()
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    logging.getLogger("reflex.state").warning("propagates")
    assert exporter.get_finished_logs() == ()

    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    log.enable_managed_logging()
    logging.getLogger("reflex.state").warning("bridged")
    assert [r.log_record.body for r in exporter.get_finished_logs()] == ["bridged"]


@pytest.mark.parametrize(
    ("levelno", "expected"),
    [
        (logging.NOTSET, SeverityNumber.UNSPECIFIED),
        (5, SeverityNumber.UNSPECIFIED),
        (logging.DEBUG, SeverityNumber.DEBUG),
        (logging.INFO, SeverityNumber.INFO),
        (21, SeverityNumber.INFO2),
        (log.SUCCESS, SeverityNumber.INFO4),
        (logging.WARNING, SeverityNumber.WARN),
        (logging.ERROR, SeverityNumber.ERROR),
        (logging.CRITICAL, SeverityNumber.FATAL),
        (53, SeverityNumber.FATAL4),
        (99, SeverityNumber.FATAL4),
    ],
)
def test_severity_number(levelno: int, expected: SeverityNumber):
    assert severity_number(levelno) == expected


@pytest.mark.usefixtures("managed")
def test_deduped_records_are_exported_once(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
):
    """A record the terminal prints once is exported once, and the first one is not lost."""
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    state_logger = logging.getLogger("reflex.state")
    for _ in range(3):
        state_logger.warning("deprecated thing", extra={"dedupe": True})
        state_logger.warning("keyed", extra={"dedupe_key": "k"})
    state_logger.warning("plain")
    state_logger.warning("plain")
    assert [r.log_record.body for r in exporter.get_finished_logs()] == [
        "deprecated thing",
        "keyed",
        "plain",
        "plain",
    ]


@pytest.mark.usefixtures("managed")
def test_bridge_exports_info_whatever_the_cli_level(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """Neither full logging nor a quieter terminal changes what is exported."""
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_LOG_LEVEL", raising=False)
    file_handler = logging.NullHandler()
    monkeypatch.setattr(log, "_file_handler", lambda: file_handler)
    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "true")
    monkeypatch.setenv("REFLEX_LOGLEVEL", "info")
    log.configure()
    assert REFLEX_LOGGER.level == logging.DEBUG
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    state_logger = logging.getLogger("reflex.state")
    state_logger.debug("debug", extra={"dedupe_key": "same"})
    state_logger.info("info", extra={"dedupe_key": "same"})
    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "false")
    log.set_log_level(LogLevel.WARNING)
    assert REFLEX_LOGGER.level == logging.INFO
    capsys.readouterr()
    state_logger.debug("dropped")
    state_logger.info("exported, not printed")
    state_logger.warning("loud")
    assert capsys.readouterr().out == "Warning: loud\n"
    assert [r.log_record.body for r in exporter.get_finished_logs()] == [
        "info",
        "exported, not printed",
        "loud",
    ]


@pytest.mark.usefixtures("managed")
def test_bridge_level_below_the_cli_level_lowers_the_reflex_logger(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """A bridge attached after the CLI configured logging lowers the logger, and keeps it lowered."""
    monkeypatch.setenv("REFLEX_LOGLEVEL", "info")
    log.set_log_level(LogLevel.WARNING)
    assert REFLEX_LOGGER.level == logging.WARNING
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        logger_provider=logger_provider,
        log_level="DEBUG",
    )
    assert REFLEX_LOGGER.level == logging.DEBUG
    log.set_log_level(LogLevel.ERROR)
    assert REFLEX_LOGGER.level == logging.DEBUG
    capsys.readouterr()
    state_logger = logging.getLogger("reflex.state")
    state_logger.debug("debug")
    state_logger.warning("warning")
    assert capsys.readouterr() == ("", "")
    assert [r.log_record.body for r in exporter.get_finished_logs()] == [
        "debug",
        "warning",
    ]


@pytest.mark.usefixtures("managed")
@pytest.mark.parametrize(
    ("kwarg", "env", "expected"),
    [
        ("debug", None, ["debug", "info"]),
        (logging.ERROR, None, []),
        (None, "DEBUG", ["debug", "info"]),
        (None, "40", []),
        (None, "bogus", ["info"]),
        ("NOTSET", None, ["debug", "info"]),
        (None, "0", ["debug", "info"]),
    ],
)
def test_bridge_level_can_be_set(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
    kwarg: int | str | None,
    env: str | None,
    expected: list[str],
):
    monkeypatch.setattr(log, "_log_level", LogLevel.DEBUG)
    log.configure()
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    if env is None:
        monkeypatch.delenv("OTEL_PYTHON_REFLEX_LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("OTEL_PYTHON_REFLEX_LOG_LEVEL", env)
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        logger_provider=logger_provider,
        log_level=kwarg,
    )
    state_logger = logging.getLogger("reflex.state")
    state_logger.debug("debug")
    state_logger.info("info")
    assert [r.log_record.body for r in exporter.get_finished_logs()] == expected


@pytest.mark.usefixtures("managed")
def test_bridge_under_a_notset_last_resort_still_lowers_the_logger(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
):
    """A plain StreamHandler as lastResort must not leave the reflex logger at NOTSET."""
    monkeypatch.setattr(logging, "lastResort", logging.StreamHandler())
    monkeypatch.setattr(log, "_log_level", LogLevel.WARNING)
    log.configure()
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        logger_provider=logger_provider,
        log_level=logging.NOTSET,
    )
    assert REFLEX_LOGGER.level == 1
    logging.getLogger("reflex.state").debug("debug")
    assert [r.log_record.body for r in exporter.get_finished_logs()] == ["debug"]


class _CustomLoggerProvider(APILoggerProvider):
    """A logger provider that is neither the SDK's nor the API's placeholder."""

    def get_logger(self, name, version=None, schema_url=None, attributes=None):
        """Hand out a logger that drops what it is given.

        Args:
            name: The logger's name.
            version: The instrumentation version.
            schema_url: The schema URL.
            attributes: The instrumentation scope's attributes.

        Returns:
            The logger.
        """
        return NoOpLoggerProvider().get_logger(name)


@pytest.mark.parametrize(
    ("make_provider", "configured"),
    [
        (NoOpLoggerProvider, False),
        (LoggerProvider, True),
        (_CustomLoggerProvider, True),
    ],
)
def test_bridge_without_a_logger_provider_warns_when_none_is_set(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    make_provider: Callable[[], APILoggerProvider],
    configured: bool,
):
    """A tracer provider alone skips the SDK setup, so OTEL_LOGS_EXPORTER alone sets up no logs."""
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "otlp")
    global_provider = make_provider()
    monkeypatch.setattr(
        instrumentor_module, "get_logger_provider", lambda: global_provider
    )
    with caplog.at_level(logging.WARNING, logger="reflex_otel.instrumentor"):
        instrumentor.instrument(tracer_provider=TracerProvider())
    assert len(_bridges()) == 1
    assert [r.getMessage() for r in caplog.records] == (
        []
        if configured
        else [
            (
                "OTEL_LOGS_EXPORTER is set but no OpenTelemetry logger provider "
                "is; Reflex log records are not exported until one is. "
                "instrument() configures the SDK from OTEL_* only when given no "
                "provider: pass logger_provider= as well, or set the global "
                "logger provider."
            )
        ]
    )


@pytest.mark.usefixtures("managed")
def test_bridge_warns_when_the_app_set_a_tracer_provider_but_no_logger_provider(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """An SDK the app set up is left alone, so OTEL_LOGS_EXPORTER alone sets up no logs."""
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "otlp")
    tracer_provider = TracerProvider()
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: tracer_provider)
    monkeypatch.setattr(instrumentor_module, "get_logger_provider", NoOpLoggerProvider)
    with caplog.at_level(logging.WARNING, logger="reflex_otel.instrumentor"):
        instrumentor.instrument()
    assert len(_bridges()) == 1
    assert [r.getMessage() for r in caplog.records] == [
        (
            "OTEL_LOGS_EXPORTER is set but no OpenTelemetry logger provider is; "
            "Reflex log records are not exported until one is. instrument() "
            "configures the SDK from OTEL_* only while no tracer provider is "
            "set, and one already is: set the global logger provider where the "
            "tracer provider is set up, or pass logger_provider=."
        )
    ]


def test_the_api_default_logger_provider_counts_as_unset():
    """The API's own placeholder, recognized by name, is what a fresh process has."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("OTEL_")}
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from reflex_otel.instrumentor import _logger_provider_unset;"
                "print(_logger_provider_unset())"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    assert result.stdout.strip() == "True"


@pytest.mark.usefixtures("managed")
def test_bridge_flush_exports_what_the_batch_holds(
    instrumentor: ReflexInstrumentor,
    exporter: InMemoryLogRecordExporter,
):
    """A worker exiting without atexit flushes the bridge, not only the tracer."""
    provider = LoggerProvider()
    provider.add_log_record_processor(
        BatchLogRecordProcessor(exporter, schedule_delay_millis=60_000)
    )
    try:
        instrumentor.instrument(
            tracer_provider=TracerProvider(), logger_provider=provider
        )
        logging.getLogger("reflex.state").warning("held")
        assert exporter.get_finished_logs() == ()
        for handler in _bridges():
            handler.flush()
        assert [r.log_record.body for r in exporter.get_finished_logs()] == ["held"]
    finally:
        provider.shutdown()


@pytest.mark.parametrize(
    ("call", "expected"),
    [(lambda h: h.flush(), 5000), (lambda h: h.force_flush(250), 250)],
)
def test_bridge_flush_waits_as_long_as_it_is_told(
    mocker, call: Callable[[ReflexLogHandler], None], expected: int
):
    """``force_flush`` hands its timeout to the provider; ``flush`` waits 5 s."""
    provider = mocker.Mock()
    call(ReflexLogHandler(REFLEX_LOGGER, logger_provider=provider))
    provider.force_flush.assert_called_once_with(timeout_millis=expected)


@pytest.mark.usefixtures("managed")
def test_bridge_detaches_at_exit_before_the_sdk_shuts_down(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
):
    """A record logged after the exit hook ran is not handed to the provider."""
    tracer_provider = TracerProvider()
    registered: list[Callable[[], None]] = []
    monkeypatch.setattr(atexit, "register", registered.append)
    monkeypatch.setattr(
        atexit,
        "unregister",
        lambda func: registered.remove(func) if func in registered else None,
    )
    instrumentor.instrument(
        tracer_provider=tracer_provider, logger_provider=logger_provider
    )
    assert len(registered) == 1
    registered[0]()
    assert _bridges() == []
    logger_provider.shutdown()
    logging.getLogger("reflex.state").warning("Reflex app stopped.")
    assert exporter.get_finished_logs() == ()
    instrumentor.uninstrument()
    assert registered == []


class _Capture(logging.Handler):
    """Keep the messages of the records handed to it."""

    def __init__(self):
        """Create the handler with nothing captured."""
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord):
        """Capture a record's message.

        Args:
            record: The log record.
        """
        self.messages.append(record.getMessage())


@pytest.mark.parametrize(
    ("level", "last_resort_level", "printed"),
    [
        (None, logging.WARNING, ["to stderr"]),
        (logging.ERROR, logging.WARNING, ["to stderr"]),
        (logging.ERROR, logging.INFO, ["to stderr", "below last resort"]),
    ],
)
def test_silent_bridge_leaves_last_resort_output(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
    level: int | None,
    last_resort_level: int,
    printed: list[str],
):
    """Outside the CLI, with no root handler, lastResort prints what it would unbridged."""
    last_resort = _Capture()
    last_resort.setLevel(last_resort_level)
    monkeypatch.setattr(logging, "lastResort", last_resort)
    monkeypatch.setattr(REFLEX_LOGGER, "level", logging.INFO)
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        logger_provider=logger_provider,
        log_level=level,
    )
    logging.getLogger("reflex.state").warning("to stderr")
    logging.getLogger("reflex.state").info("below last resort")
    assert last_resort.messages == printed

    root = _Capture()
    monkeypatch.setattr(logging.getLogger(), "handlers", [root])
    logging.getLogger("reflex.state").warning("to the root handler")
    assert last_resort.messages == printed
    assert root.messages == ["to the root handler"]
    assert exporter.get_finished_logs() == ()


def test_bridge_stays_silent_outside_the_cli_when_the_app_cuts_propagation(
    instrumentor: ReflexInstrumentor,
    logger_provider: LoggerProvider,
    exporter: InMemoryLogRecordExporter,
    monkeypatch: pytest.MonkeyPatch,
):
    """An app that routes the reflex logger itself keeps its records off the pipeline."""
    assert not log.is_managed_mode()
    own = _Capture()
    monkeypatch.setattr(REFLEX_LOGGER, "propagate", False)
    monkeypatch.setattr(REFLEX_LOGGER, "handlers", [own])
    instrumentor.instrument(
        tracer_provider=TracerProvider(), logger_provider=logger_provider
    )
    logging.getLogger("reflex.state").warning("routed by the app")
    assert own.messages == ["routed by the app"]
    assert exporter.get_finished_logs() == ()
