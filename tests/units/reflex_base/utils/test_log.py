"""Tests for the standard logging pipeline in reflex_base.utils.log."""

import importlib
import inspect
import json
import logging
import os
import subprocess
import sys
import zipfile
import zipimport
from pathlib import Path
from unittest import mock

import pytest
import reflex_components_lucide
from reflex_base import otel
from reflex_base.constants import LogLevel
from reflex_base.utils import console, log
from reflex_components_core.el.elements import forms
from rich.console import Console
from rich.markup import escape

from tests.units.conftest import active_tracer

logger = logging.getLogger("reflex_base.tests.logs")


@pytest.fixture(autouse=True)
def clean_pipeline(monkeypatch):
    """Configure the managed pipeline at INFO with empty dedupe state.

    Restores library mode (no sinks, propagation on) after each test so the
    rest of the unit suite keeps standard root-logger capture.

    Yields:
        None.
    """
    monkeypatch.delenv("REFLEX_LOG_JSON", raising=False)
    monkeypatch.delenv("REFLEX_LOGLEVEL", raising=False)
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    log._dedupe_filter().seen.clear()
    log.configure()
    yield
    log._dedupe_filter().seen.clear()
    log._reset()


@pytest.fixture
def library_mode(monkeypatch):
    """Drop into library mode: no managed marker, no sinks attached."""
    monkeypatch.delenv(log._MANAGED_ENV_VAR, raising=False)
    log._reset()


def test_rich_output_parity(capsys):
    """Each level renders with the legacy prefix and stream."""
    log.set_log_level(LogLevel.DEBUG)
    logger.debug("d")
    logger.info("i")
    logger.log(log.SUCCESS, "s")
    logger.warning("w")
    logger.error("e")
    out, err = capsys.readouterr()
    assert out == "Debug: d\nInfo: i\nSuccess: s\nWarning: w\n"
    assert err == "e\n"


def test_markup_rendered_when_opted_in(capsys):
    """Records carrying ``rich=True`` render their markup."""
    logger.info("hello [bold]world[/bold]", extra={"rich": True})
    out, _ = capsys.readouterr()
    assert out == "Info: hello world\n"


def test_markup_literal_by_default(capsys):
    """Without the opt-in, bracketed text renders literally."""
    logger.info("AssertionErr: foo[bar] != 'baz'")
    out, _ = capsys.readouterr()
    assert out == "Info: AssertionErr: foo[bar] != 'baz'\n"


def test_warning_with_markup_tags_stays_literal(capsys):
    """User data resembling rich markup is neither styled nor escaped.

    Messages must not be markup-escaped at the call site: the sink renders
    them raw, so the escape backslashes would print literally, while markup
    injection stays impossible because markup is off by default.
    """
    logger.warning("got [red]x[/red] of type dict[str, str]")
    out, _ = capsys.readouterr()
    assert out == "Warning: got [red]x[/red] of type dict[str, str]\n"


def test_level_gating(capsys):
    """Records below the configured level are dropped."""
    log.set_log_level(LogLevel.WARNING)
    logger.info("hidden")
    logger.warning("shown")
    out, _ = capsys.readouterr()
    assert out == "Warning: shown\n"


class _Collect(logging.Handler):
    """Keep the messages of the records handed to it."""

    def __init__(self, level: int):
        """Create the handler with nothing collected.

        Args:
            level: The handler's level.
        """
        super().__init__(level)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord):
        """Collect a record's message.

        Args:
            record: The log record.
        """
        self.messages.append(record.getMessage())


def test_a_handler_below_the_cli_level_gets_its_records(capsys):
    """The reflex logger passes the lowest handler level; the terminal keeps the CLI level."""
    reflex_logger = logging.getLogger("reflex")
    collect = _Collect(logging.INFO)
    reflex_logger.addHandler(collect)
    try:
        log.set_log_level(LogLevel.WARNING)
        assert reflex_logger.level == logging.INFO
        logger.debug("dropped")
        logger.info("collected")
        logger.warning("both")
        assert collect.messages == ["collected", "both"]
        assert capsys.readouterr().out == "Warning: both\n"

        reflex_logger.removeHandler(collect)
        log.configure()
        assert reflex_logger.level == logging.WARNING
    finally:
        reflex_logger.removeHandler(collect)


def test_default_level_gates_like_info(capsys):
    """The DEFAULT log level shows info but not debug records."""
    log.set_log_level(LogLevel.DEFAULT)
    logger.debug("hidden")
    logger.info("shown")
    out, _ = capsys.readouterr()
    assert out == "Info: shown\n"


def test_dedupe(capsys):
    """Records with dedupe set are only emitted once."""
    logger.info("once", extra={"dedupe": True})
    logger.info("once", extra={"dedupe": True})
    logger.info("twice")
    logger.info("twice")
    out, _ = capsys.readouterr()
    assert out == "Info: once\nInfo: twice\nInfo: twice\n"


@pytest.mark.parametrize("json_mode", [False, True])
def test_attempt_records_reach_the_terminal_only_at_debug(
    monkeypatch, capsys, json_mode: bool
):
    """The terminal sinks hide the workflow attempt logger's records above DEBUG.

    Other handlers still get them at their own level, and the terminal prints
    them at it.
    """
    if json_mode:
        monkeypatch.setenv("REFLEX_LOG_JSON", "true")
        log.configure()
    attempts = logging.getLogger("reflex_workflow.attempts")
    collect = _Collect(logging.INFO)
    attempts.addHandler(collect)
    try:
        hint = {"dedupe_key": "attempt"}
        attempts.info("attempt", extra=hint)
        assert capsys.readouterr().out == ""
        log.set_log_level(LogLevel.DEBUG)
        line = sys._getframe().f_lineno + 1
        attempts.info("attempt", extra=hint)
    finally:
        attempts.removeHandler(collect)
    out = capsys.readouterr().out
    if json_mode:
        record = json.loads(out)
        assert record == {
            "timestamp": record["timestamp"],
            "level": "info",
            "logger": attempts.name,
            "message": "attempt",
            "location": f"{__file__}:{line}",
            "pid": os.getpid(),
        }
    else:
        assert out == "Info: attempt\n"
    assert collect.messages == ["attempt", "attempt"]


def test_dedupe_filter_stores_hashes_not_messages():
    """The seen-set retains hashes only, never the deduped messages."""
    logger.info("sensitive message contents", extra={"dedupe": True})
    seen = log._dedupe_filter().seen
    assert seen
    assert all(isinstance(entry, int) for entry in seen)


def test_json_mode(monkeypatch, capsys):
    """JSON mode emits one parseable record per line."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    logger.info("hello [bold]world[/bold]", extra={"rich": True})
    logger.error("boom")
    out, err = capsys.readouterr()
    record = json.loads(out)
    assert record["level"] == "info"
    assert record["message"] == "hello world"
    assert record["logger"] == logger.name
    assert "timestamp" in record
    assert "location" in record
    assert "pid" in record
    error_record = json.loads(err)
    assert error_record["level"] == "error"
    assert error_record["message"] == "boom"


def test_json_mode_preserves_brackets_in_plain_records(monkeypatch, capsys):
    """Only ``rich=True`` records are markup-stripped in JSON output."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    logger.info("foo[bar]")
    out, _ = capsys.readouterr()
    assert json.loads(out)["message"] == "foo[bar]"


def test_json_mode_success_level(monkeypatch, capsys):
    """The custom SUCCESS level serializes with its own name."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    logger.log(log.SUCCESS, "done")
    out, _ = capsys.readouterr()
    assert json.loads(out)["level"] == "success"


def test_json_mode_writes_the_extras(monkeypatch, capsys):
    """A record's extras follow the canonical keys; the canonical keys win, hints are left out."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    line = sys._getframe().f_lineno + 1
    logger.info(
        "wf.step attempt 1: ok",
        extra={
            "reflex.workflow.attempt": 1,
            "level": "shadowed",
            "otel.event.name": "reflex.workflow.attempt",
            "unset": None,
            "rich": False,
            "dedupe_key": "k",
        },
    )
    out, _ = capsys.readouterr()
    record = json.loads(out)
    assert list(record.items()) == [
        ("timestamp", record["timestamp"]),
        ("level", "info"),
        ("logger", logger.name),
        ("message", "wf.step attempt 1: ok"),
        ("location", f"{__file__}:{line}"),
        ("pid", os.getpid()),
        ("reflex.workflow.attempt", 1),
        ("otel.event.name", "reflex.workflow.attempt"),
    ]


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        ("reflex", True),
        ("reflex.state", True),
        ("reflex_workflow.attempts", True),
        ("reflex_otel.instrumentor", True),
        ("granian.access", False),
        ("sqlalchemy.engine", False),
        ("reflexive", False),
        ("reflex_thirdparty", False),
    ],
)
def test_json_handler_writes_extras_of_reflex_loggers_only(
    capsys, name: str, kept: bool
):
    """A logger outside Reflex's own keeps the standard keys only."""
    record = logging.makeLogRecord({
        "name": name,
        "levelno": logging.INFO,
        "levelname": "INFO",
        "msg": "hello",
        "order.id": 7,
    })
    log.JsonHandler().emit(record)
    out, _ = capsys.readouterr()
    line = json.loads(out)
    standard = ["timestamp", "level", "logger", "message", "location", "pid"]
    assert list(line) == ([*standard, "order.id"] if kept else standard)
    assert (line["logger"], line["message"]) == (name, "hello")
    if kept:
        assert line["order.id"] == 7


def test_json_mode_adds_trace_ids(monkeypatch, capsys, otel_sdk):
    """Records emitted inside a span carry the span's W3C trace and span ids."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    with active_tracer().start_as_current_span("outer") as span:
        logger.info("inside")
        logger.error("failed inside")
    span_context = span.get_span_context()
    out, err = capsys.readouterr()
    for record in (json.loads(out), json.loads(err)):
        assert record["trace_id"] == f"{span_context.trace_id:032x}"
        assert record["span_id"] == f"{span_context.span_id:016x}"
        assert record["trace_flags"] == f"{span_context.trace_flags:02x}"
        assert record["trace_flags"] in {"01", "03"}


def test_console_print_json_mode_adds_trace_ids(monkeypatch, capsys, otel_sdk):
    """Plain console output in JSON mode carries the current span's ids too."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    with active_tracer().start_as_current_span("outer") as span:
        console.print("printed inside")
    span_context = span.get_span_context()
    record = json.loads(capsys.readouterr().out)
    assert record["message"] == "printed inside"
    assert record["trace_id"] == f"{span_context.trace_id:032x}"
    assert record["span_id"] == f"{span_context.span_id:016x}"


def test_json_mode_omits_trace_ids_outside_span(monkeypatch, capsys, otel_sdk):
    """With tracing on but no current span, records carry no trace ids."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    logger.info("outside")
    record = json.loads(capsys.readouterr().out)
    assert "trace_id" not in record
    assert "span_id" not in record
    assert "trace_flags" not in record


def test_json_mode_omits_trace_ids_when_tracing_disabled(monkeypatch, capsys):
    """With tracing off, records carry no trace ids."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    assert otel.enabled is False
    logger.info("untraced")
    record = json.loads(capsys.readouterr().out)
    assert "trace_id" not in record
    assert "span_id" not in record
    assert "trace_flags" not in record


def test_configure_idempotent():
    """Repeated configure calls never stack handlers."""
    log.configure()
    log.configure()
    reflex_logger = logging.getLogger("reflex")
    assert reflex_logger.handlers.count(log._console_handler()) == 1
    assert log._json_handler() not in reflex_logger.handlers
    assert all(
        not logging.getLogger(name).handlers for name in log.PACKAGE_LOGGER_NAMES
    )


def test_configure_swaps_handler_in_json_mode(monkeypatch):
    """Switching JSON mode swaps the sink instead of stacking it."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    reflex_logger = logging.getLogger("reflex")
    assert log._json_handler() in reflex_logger.handlers
    assert log._console_handler() not in reflex_logger.handlers


def test_configure_cuts_propagation_to_root():
    """Managed mode owns the terminal: records never reach root handlers."""
    root_sink = mock.Mock(spec=logging.Handler)
    root_sink.level = logging.DEBUG
    logging.getLogger().addHandler(root_sink)
    try:
        assert logging.getLogger("reflex").propagate is False
        logger.warning("managed")
        root_sink.handle.assert_not_called()
    finally:
        logging.getLogger().removeHandler(root_sink)


def test_configure_removes_file_handler_when_full_logging_is_disabled(monkeypatch):
    """Disabling full logging detaches its handler again."""
    handler = logging.NullHandler()
    monkeypatch.setattr(log, "_file_handler", lambda: handler)
    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "true")
    try:
        log.configure()
        assert handler in logging.getLogger("reflex").handlers

        monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "false")
        log.configure()
        assert handler not in logging.getLogger("reflex").handlers
    finally:
        logging.getLogger("reflex").removeHandler(handler)


def test_ensure_configured_tracks_full_logging_mode(monkeypatch):
    """Changing full logging mode through the worker path updates sinks."""
    handler = logging.NullHandler()
    monkeypatch.setattr(log, "_file_handler", lambda: handler)
    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "true")
    log.ensure_configured()
    assert handler in logging.getLogger("reflex").handlers

    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "false")
    log.ensure_configured()
    assert handler not in logging.getLogger("reflex").handlers


def test_set_log_level_env_propagation(monkeypatch):
    """Changing the level exports REFLEX_LOGLEVEL for subprocesses."""
    import os

    monkeypatch.delenv("REFLEX_LOGLEVEL", raising=False)
    log.set_log_level(LogLevel.DEBUG)
    assert os.environ.get("REFLEX_LOGLEVEL") == "debug"
    assert log.get_log_level() is LogLevel.DEBUG
    assert log.is_debug()


def test_set_log_level_rejects_strings():
    """Passing a raw string raises a TypeError."""
    with pytest.raises(TypeError):
        log.set_log_level("debug")  # pyright: ignore[reportArgumentType]


def test_set_log_level_none_is_noop():
    """Passing None keeps the current level."""
    log.set_log_level(None)
    assert log.get_log_level() is LogLevel.INFO


def test_set_log_level_in_library_mode_attaches_no_sink(library_mode):
    """Library-mode level tuning adjusts the logger but never adds sinks."""
    log.set_log_level(LogLevel.DEBUG)
    reflex_logger = logging.getLogger("reflex")
    assert reflex_logger.level == logging.DEBUG
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER]
    assert reflex_logger.propagate is True


def test_loglevel_total_ordering():
    """All comparison operators use enum position, not string order."""
    assert LogLevel.CRITICAL > LogLevel.DEBUG
    assert LogLevel.DEBUG < LogLevel.DEFAULT < LogLevel.INFO
    assert LogLevel.ERROR >= LogLevel.WARNING
    assert LogLevel.DEBUG <= LogLevel.DEBUG
    assert not LogLevel.CRITICAL < LogLevel.ERROR


def test_loglevel_to_logging_level():
    """LogLevel maps onto stdlib numeric levels."""
    assert LogLevel.DEBUG.to_logging_level() == logging.DEBUG
    assert LogLevel.DEFAULT.to_logging_level() == logging.INFO
    assert LogLevel.INFO.to_logging_level() == logging.INFO
    assert LogLevel.WARNING.to_logging_level() == logging.WARNING
    assert LogLevel.ERROR.to_logging_level() == logging.ERROR
    assert LogLevel.CRITICAL.to_logging_level() == logging.CRITICAL


def test_strip_markup():
    """Markup tags are removed; malformed markup falls back to raw text."""
    assert log.strip_markup("no markup") == "no markup"
    assert log.strip_markup("[bold]hi[/bold]") == "hi"
    assert log.strip_markup("\\[literal]") == "[literal]"
    assert log.strip_markup("[unclosed") == "[unclosed"
    # Plain text keeps an emoji code as written: it is usually not one.
    assert log.strip_markup("[bold]user:id:5[/bold] :rocket:") == "user:id:5 :rocket:"


def test_deprecate_dedupes_and_renders(capsys):
    """Deprecation warnings render once per feature and call site."""
    for _ in range(2):
        log.deprecate(
            feature_name="TestFeature",
            reason="Use something else.",
            deprecation_version="0.1.0",
            removal_version="1.0",
        )
    out, _ = capsys.readouterr()
    assert out.count("DeprecationWarning: TestFeature has been deprecated") == 1
    assert "removed in 1.0" in out


@pytest.mark.parametrize(
    "filename",
    [
        "<string>",
        "<frozen importlib._bootstrap>",
        "<frozen importlib._bootstrap_external>",
    ],
)
def test_generated_code_is_never_a_user_call_site(filename: str):
    """Code the interpreter generated has a pseudo-name, not a path.

    Args:
        filename: The pseudo-filename the generated code object carries.
    """
    assert log._is_framework_filename(filename)


@pytest.mark.parametrize("filename", ["<stdin>", "<ipython-input-3-a1b2c3d4>"])
def test_an_interactive_call_site_is_still_reported(filename: str):
    """A REPL line and a notebook cell are the user's own code.

    They are bracketed like generated code but are exactly the location a
    deprecation should name, so the rule must not swallow them.

    Args:
        filename: The pseudo-filename an interactive session carries.
    """
    assert not log._is_framework_filename(filename)


def test_an_ordinary_path_is_still_classified_by_location(tmp_path):
    """The rule must not swallow a real file outside the framework.

    Args:
        tmp_path: pytest temporary directory fixture.
    """
    assert not log._is_framework_filename(str(tmp_path / "app.py"))


def test_component_packages_are_framework_code():
    """A file in a split-out ``reflex_components_*`` package is not a user call site."""
    assert log._is_framework_filename(forms.__file__)
    assert log._is_framework_filename(reflex_components_lucide.__file__)


def _put_zip_on_sys_path(
    monkeypatch: pytest.MonkeyPatch, path: Path, files: dict[str, str]
) -> None:
    """Write a zip archive of the files and put it on sys.path with its importer cached.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        path: Where to write the archive.
        files: The content of each archive member, by name.
    """
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    monkeypatch.syspath_prepend(str(path))
    # The scan caches an importer for the archive; caching it here makes teardown drop it.
    monkeypatch.setitem(
        sys.path_importer_cache, str(path), zipimport.zipimporter(str(path))
    )


def test_framework_roots_survive_invalidated_zip_on_sys_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Framework roots are listed past a zip archive on sys.path after cache invalidation.

    A Windows console-script launcher is such an archive. From Python 3.13,
    invalidating the import caches drops zipimport's cached directory of it,
    which pkgutil reads without refilling.
    """
    _put_zip_on_sys_path(monkeypatch, tmp_path / "launcher.exe", {"__main__.py": ""})
    compute_roots = inspect.unwrap(log._exclude_paths_from_frame_info)
    roots = compute_roots()
    importlib.invalidate_caches()

    assert compute_roots() == roots


def test_component_package_in_zip_on_sys_path_is_framework_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A ``reflex_components_*`` package in a zip archive on sys.path is a framework root.

    It stays one after cache invalidation, and an archive that can no longer be
    read is skipped.
    """
    archive = tmp_path / "components.zip"
    _put_zip_on_sys_path(
        monkeypatch, archive, {"reflex_components_zipped/__init__.py": ""}
    )
    compute_roots = inspect.unwrap(log._exclude_paths_from_frame_info)
    archive_root = archive.resolve()

    def roots_in_archive() -> list[Path]:
        return [root for root in compute_roots() if root.is_relative_to(archive_root)]

    assert roots_in_archive() == [archive_root / "reflex_components_zipped"]
    importlib.invalidate_caches()
    assert roots_in_archive() == [archive_root / "reflex_components_zipped"]

    # Simulate an unreadable archive without deleting it on disk (avoids Windows WinError 32).
    original_read_directory = zipimport._read_directory  # pyright: ignore[reportAttributeAccessIssue]

    def fail_for_archive(path: str) -> object:
        """Raise `ZipImportError` when reloading the temporary test archive.

        Args:
            path: Archive path passed to `zipimport._read_directory`.

        Returns:
            Parsed directory mapping for any other archive path.

        Raises:
            ZipImportError: Always raised for `archive_root`.
        """
        if Path(path).resolve() == archive_root:
            msg = f"can't open Zip file: {path!r}"
            raise zipimport.ZipImportError(msg, path=path)
        return original_read_directory(path)

    monkeypatch.setattr(zipimport, "_read_directory", fail_for_archive)
    importlib.invalidate_caches()
    assert roots_in_archive() == []


def test_deprecate_skips_frames_compiled_from_strings(capsys):
    """A `<string>` code object is not a user call site, so the location skips it."""
    namespace: dict[str, object] = {}
    exec(
        "def emit():\n"
        "    log.deprecate(feature_name='StringFeature', reason='Use x.',"
        " deprecation_version='0.1.0', removal_version='1.0')\n",
        {"log": log},
        namespace,
    )
    namespace["emit"]()  # pyright: ignore[reportCallIssue]
    out, _ = capsys.readouterr()
    assert "<string>" not in out
    assert "test_log.py" in out


def test_deprecate_json_extras(monkeypatch, capsys):
    """Deprecations carry structured metadata in JSON mode."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    log.deprecate(
        feature_name="JsonFeature",
        reason="Use [bold]something else[/bold].",
        deprecation_version="0.1.0",
        removal_version="1.0",
    )
    out, _ = capsys.readouterr()
    record = json.loads(out)
    assert record["feature_name"] == "JsonFeature"
    assert "[bold]" not in record["message"]
    assert record["deprecation_version"] == "0.1.0"
    assert record["removal_version"] == "1.0"
    assert record["kind"] == "deprecation"


@pytest.mark.parametrize(
    ("reason", "deprecation_version", "expected"),
    [
        (
            "",
            "0.1.0",
            "Feature has been deprecated in version 0.1.0. It will be completely removed in 1.0.",
        ),
        (
            "Use x.",
            "",
            "Feature has been deprecated. Use x. It will be completely removed in 1.0.",
        ),
        ("", "", "Feature has been deprecated. It will be completely removed in 1.0."),
    ],
)
def test_deprecate_omits_empty_reason_and_version(
    monkeypatch, capsys, reason: str, deprecation_version: str, expected: str
):
    """An empty reason or deprecation version is left out of the message and record.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        capsys: pytest stdout/stderr capture fixture.
        reason: The reason passed to the deprecation.
        deprecation_version: The deprecation version passed to the deprecation.
        expected: The message without its call-site suffix.
    """
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    log.deprecate(
        feature_name="Feature",
        reason=reason,
        deprecation_version=deprecation_version,
        removal_version="1.0",
    )
    out, _ = capsys.readouterr()
    record = json.loads(out)
    assert record["message"] == f"{expected} ({record['location']})"
    assert record.get("deprecation_version") == (deprecation_version or None)


def test_timing_logs_at_debug(capsys):
    """The timing context manager emits a debug record with the duration."""
    log.set_log_level(LogLevel.DEBUG)
    with log.timing(logger, "block"):
        pass
    out, _ = capsys.readouterr()
    assert out.startswith("Debug: [timing] block: ")


def test_console_shims_delegate(capsys):
    """Legacy console helpers route through the pipeline and warn once."""
    console.info("legacy info")
    console.warn("legacy warn")
    console.error("legacy error")
    out, err = capsys.readouterr()
    out_lines = out.splitlines()
    assert "Info: legacy info" in out_lines
    assert "Warning: legacy warn" in out_lines
    assert "legacy error" in err.splitlines()
    assert "console.info has been deprecated" in out.replace("\n", " ")


def test_console_info_preserves_rich_print_kwargs(monkeypatch):
    """The deprecated info helper retains its Rich print contract."""
    rich_console = mock.Mock()
    monkeypatch.setattr(console, "_console", rich_console)
    monkeypatch.setattr(console, "_shim_deprecation", mock.Mock())

    console.info("[bold]message[/bold]", markup=False, soft_wrap=True)

    rich_console.print.assert_called_once_with(
        "[cyan]Info: [bold]message[/bold][/cyan]",
        markup=False,
        soft_wrap=True,
    )


def test_console_log_preserves_rich_log_rendering(monkeypatch):
    """The deprecated log helper still delegates to Rich Console.log."""
    rich_console = mock.Mock()
    monkeypatch.setattr(console, "_console", rich_console)
    monkeypatch.setattr(console, "_shim_deprecation", mock.Mock())

    console.log("message", justify="left")

    rich_console.log.assert_called_once_with("message", justify="left")


def test_console_debug_progress_preserves_file_log(monkeypatch):
    """Progress-bound debug output retains its legacy file-log behavior."""
    progress = mock.Mock()
    print_to_log_file = mock.Mock()
    monkeypatch.setattr(console, "_shim_deprecation", mock.Mock())
    monkeypatch.setattr(console, "is_debug", lambda: True)
    monkeypatch.setattr(console, "should_use_log_file_console", lambda: True)
    monkeypatch.setattr(console, "print_to_log_file", print_to_log_file)

    console.debug("message", progress=progress, markup=False)

    progress.console.print.assert_called_once_with(
        "[purple]Debug: message[/purple]", markup=False
    )
    print_to_log_file.assert_called_once_with(
        "[purple]Debug: message[/purple]", markup=False
    )


def test_console_deprecate_delegates_to_log(monkeypatch):
    """The public console deprecation helper uses the shared log pipeline."""
    log_deprecate = mock.Mock()
    monkeypatch.setattr(log, "deprecate", log_deprecate)

    console.deprecate(
        feature_name="OldFeature",
        reason="Use NewFeature.",
        deprecation_version="0.9.9",
        removal_version="1.0",
        dedupe=False,
        markup=False,
    )

    log_deprecate.assert_called_once_with(
        feature_name="OldFeature",
        reason="Use NewFeature.",
        deprecation_version="0.9.9",
        removal_version="1.0",
        dedupe=False,
        markup=False,
    )


def test_deprecate_preserves_rich_print_kwargs(monkeypatch):
    """Legacy Rich options are passed through the shared logging pipeline."""
    rich_console = mock.Mock()
    monkeypatch.setattr(log, "_console", rich_console)

    console.deprecate(
        feature_name="RichFeature",
        reason="[bold]Use something else[/bold].",
        deprecation_version="0.9.9",
        removal_version="1.0",
        dedupe=False,
        markup=False,
        soft_wrap=True,
    )

    print_kwargs = rich_console.print.call_args.kwargs
    assert print_kwargs["markup"] is False
    assert print_kwargs["soft_wrap"] is True
    assert "[bold]Use something else[/bold]" in rich_console.print.call_args.args[0]


def test_console_print_json_mode(monkeypatch, capsys):
    """console.print stays machine-readable in JSON mode."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    console.print("plain [bold]message[/bold]")
    out, _ = capsys.readouterr()
    record = json.loads(out)
    assert record["message"] == "plain message"
    assert record["level"] == "info"


def test_console_rule_json_mode(monkeypatch, capsys):
    """console.rule emits nothing in JSON mode."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    console.rule("Section")
    out, _ = capsys.readouterr()
    assert out == ""


def test_console_json_mode_preserves_severity(monkeypatch, capsys):
    """Legacy helpers keep their severity in the JSON stream."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    console.error("boom")
    console.warn("careful")
    console.success("done")
    out, err = capsys.readouterr()
    # Every line stays parseable; index by message so an unrelated record
    # (a deprecation warning from the helper itself) cannot break this.
    records = {
        record["message"]: record
        for record in map(json.loads, (out + err).splitlines())
    }
    assert records["boom"]["level"] == "error"
    assert records["Warning: careful"]["level"] == "warning"
    assert records["Success: done"]["level"] == "success"


def test_console_log_json_mode(monkeypatch, capsys):
    """console.log emits a JSON record instead of a timestamped rich line."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    console.log("compiling app")
    out, _ = capsys.readouterr()
    messages = [json.loads(line)["message"] for line in out.splitlines()]
    assert "compiling app" in messages


def test_console_print_table_json_mode(monkeypatch, capsys):
    """Tables stay in the machine-readable stream as structured rows."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    console.print_table([["app", "running"]], headers=["name", "status"])
    out, _ = capsys.readouterr()
    assert json.loads(out)["table"] == {
        "headers": ["name", "status"],
        "rows": [["app", "running"]],
    }


def test_poor_progress_json_mode(monkeypatch, capsys):
    """The fallback progress bar does not write plain text in JSON mode."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    progress = console.PoorProgress()
    progress.advance(progress.add_task("compile", total=2))
    out, _ = capsys.readouterr()
    assert json.loads(out)["message"] == "Progress: 1/2"


def _file_record(msg: str, *, rich: bool = False) -> logging.LogRecord:
    record = logging.LogRecord(
        name="reflex.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=None,
    )
    if rich:
        record.rich = True
    return record


def test_file_formatter_strips_markup_only_when_opted_in():
    """The file formatter strips markup from rich records and no others."""
    formatter = log._FileFormatter("[{asctime}] {levelname}: {message}", style="{")
    formatted = formatter.format(_file_record("[orange1]careful[/orange1]", rich=True))
    assert formatted.endswith(" WARNING: careful")
    assert formatted.startswith("[")
    assert formatter.format(_file_record("foo[bar]")).endswith(" WARNING: foo[bar]")


def test_log_file_path_honors_env(monkeypatch, tmp_path):
    """REFLEX_LOG_FILE overrides the default log file location."""
    log_file = tmp_path / "my.log"
    monkeypatch.setenv("REFLEX_LOG_FILE", str(log_file))
    assert log._log_file_path() == log_file


def test_log_file_path_creates_parent_of_configured_path(monkeypatch, tmp_path):
    """A configured path pointing into a new directory is made writable."""
    log_file = tmp_path / "nested" / "dir" / "my.log"
    monkeypatch.setenv("REFLEX_LOG_FILE", str(log_file))
    assert log._log_file_path() == log_file
    assert log_file.parent.is_dir()


def test_console_and_pipeline_share_one_log_file(monkeypatch, tmp_path):
    """Legacy console file output lands in the pipeline's log file."""
    log_file = tmp_path / "full.log"
    handler = logging.FileHandler(log_file, mode="w", encoding="utf-8")
    monkeypatch.setattr(log, "_file_handler", lambda: handler)
    # Bypass the ``once`` cache so the console reopens against this handler.
    monkeypatch.setattr(
        console,
        "log_file_console",
        console.log_file_console.__wrapped__,  # pyright: ignore[reportFunctionMemberAccess]
    )
    reflex_logger = logging.getLogger("reflex")
    reflex_logger.addHandler(handler)
    try:
        console.print_to_log_file("from the legacy console")
        logger.warning("from the logging pipeline")
        handler.flush()
        contents = log_file.read_text(encoding="utf-8")
    finally:
        reflex_logger.removeHandler(handler)
        handler.close()
    assert "from the legacy console" in contents
    assert "from the logging pipeline" in contents


def _fresh_file_handler(
    monkeypatch, tmp_path: Path
) -> tuple[logging.FileHandler, Path]:
    """Create a real file handler on a temp path, bypassing the once cache.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        tmp_path: The pytest tmp_path fixture.

    Returns:
        The handler and the log file path it writes to.
    """
    log_file = tmp_path / "full.log"
    monkeypatch.setenv("REFLEX_LOG_FILE", str(log_file))
    handler = log._file_handler.__wrapped__()  # pyright: ignore[reportFunctionMemberAccess]
    monkeypatch.setattr(log, "_file_handler", lambda: handler)
    return handler, log_file


def test_file_handler_survives_external_dictconfig(monkeypatch, tmp_path):
    """Records keep landing in the log file after dictConfig closes the handler.

    granian's worker startup runs ``logging.config.dictConfig``, whose
    ``_clearExistingHandlers`` closes every fork-inherited handler; the file
    handler must reopen (appending, not truncating) instead of silently
    dropping every worker-side record.
    """
    import logging.config

    handler, log_file = _fresh_file_handler(monkeypatch, tmp_path)
    monkeypatch.setenv("REFLEX_ENABLE_FULL_LOGGING", "true")
    log.configure()
    try:
        logger.warning("before the worker dictConfig")
        logging.config.dictConfig({"version": 1, "disable_existing_loggers": False})
        logger.warning("after the worker dictConfig")
    finally:
        logging.getLogger("reflex").removeHandler(handler)
        handler.close()
    contents = log_file.read_text(encoding="utf-8")
    assert "before the worker dictConfig" in contents
    assert "after the worker dictConfig" in contents


def test_log_file_console_targets_file_after_external_close(
    monkeypatch, tmp_path, capsys
):
    """A file console created after the handler was closed writes to the file.

    Before the fix, ``log_file_stream()`` returned the closed handler's
    ``None`` stream and rich fell back to stdout, leaking plain text into the
    ``--json`` output of granian workers.
    """
    handler, log_file = _fresh_file_handler(monkeypatch, tmp_path)
    monkeypatch.setattr(
        console,
        "log_file_console",
        console.log_file_console.__wrapped__,  # pyright: ignore[reportFunctionMemberAccess]
    )
    try:
        # What granian's post-fork dictConfig does to every existing handler.
        handler.close()
        console.print_to_log_file("worker record")
    finally:
        handler.close()
    out, _ = capsys.readouterr()
    assert out == ""
    assert "worker record" in log_file.read_text(encoding="utf-8")


def test_cached_log_file_console_survives_external_close(monkeypatch, tmp_path, capsys):
    """A file console created before the close keeps writing to the file."""
    handler, log_file = _fresh_file_handler(monkeypatch, tmp_path)
    file_console = console.log_file_console.__wrapped__()  # pyright: ignore[reportFunctionMemberAccess]
    monkeypatch.setattr(console, "log_file_console", lambda: file_console)
    try:
        console.print_to_log_file("record before close")
        handler.close()
        console.print_to_log_file("record after close")
    finally:
        handler.close()
    out, _ = capsys.readouterr()
    assert out == ""
    contents = log_file.read_text(encoding="utf-8")
    assert "record before close" in contents
    assert "record after close" in contents


def test_file_handler_truncates_previous_run(monkeypatch, tmp_path):
    """A fresh handler still truncates a file left over from a previous run."""
    log_file = tmp_path / "full.log"
    log_file.write_text("records from a previous run\n", encoding="utf-8")
    monkeypatch.setenv("REFLEX_LOG_FILE", str(log_file))
    handler = log._file_handler.__wrapped__()  # pyright: ignore[reportFunctionMemberAccess]
    handler.close()
    assert log_file.read_text(encoding="utf-8") == ""


def test_every_logging_package_root_is_registered():
    """Workspace packages that log must appear in PACKAGE_LOGGER_NAMES.

    Loggers do not propagate across top-level package names, so a package
    missing from the tuple silently escapes the reflex logger hierarchy.
    """
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[4]
    missing = {
        src.name
        for src in (repo_root / "packages").glob("*/src/*")
        if src.is_dir()
        and src.name not in log.PACKAGE_LOGGER_NAMES
        and any(
            "logging.getLogger(__name__)" in path.read_text(encoding="utf-8")
            for path in src.rglob("*.py")
        )
    }
    assert not missing, (
        f"add {sorted(missing)} to reflex_base.utils.log.PACKAGE_LOGGER_NAMES so "
        "their records join the reflex logger hierarchy"
    )


def test_bootstrap_parents_package_loggers_under_reflex(library_mode):
    """Every package logger chains to root through the ``reflex`` logger."""
    log.bootstrap()
    reflex_logger = logging.getLogger("reflex")
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER]
    assert reflex_logger.propagate is True
    for name in log.PACKAGE_LOGGER_NAMES:
        package_logger = logging.getLogger(name)
        assert package_logger.parent is reflex_logger
        assert package_logger.propagate is True
        assert package_logger.level == logging.NOTSET
    # Loggers created after bootstrap join the chain through their package root.
    deep = logging.getLogger("reflex_base.brand.new_child")
    parents = []
    node = deep
    while node := node.parent:
        parents.append(node)
    assert reflex_logger in parents
    assert parents[-1] is logging.getLogger()


def test_bootstrap_preserves_application_logger_config(library_mode):
    """An app's own level on a package logger survives bootstrap."""
    package_logger = logging.getLogger(log.PACKAGE_LOGGER_NAMES[0])
    package_logger.setLevel(logging.CRITICAL)
    try:
        log.bootstrap()
        assert package_logger.level == logging.CRITICAL
    finally:
        package_logger.setLevel(logging.NOTSET)


def test_bootstrap_never_attaches_sinks(monkeypatch):
    """Import-time bootstrap only reparents; sinks wait for ensure_configured.

    Attaching sinks needs ``reflex_base.environment``, which imports the
    component tree, so doing it at import time can close a circular import
    (``vars`` -> ``console`` -> ``log`` -> ``environment`` -> ``vars``).
    """
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    log._reset()
    log.bootstrap()
    assert not log._configured
    assert log._console_handler() not in logging.getLogger("reflex").handlers
    log.ensure_configured()
    assert log._console_handler() in logging.getLogger("reflex").handlers


def test_managed_worker_can_import_vars_first():
    """A managed worker importing ``reflex_base.vars`` before anything else works."""
    subprocess.run(
        [sys.executable, "-c", "import reflex_base.vars"],
        check=True,
        env={**os.environ, log._MANAGED_ENV_VAR: "true"},
    )


def test_library_mode_records_propagate_to_root(library_mode, caplog):
    """Without the CLI, records reach root for the app (and pytest) to capture."""
    log.bootstrap()
    with caplog.at_level(logging.INFO, logger="reflex"):
        logger.info("through the root")
    assert "through the root" in caplog.text


def test_library_mode_strips_markup_from_opted_in_records(library_mode, caplog):
    """Outside the CLI a ``rich=True`` record reaches root as plain text.

    Nothing there renders markup, so its tags and escapes would print
    literally. A record that did not opt in is passed on untouched.
    """
    with caplog.at_level(logging.INFO, logger="reflex"):
        logger.error(
            r"Delete the [bold]%s[/bold] directory \[now]",
            "/tmp/a[1]",
            extra={"rich": True},
        )
        logger.info("got [red]%s[/red] of type dict[str, str]", "x")
    assert [
        (record.msg, record.args, record.getMessage(), getattr(record, "rich", None))
        for record in caplog.records
    ] == [
        (
            "Delete the /tmp/a[1] directory [now]",
            (),
            "Delete the /tmp/a[1] directory [now]",
            False,
        ),
        (
            "got [red]%s[/red] of type dict[str, str]",
            ("x",),
            "got [red]x[/red] of type dict[str, str]",
            None,
        ),
    ]


def test_library_mode_keeps_emoji_codes_in_escaped_text(library_mode, caplog):
    """Escaped text logged with markup reaches the application character for character."""
    text = "KeyError: user:id:5 not in cache[users]"
    with caplog.at_level(logging.ERROR, logger="reflex"):
        logger.error(escape(text), extra={"rich": True})
    assert [record.getMessage() for record in caplog.records] == [text]


def _deprecate_with_bracketed_text(monkeypatch: pytest.MonkeyPatch) -> str:
    """Log a deprecation with a bracketed name and call site and a markup reason.

    Args:
        monkeypatch: The fixture used to place the call site in a ``[slug]`` directory.

    Returns:
        The message, as it should be printed.
    """
    frame = mock.Mock()
    frame.f_code.co_filename = str(Path.cwd() / "app" / "[slug]" / "page.py")
    frame.f_lineno = 7
    monkeypatch.setattr(log, "_get_first_non_framework_frame", lambda: frame)
    log.deprecate(
        feature_name="rx.foo(items: list[str])",
        reason="Pass [bold]items[/bold] to rx.bar instead",
        deprecation_version="0.9.0",
        removal_version="1.0",
        dedupe=False,
    )
    return (
        "rx.foo(items: list[str]) has been deprecated in version 0.9.0. "
        "Pass items to rx.bar instead. It will be completely removed in 1.0. "
        f"({Path('app') / '[slug]' / 'page.py'}:7)"
    )


def test_deprecate_keeps_bracketed_text_in_library_mode(
    library_mode, monkeypatch: pytest.MonkeyPatch, caplog
):
    """A deprecation's name and call site are text; only its reason is markup.

    Read as markup, ``list[str]`` or a ``[slug]`` path segment would be taken
    for a tag and dropped by the plain-text handler.
    """
    with caplog.at_level(logging.WARNING, logger="reflex"):
        expected = _deprecate_with_bracketed_text(monkeypatch)
    assert [record.getMessage() for record in caplog.records] == [expected]


def test_deprecate_keeps_bracketed_text_on_the_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys
):
    """The terminal prints a deprecation's bracketed name and call site too."""
    monkeypatch.setattr(log, "_console", Console(highlight=False, width=1000))
    expected = _deprecate_with_bracketed_text(monkeypatch)
    out, _ = capsys.readouterr()
    assert out == f"DeprecationWarning: {expected}\n"


def test_managed_mode_detaches_the_plain_text_handler(library_mode, monkeypatch):
    """The sinks render markup themselves, so the stripper leaves with library mode."""
    reflex_logger = logging.getLogger("reflex")
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER]
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    log.configure()
    assert reflex_logger.handlers == [log._console_handler()]
    log._reset()
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER]


def test_plain_text_handler_goes_ahead_of_earlier_handlers(
    library_mode, monkeypatch: pytest.MonkeyPatch
):
    """A handler on the ``reflex`` logger before reflex loads still gets plain text.

    An application sets up logging before it imports reflex (a server's
    ``--log-config``, the top of its entry point), and a logger calls its
    handlers in order, so the stripper has to be the first of them.
    """
    reflex_logger = logging.getLogger("reflex")
    earlier = _Capture()
    monkeypatch.setattr(reflex_logger, "handlers", [earlier])
    log.bootstrap()
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER, earlier]
    log.bootstrap()
    assert reflex_logger.handlers == [log._PLAIN_TEXT_HANDLER, earlier]
    logging.getLogger("reflex.utils.somewhere").warning(
        "run [bold]reflex db init[/bold]", extra={"rich": True}
    )
    assert earlier.messages == ["run reflex db init"]


class _Capture(logging.Handler):
    """Keep the messages of the records handed to it."""

    def __init__(self, level: int = logging.NOTSET):
        """Create the handler with nothing captured.

        Args:
            level: The lowest level handled.
        """
        super().__init__(level)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord):
        """Capture a record's message.

        Args:
            record: The log record.
        """
        self.messages.append(record.getMessage())


class _Silent(_Capture):
    """A handler that declares it stands aside, as the reflex-otel bridge does."""

    emitting = False

    def handle(self, record: logging.LogRecord) -> bool:
        """Drop a record.

        Args:
            record: The log record.

        Returns:
            False, since nothing is emitted.
        """
        return False


@pytest.mark.parametrize(
    ("attach_to", "handler_type", "last_resort_prints"),
    [
        (None, None, True),
        ("reflex", _Silent, True),
        ("", _Capture, False),
        ("reflex", _Capture, False),
        ("reflex.utils", _Capture, False),
    ],
)
def test_plain_text_handler_leaves_last_resort_output(
    library_mode,
    monkeypatch: pytest.MonkeyPatch,
    attach_to: str | None,
    handler_type: type[_Capture] | None,
    last_resort_prints: bool,
):
    """With no other handler, lastResort still prints, once and without markup.

    A logger hierarchy with any handler skips ``logging.lastResort``, so the
    plain-text handler stands in for it unless some other handler, on any
    logger the record passes, takes the record.
    """
    last_resort = _Capture(logging.WARNING)
    monkeypatch.setattr(logging, "lastResort", last_resort)
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    other = None
    if attach_to is not None and handler_type is not None:
        other = handler_type()
        target = logging.getLogger(attach_to)
        monkeypatch.setattr(target, "handlers", [*target.handlers, other])
    source = logging.getLogger("reflex.utils.somewhere")
    source.warning("run [bold]reflex db init[/bold]", extra={"rich": True})
    source.info("below last resort")
    plain = ["run reflex db init"]
    assert last_resort.messages == (plain if last_resort_prints else [])
    if other is not None:
        # A handler below the reflex logger runs ahead of the stripper.
        expected = (
            ["run [bold]reflex db init[/bold]"]
            if attach_to == "reflex.utils"
            else plain
        )
        assert other.messages == ([] if handler_type is _Silent else expected)


class _Formatting(logging.Handler):
    """Format each record as a stream handler does, counting the failures."""

    def __init__(self, level: int = logging.NOTSET):
        """Create the handler with nothing formatted.

        Args:
            level: The lowest level handled.
        """
        super().__init__(level)
        self.messages: list[str] = []
        self.errors: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord):
        """Format a record, reporting a failure through handleError.

        Args:
            record: The log record.
        """
        try:
            self.messages.append(self.format(record))
        except Exception:
            self.handleError(record)

    def handleError(self, record: logging.LogRecord):
        """Keep a record that failed to format.

        Args:
            record: The log record.
        """
        self.errors.append(record)


@pytest.mark.parametrize("on_root", [True, False])
def test_plain_text_handler_leaves_a_format_error_to_the_printing_handler(
    library_mode, monkeypatch: pytest.MonkeyPatch, on_root: bool
):
    """A markup record whose args do not fit its message never raises in the caller.

    The handler that prints the record reports the failure, once, as it does
    for a record without markup; the record reaches it unchanged.
    """
    printer = _Formatting(logging.WARNING)
    unused = _Formatting(logging.WARNING)
    own_errors: list[logging.LogRecord] = []
    monkeypatch.setattr(log._PLAIN_TEXT_HANDLER, "handleError", own_errors.append)
    monkeypatch.setattr(logging, "lastResort", unused if on_root else printer)
    monkeypatch.setattr(logging.getLogger(), "handlers", [printer] if on_root else [])
    args = ("only one",)
    logging.getLogger("reflex.utils.somewhere").error(
        "[bold]%s[/bold] and %s", *args, extra={"rich": True}
    )
    assert [
        (record.msg, record.args, getattr(record, "rich", None))
        for record in printer.errors
    ] == [("[bold]%s[/bold] and %s", args, True)]
    assert (printer.messages, unused.messages, unused.errors) == ([], [], [])
    # Reporting it in the plain-text handler too would print the error twice.
    assert own_errors == []


class _Broken(_Capture):
    """A handler whose ``emitting`` cannot be read."""

    @property
    def emitting(self) -> bool:
        """Fail, as a handler's own property might.

        Raises:
            RuntimeError: Always.
        """
        msg = "emitting is broken"
        raise RuntimeError(msg)


def test_plain_text_handler_never_raises_into_the_caller(
    library_mode, monkeypatch: pytest.MonkeyPatch
):
    """A failure inside the plain-text handler is reported, not raised.

    It goes through the handler's own handleError, once, and the record still
    carries on, stripped, to the other handlers.
    """
    last_resort = _Capture(logging.WARNING)
    broken = _Broken()
    own_errors: list[logging.LogRecord] = []
    monkeypatch.setattr(logging, "lastResort", last_resort)
    monkeypatch.setattr(logging.getLogger(), "handlers", [broken])
    monkeypatch.setattr(log._PLAIN_TEXT_HANDLER, "handleError", own_errors.append)
    logging.getLogger("reflex.utils.somewhere").warning(
        "run [bold]reflex db init[/bold]", extra={"rich": True}
    )
    assert [
        (record.msg, record.args, getattr(record, "rich", None))
        for record in own_errors
    ] == [("run reflex db init", (), False)]
    assert (broken.messages, last_resort.messages) == (["run reflex db init"], [])


def test_import_reflex_stays_light():
    """``import reflex`` must not drag in the log pipeline or rich.

    The pipeline self-bootstraps when its module first loads (which importing
    ``reflex_base.utils.console`` guarantees), so the root package import can
    stay lazy.
    """
    script = (
        "import sys\n"
        "import reflex\n"
        "assert 'reflex_base.utils.log' not in sys.modules, 'log loaded eagerly'\n"
        "assert 'rich' not in sys.modules, 'rich loaded eagerly'\n"
        "import logging\n"
        "import reflex_base.utils.console\n"
        "assert logging.getLogger('reflex_base').parent is logging.getLogger('reflex')\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_traceback_file_paths_are_not_wrapped(monkeypatch, capsys):
    """Tracebacks print without word-wrapping so file paths survive intact."""
    monkeypatch.setattr(
        log, "_console_stderr", Console(stderr=True, highlight=False, width=40)
    )
    try:
        _ = 1 / 0
    except ZeroDivisionError:
        logger.exception("failed")
    _, err = capsys.readouterr()
    assert f'File "{__file__}"' in err


def test_deprecate_json_location_is_user_frame(monkeypatch, capsys):
    """Deprecation JSON records locate the user call site, not the framework."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    log.deprecate(
        feature_name="LocatedFeature",
        reason="Use something else.",
        deprecation_version="0.1.0",
        removal_version="1.0",
    )
    out, _ = capsys.readouterr()
    location = json.loads(out)["location"]
    path, _, lineno = location.rpartition(":")
    assert Path(path).name == Path(__file__).name
    assert lineno.isdigit()


def test_reserve_stdout_moves_log_records_to_stderr(capsys):
    """While stdout is reserved, log records render to stderr instead."""
    log.reserve_stdout()
    logger.info("progress")
    out, err = capsys.readouterr()
    assert out == ""
    assert "progress" in err


def test_reserve_stdout_moves_console_output_to_stderr(capsys):
    """Console prints, tables and rules follow the log records."""
    log.reserve_stdout()
    console.print("a message")
    console.print_table([["one"]], headers=["col"])
    console.rule("a rule")
    out, err = capsys.readouterr()
    assert out == ""
    assert "a message" in err
    assert "one" in err
    assert "a rule" in err


def test_reserve_stdout_moves_json_records_to_stderr(monkeypatch, capsys):
    """JSON log records move too: they are still messages, not the document."""
    monkeypatch.setenv("REFLEX_LOG_JSON", "true")
    log.configure()
    log.reserve_stdout()
    logger.info("progress")
    out, err = capsys.readouterr()
    assert out == ""
    assert json.loads(err)["message"] == "progress"


def test_releasing_the_reservation_restores_stdout(capsys):
    """Human-readable output goes back to stdout once the document is done."""
    log.reserve_stdout()
    log.reserve_stdout(False)
    logger.info("progress")
    out, _ = capsys.readouterr()
    assert "progress" in out


def test_reset_releases_the_reservation():
    """Teardown cannot leave a later command writing to the wrong stream."""
    log.reserve_stdout()
    log._reset()
    assert log.is_stdout_reserved() is False
