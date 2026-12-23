"""Tests for the reflex_otel instrumentor."""

import ast
import json
import logging
import os
import subprocess
import sys
from collections.abc import Generator
from importlib.metadata import entry_points
from pathlib import Path
from types import ModuleType

import pytest
import reflex_otel
from opentelemetry import trace
from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.util.http import ExcludeList
from reflex_base import otel
from reflex_base.environment import environment
from reflex_otel import ReflexInstrumentor
from reflex_otel import instrumentor as instrumentor_module
from reflex_otel._logs_api import NoOpLoggerProvider

from tests.units.conftest import metric_points


@pytest.fixture
def instrumentor() -> Generator[ReflexInstrumentor, None, None]:
    inst = ReflexInstrumentor()
    yield inst
    if inst._is_instrumented_by_opentelemetry:
        inst.uninstrument()


def _opentelemetry_imports(source: Path) -> list[str]:
    """List the ``opentelemetry`` modules a source file imports.

    Args:
        source: The Python file.

    Returns:
        Each imported module's dotted name.
    """
    modules: list[str] = []
    for node in ast.walk(ast.parse(source.read_text())):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            modules.append(node.module)
    return [module for module in modules if module.split(".")[0] == "opentelemetry"]


def test_no_private_opentelemetry_module_is_imported():
    """reflex-otel imports no private OpenTelemetry module, which a release can drop.

    ``opentelemetry._logs`` is the logs API's name before opentelemetry 1.46,
    so ``_logs_api.py`` falls back to it, and nothing else imports it; anything
    below it is private (``_logs._internal`` is gone in 1.46).
    ``opentelemetry.sdk._configuration`` is the configurator
    ``opentelemetry-instrument`` runs, imported lazily under ``ImportError``.
    """
    exempt = {"opentelemetry.sdk._configuration"}
    sources = sorted(Path(reflex_otel.__file__).parent.rglob("*.py"))
    assert sources
    private = {
        f"{source.name}: {module}"
        for source in sources
        for module in _opentelemetry_imports(source)
        if module not in exempt
        and not (source.name == "_logs_api.py" and module == "opentelemetry._logs")
        and any(segment.startswith("_") for segment in module.split(".")[1:])
    }
    assert private == set()
    shim = Path(reflex_otel.__file__).parent / "_logs_api.py"
    assert set(_opentelemetry_imports(shim)) == {
        "opentelemetry.logs",
        "opentelemetry._logs",
    }


def test_importing_reflex_otel_raises_no_deprecation_warning():
    """No module of the package uses a name the installed OpenTelemetry deprecates."""
    result = subprocess.run(
        [
            sys.executable,
            "-W",
            "error::DeprecationWarning",
            "-c",
            "import reflex_otel.instrumentor, reflex_otel.logs, reflex_otel.plugin",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_plugin_import_does_not_load_the_instrumentor():
    """rxconfig.py imports OtelPlugin in every CLI process; keep that cheap."""
    code = (
        "import sys; from reflex_otel import OtelPlugin; "
        "print('opentelemetry.instrumentation.instrumentor' in sys.modules); "
        "from reflex_otel import ReflexInstrumentor; print(ReflexInstrumentor.__name__)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, text=True
    ).stdout.split()
    assert out == ["False", "ReflexInstrumentor"]


def test_entry_point_resolves_the_instrumentor():
    (ep,) = [
        e
        for e in entry_points(group="opentelemetry_instrumentor")
        if e.name == "reflex"
    ]
    assert ep.load() is ReflexInstrumentor


def test_instrument_toggles_trace_points(instrumentor: ReflexInstrumentor):
    assert otel.enabled is False
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert otel.enabled is True
    instrumentor.uninstrument()
    assert otel.enabled is False


def test_instrument_is_idempotent(
    instrumentor: ReflexInstrumentor, caplog: pytest.LogCaptureFixture
):
    """A re-imported app module calls instrument() again; that must stay silent."""
    with caplog.at_level("WARNING"):
        instrumentor.instrument()
        instrumentor.instrument()
    assert otel.enabled is True
    assert "already instrumented" not in caplog.text


def test_instrument_configures_sdk_from_environment():
    """With OTEL_*_EXPORTER set and no SDK installed, instrument() sets the SDK up."""
    code = (
        "from opentelemetry import trace; from reflex_base import otel; "
        "from reflex_otel import ReflexInstrumentor; "
        "ReflexInstrumentor().instrument(); ReflexInstrumentor().instrument(); "
        "print(type(trace.get_tracer_provider()).__name__, otel.enabled)"
    )
    env = {
        **os.environ,
        "OTEL_TRACES_EXPORTER": "console",
        "OTEL_METRICS_EXPORTER": "none",
        "OTEL_LOGS_EXPORTER": "none",
    }
    out = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert out.stdout.split() == ["TracerProvider", "True"]
    assert "already instrumented" not in out.stderr
    # Without the exporter variables the SDK is left alone (proxy provider).
    env.pop("OTEL_TRACES_EXPORTER")
    env["OTEL_METRICS_EXPORTER"] = ""
    out = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert out.stdout.split() == ["ProxyTracerProvider", "True"]


_EXPORTERS_SET_BUT = (
    "OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER / OTEL_LOGS_EXPORTER are set but "
)
_HALTED = "import of opentelemetry.sdk._configuration halted; None in sys.modules"


def _sdk_version_module(version: str) -> ModuleType:
    """Build an ``opentelemetry.sdk.version`` module.

    Args:
        version: Its ``__version__``.

    Returns:
        The module.
    """
    module = ModuleType("opentelemetry.sdk.version")
    module.__version__ = version  # pyright: ignore[reportAttributeAccessIssue]
    return module


@pytest.fixture
def unset_logs_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ask for traces and logs from a process with no tracer or logger provider set.

    Args:
        monkeypatch: The fixture.
    """
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "otlp")
    monkeypatch.setattr(trace, "get_tracer_provider", trace.ProxyTracerProvider)
    monkeypatch.setattr(instrumentor_module, "get_logger_provider", NoOpLoggerProvider)


@pytest.mark.usefixtures("unset_logs_pipeline")
@pytest.mark.parametrize(
    ("modules", "expected"),
    [
        (
            {"opentelemetry.sdk": None},
            "opentelemetry-sdk is not installed; nothing is exported.",
        ),
        (
            {"opentelemetry.sdk.version": _sdk_version_module("1.36.0")},
            (
                "opentelemetry-sdk 1.36.0 does not load with opentelemetry-api "
                f"1.46.1 ({_HALTED}); nothing is exported. Install the "
                "opentelemetry-sdk release matching the API together with its "
                "exporters, e.g. pip install -U opentelemetry-sdk "
                "opentelemetry-exporter-otlp."
            ),
        ),
        (
            {"opentelemetry.sdk.version": _sdk_version_module("1.46.1")},
            (
                f"opentelemetry-sdk 1.46.1 is present but does not load ({_HALTED}); "
                "nothing is exported. Reinstall it at the version of "
                "opentelemetry-api, e.g. pip install --force-reinstall "
                "opentelemetry-sdk==1.46.1."
            ),
        ),
        (
            {"opentelemetry.sdk.version": None},
            (
                f"opentelemetry-sdk is present but does not load ({_HALTED}); "
                "nothing is exported. Reinstall it at the version of "
                "opentelemetry-api, e.g. pip install --force-reinstall "
                "opentelemetry-sdk==1.46.1."
            ),
        ),
    ],
    ids=["absent", "older", "same-version", "no-version-module"],
)
def test_an_sdk_that_does_not_load_is_not_reported_missing(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    modules: dict[str, ModuleType | None],
    expected: str,
):
    """Only an absent SDK is called missing; upgrade advice is for an older one.

    Upgrading reflex-otel alone upgrades the API past an SDK pinned to an older
    one, whose configurator then fails to import. An SDK at the API's version,
    or one whose version is unknown (a distribution of another name, or
    vendored), that fails to import is reported with its import error and
    advice to reinstall it. Either way the logs bridge adds no warning of its
    own: the reason nothing is exported was already given.
    """
    monkeypatch.setattr(instrumentor_module, "_api_version", "1.46.1")
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk._configuration", None)
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    with caplog.at_level(logging.WARNING, logger="reflex_otel.instrumentor"):
        instrumentor.instrument()
    assert [r.getMessage() for r in caplog.records] == [_EXPORTERS_SET_BUT + expected]


@pytest.mark.usefixtures("unset_logs_pipeline")
def test_a_failed_sdk_setup_that_installed_a_tracer_provider_is_not_blamed_on_the_app(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A configurator that fails after setting the tracer provider is one failure.

    The SDK sets its tracer provider before it builds the span processor, so
    an invalid OTEL_BSP_* value fails it with a tracer provider set and no
    logger provider. That is the failure already logged, not a tracer
    provider the app set up.
    """
    from opentelemetry.sdk._configuration import _OTelSDKConfigurator

    tracer_provider = TracerProvider()
    error = ValueError(
        "max_export_batch_size must be less than or equal to max_queue_size."
    )

    def configure(self: _OTelSDKConfigurator) -> None:
        monkeypatch.setattr(trace, "get_tracer_provider", lambda: tracer_provider)
        raise error

    monkeypatch.setattr(_OTelSDKConfigurator, "configure", configure)
    with caplog.at_level(logging.WARNING, logger="reflex_otel.instrumentor"):
        instrumentor.instrument()
    assert [
        (r.levelname, r.getMessage(), r.exc_info[1] if r.exc_info else None)
        for r in caplog.records
    ] == [
        (
            "ERROR",
            "Configuring the OpenTelemetry SDK from the environment failed:",
            error,
        )
    ]


_LOGS_EXPORTER_PROBE = """
import json, logging
from opentelemetry import trace
from opentelemetry._logs import get_logger_provider
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
try:
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
except ImportError:  # opentelemetry-sdk 1.37 names it InMemoryLogExporter.
    from opentelemetry.sdk._logs.export import InMemoryLogExporter as InMemoryLogRecordExporter
from reflex_base.utils import log
from reflex_otel import ReflexInstrumentor

log.enable_managed_logging()
ReflexInstrumentor().instrument()
exporter = InMemoryLogRecordExporter()
get_logger_provider().add_log_record_processor(SimpleLogRecordProcessor(exporter))
logging.getLogger("reflex.app").warning("from reflex")
logging.getLogger("reflex_workflow.engine.execute").warning("from the engine")
records = [
    [r.instrumentation_scope.name, r.log_record.body] for r in exporter.get_finished_logs()
]
print("RESULT", json.dumps([type(trace.get_tracer_provider()).__name__, records]))
"""


def test_logs_exporter_alone_configures_sdk_and_bridges_reflex_logger():
    """OTEL_LOGS_EXPORTER alone sets the SDK up, and reflex records reach it under the CLI."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in ("OTEL_TRACES_EXPORTER", "OTEL_METRICS_EXPORTER", "OTEL_SDK_DISABLED")
    }
    env["OTEL_LOGS_EXPORTER"] = "console"
    out = subprocess.run(
        [sys.executable, "-c", _LOGS_EXPORTER_PROBE],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout
    (result,) = [line for line in out.splitlines() if line.startswith("RESULT ")]
    assert json.loads(result.removeprefix("RESULT ")) == [
        "TracerProvider",
        [
            ["reflex.app", "from reflex"],
            ["reflex_workflow.engine.execute", "from the engine"],
        ],
    ]


def test_sdk_disabled_keeps_trace_points_off(
    instrumentor: ReflexInstrumentor, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    instrumentor.instrument()
    assert instrumentor.is_instrumented_by_opentelemetry
    assert otel.enabled is False
    assert otel.asgi_middleware is None
    instrumentor.uninstrument()
    assert otel.enabled is False


_SEMCONV_PROBE = """
import asyncio, os
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from reflex_base import otel
from reflex_otel import ReflexInstrumentor

exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
ReflexInstrumentor().instrument(tracer_provider=provider)

async def app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})

async def receive():
    return {"type": "http.request", "body": b"", "more_body": False}

async def send(message):
    pass

scope = {"type": "http", "method": "GET", "path": "/x", "raw_path": b"/x", "query_string": b"",
         "headers": [], "scheme": "http", "server": ("localhost", 80), "http_version": "1.1"}
asyncio.run(otel.asgi_middleware(app)(scope, receive, send))
(span,) = exporter.get_finished_spans()
print(os.environ["OTEL_SEMCONV_STABILITY_OPT_IN"], sorted(span.attributes))
"""


@pytest.mark.parametrize(
    ("preset", "expect_new", "expect_old"),
    [(None, True, False), ("http/dup", True, True)],
)
def test_opts_into_stable_http_semconv(
    preset: str | None, expect_new: bool, expect_old: bool
):
    """The middleware emits the stable HTTP names unless the operator chose otherwise.

    The contrib packages read the variable once per process, so this runs in a
    fresh interpreter.
    """
    env = {k: v for k, v in os.environ.items() if k != "OTEL_SEMCONV_STABILITY_OPT_IN"}
    if preset is not None:
        env["OTEL_SEMCONV_STABILITY_OPT_IN"] = preset
    out = subprocess.run(
        [sys.executable, "-c", _SEMCONV_PROBE],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout
    value, _, keys = out.partition(" ")
    assert value == (preset or "http")
    # Server spans carry url.scheme/url.path under the stable conventions.
    assert ("url.scheme" in keys) is expect_new
    assert ("http.scheme" in keys) is expect_old


def test_no_runtime_dependency_check(instrumentor: ReflexInstrumentor):
    """reflex-base is a hard dependency: the resolver enforces the floor, not instrument()."""
    assert instrumentor.instrumentation_dependencies() == ()


def test_instrument_installs_asgi_middleware(instrumentor: ReflexInstrumentor):
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert otel.asgi_middleware is not None

    async def app(scope, receive, send): ...

    wrapped = otel.asgi_middleware(app)
    assert isinstance(wrapped, OpenTelemetryMiddleware)
    assert wrapped.app is app
    instrumentor.uninstrument()
    assert otel.asgi_middleware is None


@pytest.mark.parametrize(
    ("excluded_urls", "ping_disabled"),
    [(None, True), ("", False), ("/health", False)],
)
def test_excluded_urls_only_defaults_when_omitted(
    instrumentor: ReflexInstrumentor,
    excluded_urls: str | None,
    ping_disabled: bool,
):
    kwargs = {} if excluded_urls is None else {"excluded_urls": excluded_urls}
    instrumentor.instrument(tracer_provider=TracerProvider(), **kwargs)
    assert otel.asgi_middleware is not None

    async def app(scope, receive, send): ...

    wrapped = otel.asgi_middleware(app)
    assert isinstance(wrapped, OpenTelemetryMiddleware)
    # Older ASGI instrumentation stores strings verbatim and then calls
    # .url_disabled() on them; always hand it a parsed ExcludeList.
    assert isinstance(wrapped.excluded_urls, ExcludeList)
    assert wrapped.excluded_urls.url_disabled("/ping") is ping_disabled


@pytest.mark.parametrize(
    ("variable", "value", "ping_disabled"),
    [
        ("OTEL_PYTHON_REFLEX_EXCLUDED_URLS", "", False),
        ("OTEL_PYTHON_EXCLUDED_URLS", "", False),
        ("OTEL_PYTHON_REFLEX_EXCLUDED_URLS", "/health", False),
        ("OTEL_PYTHON_EXCLUDED_URLS", "/ping,/health", True),
    ],
)
def test_excluded_urls_env_empty_means_none(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
    ping_disabled: bool,
):
    """A variable set to an empty string disables the defaults, like an empty kwarg."""
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_EXCLUDED_URLS", raising=False)
    monkeypatch.delenv("OTEL_PYTHON_EXCLUDED_URLS", raising=False)
    monkeypatch.setenv(variable, value)
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert otel.asgi_middleware is not None

    async def app(scope, receive, send): ...

    wrapped = otel.asgi_middleware(app)
    assert isinstance(wrapped, OpenTelemetryMiddleware)
    assert isinstance(wrapped.excluded_urls, ExcludeList)
    assert wrapped.excluded_urls.url_disabled("/ping") is ping_disabled


@pytest.mark.parametrize("mounted", [False, True])
def test_default_exclusions_cover_mounted_frontend_assets(
    instrumentor: ReflexInstrumentor, monkeypatch: pytest.MonkeyPatch, mounted: bool
):
    """Static chunks served by the backend in prod mode get no spans by default."""
    monkeypatch.setenv(
        environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.name, str(mounted).lower()
    )
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert otel.asgi_middleware is not None

    async def app(scope, receive, send): ...

    wrapped = otel.asgi_middleware(app)
    assert isinstance(wrapped, OpenTelemetryMiddleware)
    excluded = wrapped.excluded_urls
    assert isinstance(excluded, ExcludeList)
    assert excluded.url_disabled("http://h/ping")
    assert excluded.url_disabled("http://h/assets/index-abc.js") is mounted
    assert not excluded.url_disabled("http://h/api/assets/list")


async def test_asgi_span_redacts_client_token(instrumentor: ReflexInstrumentor):
    """The websocket connect URL carries the client token; spans must not."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    seen: list[str] = []
    instrumentor.instrument(
        tracer_provider=provider,
        server_request_hook=lambda span, scope: seen.append(scope["path"]),
    )
    assert otel.asgi_middleware is not None

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive():  # noqa: RUF029
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/_event/",
        "raw_path": b"/_event/",
        "query_string": b"token=secret-token&transport=websocket&EIO=4",
        "headers": [],
        "scheme": "http",
        "server": ("localhost", 80),
        "http_version": "1.1",
    }
    await otel.asgi_middleware(app)(scope, receive, send)
    (span,) = exporter.get_finished_spans()
    assert span.attributes is not None
    urls = [v for v in span.attributes.values() if isinstance(v, str) and "token=" in v]
    assert urls, span.attributes
    assert all("secret-token" not in v and "token=REDACTED" in v for v in urls)
    assert all("secret-token" not in str(v) for v in span.attributes.values())
    # The user's own hook still runs, after the redaction.
    assert seen == ["/_event/"]


async def test_asgi_middleware_handles_requests(instrumentor: ReflexInstrumentor):
    """The wrapped app must serve requests, including at the ASGI floor.

    Older ASGI instrumentation stores excluded_urls verbatim, so a raw string
    made every request raise AttributeError.
    """
    instrumentor.instrument(tracer_provider=TracerProvider())
    assert otel.asgi_middleware is not None
    served: list[str] = []

    async def app(scope, receive, send):
        served.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive():  # noqa: RUF029
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    wrapped = otel.asgi_middleware(app)
    for path in ("/ping", "/_event"):
        scope = {
            "type": "http",
            "method": "GET",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [],
            "scheme": "http",
            "server": ("localhost", 80),
            "http_version": "1.1",
        }
        await wrapped(scope, receive, send)
    assert served == ["/ping", "/_event"]


def test_instrument_toggles_the_workflow_trace_points(instrumentor: ReflexInstrumentor):
    """reflex-workflow's trace points follow the instrumentor when it is installed."""
    # One CI leg runs without the database libraries reflex-workflow imports.
    workflow_otel = pytest.importorskip("reflex_workflow.otel")

    assert workflow_otel.enabled is False
    tracer_provider, meter_provider = TracerProvider(), MeterProvider()
    instrumentor.instrument(
        tracer_provider=tracer_provider, meter_provider=meter_provider
    )
    assert workflow_otel.enabled is True
    assert workflow_otel._tracer_provider is tracer_provider
    assert workflow_otel._meter_provider is meter_provider
    instrumentor.uninstrument()
    assert workflow_otel.enabled is False


def test_instrument_records_workflow_metrics_through_its_meter_provider(
    instrumentor: ReflexInstrumentor,
):
    """The workflow engine's metrics go to the meter provider given, not the global one."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    reader = InMemoryMetricReader()
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    workflow_otel.record_claim("expense", "executed")
    instrumentor.uninstrument()
    [point] = metric_points(reader, workflow_otel.METRIC_CLAIMS)
    assert point.attributes == {
        workflow_otel.ATTR_TABLE: "expense",
        workflow_otel.ATTR_RESULT: "executed",
    }
    assert point.value == 1


@pytest.mark.parametrize(
    ("kwarg", "env", "expected"),
    [
        (None, None, False),
        (None, "true", True),
        (None, " TRUE ", True),
        (None, "1", False),
        (True, None, True),
        (False, "true", False),
    ],
)
def test_workflow_identifiers_reach_the_workflow_trace_points(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    kwarg: bool | None,
    env: str | None,
    expected: bool,
):
    """The opt-in, from the keyword or the variable, reaches reflex-workflow."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    if env is None:
        monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)
    else:
        monkeypatch.setenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", env)
    options = {} if kwarg is None else {"workflow_identifiers": kwarg}
    instrumentor.instrument(tracer_provider=TracerProvider(), **options)
    assert workflow_otel._identifiers is expected
    instrumentor.uninstrument()
    assert workflow_otel._identifiers is False


def test_instrument_keeps_identifiers_turned_on_directly(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
):
    """Without the opt-in, ``instrument()`` leaves reflex-workflow's setting alone."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)
    workflow_otel.enable(identifiers=True)
    try:
        instrumentor.instrument(tracer_provider=TracerProvider())
        assert workflow_otel._identifiers is True
    finally:
        instrumentor.uninstrument()
    assert workflow_otel._identifiers is False


@pytest.mark.parametrize(
    ("kwarg", "env"), [(None, None), (False, None), (None, "false"), (True, None)]
)
def test_identifiers_work_with_a_workflow_release_without_them(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    kwarg: bool | None,
    env: str | None,
):
    """An ``enable`` that predates identifiers is called without the keyword."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    if env is None:
        monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)
    else:
        monkeypatch.setenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", env)
    calls: list[dict] = []

    def enable(*, tracer_provider=None):
        calls.append({"tracer_provider": tracer_provider})

    monkeypatch.setattr(workflow_otel, "enable", enable)
    provider = TracerProvider()
    options = {} if kwarg is None else {"workflow_identifiers": kwarg}
    instrumentor.instrument(tracer_provider=provider, **options)
    assert calls == [{"tracer_provider": provider}]


@pytest.mark.parametrize(
    ("kwarg", "warned"), [(True, True), (False, False), (None, False)]
)
def test_identifiers_asked_of_a_workflow_release_without_them_warn(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    kwarg: bool | None,
    warned: bool,
):
    """Asking an old reflex-workflow for identifiers says it cannot give them."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)

    def enable(*, tracer_provider=None):
        pass

    monkeypatch.setattr(workflow_otel, "enable", enable)
    options = {} if kwarg is None else {"workflow_identifiers": kwarg}
    with caplog.at_level("WARNING", logger="reflex_otel"):
        instrumentor.instrument(tracer_provider=TracerProvider(), **options)
    warning = (
        "workflow_identifiers needs a newer reflex-workflow; "
        "workflow spans carry no identifiers."
    )
    assert caplog.messages == ([warning] if warned else [])


def test_identifiers_asked_of_a_workflow_release_with_metrics_keep_its_meter(
    instrumentor: ReflexInstrumentor,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A reflex-workflow with metrics but no identifiers still gets its meter provider."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)
    calls: list[dict] = []

    def enable(*, tracer_provider=None, meter_provider=None):
        calls.append({
            "tracer_provider": tracer_provider,
            "meter_provider": meter_provider,
        })

    monkeypatch.setattr(workflow_otel, "enable", enable)
    tracer_provider, meter_provider = TracerProvider(), MeterProvider()
    with caplog.at_level("WARNING", logger="reflex_otel"):
        instrumentor.instrument(
            tracer_provider=tracer_provider,
            meter_provider=meter_provider,
            workflow_identifiers=True,
        )
    assert calls == [
        {"tracer_provider": tracer_provider, "meter_provider": meter_provider}
    ]
    assert caplog.messages == [
        (
            "workflow_identifiers needs a newer reflex-workflow; "
            "workflow spans carry no identifiers."
        )
    ]


def test_instrument_counts_workflow_operations_on_its_meter_provider(
    instrumentor: ReflexInstrumentor,
):
    """The workflow operations counter records through the instrumentor's meter provider."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    reader = InMemoryMetricReader()
    instrumentor.instrument(
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    try:
        with workflow_otel.operation("cancel", "orders", None) as op:
            op.record("none", workflow_otel.ATTR_ROWS, 0)
    finally:
        instrumentor.uninstrument()
    data = reader.get_metrics_data()
    assert data is not None
    names = [
        metric.name
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    ]
    assert workflow_otel.OPERATIONS_METRIC in names


def test_instrument_enables_a_workflow_engine_without_metrics(
    instrumentor: ReflexInstrumentor, monkeypatch: pytest.MonkeyPatch
):
    """A reflex-workflow whose enable takes no meter provider is enabled without one."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    enabled_with = []

    def enable(tracer_provider=None):
        enabled_with.append(tracer_provider)

    monkeypatch.setattr(workflow_otel, "enable", enable)
    tracer_provider = TracerProvider()
    instrumentor.instrument(
        tracer_provider=tracer_provider, meter_provider=MeterProvider()
    )
    instrumentor.uninstrument()
    assert enabled_with == [tracer_provider]


def test_instrument_does_not_retry_a_type_error_raised_inside_enable(
    instrumentor: ReflexInstrumentor, monkeypatch: pytest.MonkeyPatch
):
    """A TypeError from inside enable() propagates instead of dropping its arguments."""
    workflow_otel = pytest.importorskip("reflex_workflow.otel")
    monkeypatch.delenv("OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS", raising=False)
    calls = []

    def enable(tracer_provider=None, meter_provider=None, identifiers=None):
        calls.append((meter_provider, identifiers))
        msg = "broken"
        raise TypeError(msg)

    monkeypatch.setattr(workflow_otel, "enable", enable)
    meter_provider = MeterProvider()
    try:
        with pytest.raises(TypeError) as raised:
            instrumentor.instrument(
                tracer_provider=TracerProvider(),
                meter_provider=meter_provider,
                workflow_identifiers=True,
            )
    finally:
        # A raising _instrument() leaves the instrumentor unmarked, so neither
        # uninstrument() nor the fixture would turn off what it enabled.
        instrumentor._uninstrument()
    assert str(raised.value) == "broken"
    assert calls == [(meter_provider, True)]
    assert otel.enabled is False
