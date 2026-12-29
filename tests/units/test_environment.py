"""Tests for the environment module."""

import dataclasses
import enum
import logging
import os
import sys
import tempfile
from collections.abc import Iterator, Mapping
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any
from unittest.mock import patch

import pytest
from reflex_base import constants
from reflex_base.environment import (
    EnvironmentVariables,
    EnvVar,
    ExistingPath,
    PerformanceMode,
    SequenceOptions,
    _InvalidPlugin,
    _load_dotenv_from_files,
    _on_env_var_set,
    _paths_from_env_files,
    _paths_from_environment,
    env_var,
    environment,
    get_default_value_for_field,
    get_type_hints_environment,
    interpret_boolean_env,
    interpret_enum_env,
    interpret_env_var_value,
    interpret_existing_path_env,
    interpret_int_env,
    interpret_path_env,
    interpret_plugin_class_env,
    interpret_plugin_env,
    interpret_timedelta_env,
    oplock_hold_time,
    state_manager_disk_debounce,
)
from reflex_base.plugins import Plugin
from reflex_base.utils.exceptions import EnvironmentVarValueError


class TestPlugin(Plugin):
    """Test plugin for testing purposes."""


class NeedsArgsPlugin(Plugin):
    """Test plugin whose constructor requires arguments (cannot auto-instantiate)."""

    def __init__(self, required):
        """Initialize, requiring an argument.

        Args:
            required: A required positional argument.
        """
        self.required = required


class _TestEnum(enum.Enum):
    """Test enum for testing purposes."""

    VALUE1 = "value1"
    VALUE2 = "value2"


class TestInterpretFunctions:
    """Test the interpret functions."""

    def test_interpret_boolean_env_true_values(self):
        """Test boolean interpretation with true values."""
        true_values = ["true", "1", "yes", "y", "TRUE", "True", "YES", "Y"]
        for value in true_values:
            assert interpret_boolean_env(value, "TEST_FIELD") is True

    def test_interpret_boolean_env_false_values(self):
        """Test boolean interpretation with false values."""
        false_values = ["false", "0", "no", "n", "FALSE", "False", "NO", "N"]
        for value in false_values:
            assert interpret_boolean_env(value, "TEST_FIELD") is False

    def test_interpret_boolean_env_invalid_value(self):
        """Test boolean interpretation with invalid values."""
        with pytest.raises(EnvironmentVarValueError, match="Invalid boolean value"):
            interpret_boolean_env("invalid", "TEST_FIELD")

    def test_interpret_int_env_valid(self):
        """Test integer interpretation with valid values."""
        assert interpret_int_env("42", "TEST_FIELD") == 42
        assert interpret_int_env("-10", "TEST_FIELD") == -10
        assert interpret_int_env("0", "TEST_FIELD") == 0

    def test_interpret_int_env_invalid(self):
        """Test integer interpretation with invalid values."""
        with pytest.raises(EnvironmentVarValueError, match="Invalid integer value"):
            interpret_int_env("not_a_number", "TEST_FIELD")

    def test_interpret_path_env(self):
        """Test path interpretation."""
        result = interpret_path_env("/some/path", "TEST_FIELD")
        assert isinstance(result, Path)
        assert str(result) == str(Path("/some/path"))

    def test_interpret_existing_path_env_valid(self):
        """Test existing path interpretation with valid path."""
        with tempfile.TemporaryDirectory() as temp_dir:
            result = interpret_existing_path_env(temp_dir, "TEST_FIELD")
            assert isinstance(result, Path)
            assert result.exists()

    def test_interpret_existing_path_env_invalid(self):
        """Test existing path interpretation with non-existent path."""
        with pytest.raises(EnvironmentVarValueError, match="Path does not exist"):
            interpret_existing_path_env("/non/existent/path", "TEST_FIELD")

    def test_interpret_plugin_env_valid(self):
        """Test plugin interpretation with valid plugin."""
        result = interpret_plugin_env(
            "tests.units.test_environment.TestPlugin", "TEST_FIELD"
        )
        assert isinstance(result, TestPlugin)

    def test_interpret_plugin_env_invalid_format(self):
        """Test plugin interpretation with invalid format returns an _InvalidPlugin."""
        result = interpret_plugin_env("invalid_format", "TEST_FIELD")
        assert isinstance(result, _InvalidPlugin)
        assert result.spec == "invalid_format"
        assert "Invalid plugin value" in result.error

    def test_interpret_plugin_env_import_error(self):
        """Test plugin interpretation with import error returns an _InvalidPlugin."""
        result = interpret_plugin_env("non.existent.module.Plugin", "TEST_FIELD")
        assert isinstance(result, _InvalidPlugin)
        assert "Failed to import module" in result.error

    def test_interpret_plugin_env_missing_class(self):
        """A missing attribute returns an _InvalidPlugin recording the lookup failure."""
        result = interpret_plugin_env(
            "tests.units.test_environment.NonExistentPlugin", "TEST_FIELD"
        )
        assert isinstance(result, _InvalidPlugin)
        assert "Failed to get plugin class" in result.error

    def test_interpret_plugin_env_invalid_class(self):
        """An existing non-Plugin class returns an _InvalidPlugin."""
        result = interpret_plugin_env(
            "tests.units.test_environment._TestEnum", "TEST_FIELD"
        )
        assert isinstance(result, _InvalidPlugin)
        assert "Invalid plugin class" in result.error

    def test_interpret_plugin_env_instantiation_error(self):
        """A plugin whose constructor fails returns an _InvalidPlugin, not a raise."""
        result = interpret_plugin_env(
            "tests.units.test_environment.NeedsArgsPlugin", "TEST_FIELD"
        )
        assert isinstance(result, _InvalidPlugin)
        assert "failed to instantiate" in result.error

    def test_interpret_plugin_env_valid_does_not_return_invalid(self):
        """A valid plugin spec still returns a real instance, never an _InvalidPlugin."""
        result = interpret_plugin_env(
            "tests.units.test_environment.TestPlugin", "TEST_FIELD"
        )
        assert isinstance(result, TestPlugin)
        assert not isinstance(result, _InvalidPlugin)

    def test_interpret_plugin_class_env_valid(self):
        """Test plugin class interpretation returns the class, not an instance."""
        result = interpret_plugin_class_env(
            "tests.units.test_environment.TestPlugin", "TEST_FIELD"
        )
        assert result is TestPlugin

    def test_interpret_plugin_class_env_invalid_format(self):
        """Test plugin class interpretation with invalid format."""
        with pytest.raises(EnvironmentVarValueError, match="Invalid plugin value"):
            interpret_plugin_class_env("invalid_format", "TEST_FIELD")

    def test_interpret_plugin_class_env_import_error(self):
        """Test plugin class interpretation with import error."""
        with pytest.raises(EnvironmentVarValueError, match="Failed to import module"):
            interpret_plugin_class_env("non.existent.module.Plugin", "TEST_FIELD")

    def test_interpret_plugin_class_env_invalid_class(self):
        """Test plugin class interpretation with an existing non-Plugin class."""
        with pytest.raises(EnvironmentVarValueError, match="Invalid plugin class"):
            interpret_plugin_class_env(
                "tests.units.test_environment._TestEnum", "TEST_FIELD"
            )

    def test_interpret_enum_env_valid(self):
        """Test enum interpretation with valid values."""
        result = interpret_enum_env("value1", _TestEnum, "TEST_FIELD")
        assert result == _TestEnum.VALUE1

    def test_interpret_enum_env_invalid(self):
        """Test enum interpretation with invalid values."""
        with pytest.raises(EnvironmentVarValueError, match="Invalid enum value"):
            interpret_enum_env("invalid_value", _TestEnum, "TEST_FIELD")


class TestInterpretEnvVarValue:
    """Test the interpret_env_var_value function."""

    def test_interpret_string(self):
        """Test string interpretation."""
        result = interpret_env_var_value("  test  ", str, "TEST_FIELD")
        assert result == "test"

    def test_interpret_boolean(self):
        """Test boolean interpretation."""
        result = interpret_env_var_value("true", bool, "TEST_FIELD")
        assert result is True

    def test_interpret_int(self):
        """Test integer interpretation."""
        result = interpret_env_var_value("42", int, "TEST_FIELD")
        assert result == 42

    def test_interpret_path(self):
        """Test path interpretation."""
        result = interpret_env_var_value("/test/path", Path, "TEST_FIELD")
        assert isinstance(result, Path)

    def test_interpret_existing_path(self):
        """Test existing path interpretation."""
        with tempfile.TemporaryDirectory() as temp_dir:
            result = interpret_env_var_value(temp_dir, ExistingPath, "TEST_FIELD")
            assert isinstance(result, Path)

    def test_interpret_plugin(self):
        """Test plugin interpretation."""
        result = interpret_env_var_value(
            "tests.units.test_environment.TestPlugin", Plugin, "TEST_FIELD"
        )
        assert isinstance(result, TestPlugin)

    def test_interpret_plugin_class(self):
        """Test type[Plugin] interpretation returns the class."""
        result = interpret_env_var_value(
            "tests.units.test_environment.TestPlugin",
            type[Plugin],
            "TEST_FIELD",
        )
        assert result is TestPlugin

    def test_interpret_plugin_class_invalid_returns_invalid_plugin(self):
        """Test type[Plugin] interpretation returns _InvalidPlugin on a bad path."""
        result = interpret_env_var_value(
            "non.existent.module.Plugin",
            type[Plugin],
            "TEST_FIELD",
        )
        assert isinstance(result, _InvalidPlugin)
        assert "Failed to import module" in result.error

    def test_interpret_plugin_list_collects_invalid_per_entry(self):
        """A bad entry in a list[type[Plugin]] becomes _InvalidPlugin, not a raise."""
        result = interpret_env_var_value(
            "tests.units.test_environment.TestPlugin:bad.path.Plugin",
            list[type[Plugin]],
            "TEST_FIELD",
        )
        assert result[0] is TestPlugin
        assert isinstance(result[1], _InvalidPlugin)

    def test_interpret_list(self):
        """Test list interpretation."""
        result = interpret_env_var_value("1:2:3", list[int], "TEST_FIELD")
        assert result == [1, 2, 3]

    def test_interpret_annotated_sequence(self):
        """Test annotated sequence interpretation."""
        annotated_type = Annotated[
            list[str], SequenceOptions(delimiter=",", strip=True)
        ]
        result = interpret_env_var_value("a, b, c ", annotated_type, "TEST_FIELD")
        assert result == ["a", "b", "c"]

    def test_interpret_enum(self):
        """Test enum interpretation."""
        result = interpret_env_var_value("value1", _TestEnum, "TEST_FIELD")
        assert result == _TestEnum.VALUE1

    def test_interpret_union_tries_each_type(self):
        """Test that union types try each type in order."""
        # str matches first
        assert interpret_env_var_value("hello", int | str, "TEST_FIELD") == "hello"
        # int matches first
        assert interpret_env_var_value("42", int | str, "TEST_FIELD") == 42
        # bool matches before str
        assert interpret_env_var_value("true", bool | str, "TEST_FIELD") is True

    def test_interpret_union_no_match(self):
        """Test that union types raise an error if no type matches."""
        with pytest.raises(EnvironmentVarValueError, match="Could not interpret"):
            interpret_env_var_value("not_a_number", int | bool, "TEST_FIELD")

    def test_interpret_unsupported_type(self):
        """Test unsupported type raises an error."""
        with pytest.raises(ValueError, match="Invalid type for environment variable"):
            interpret_env_var_value("test", dict, "TEST_FIELD")

    def test_interpret_optional_type(self):
        """Test optional type interpretation."""
        # This should work by extracting the inner type
        result = interpret_env_var_value("42", int | None, "TEST_FIELD")
        assert result == 42


class TestEnvVar:
    """Test the EnvVar class."""

    def test_init(self):
        """Test EnvVar initialization."""
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        assert env_var_instance.name == "TEST_VAR"
        assert env_var_instance.default == "default"
        assert env_var_instance.type_ is str

    def test_interpret(self):
        """Test EnvVar interpret method."""
        env_var_instance = EnvVar("TEST_VAR", 0, int)
        result = env_var_instance.interpret("42")
        assert result == 42

    def test_getenv_set(self, monkeypatch):
        """Test getenv when environment variable is set.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "test_value")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        result = env_var_instance.getenv()
        assert result == "test_value"

    def test_getenv_not_set(self):
        """Test getenv when environment variable is not set."""
        env_var_instance = EnvVar("NONEXISTENT_VAR", "default", str)
        result = env_var_instance.getenv()
        assert result is None

    def test_getenv_empty_string(self, monkeypatch):
        """Test getenv with empty string value.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        result = env_var_instance.getenv()
        assert result is None

    def test_getenv_whitespace_only(self, monkeypatch):
        """Test getenv with whitespace-only value.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "   ")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        result = env_var_instance.getenv()
        assert result is None

    def test_is_set_true(self, monkeypatch):
        """Test is_set when variable is set.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "value")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        assert env_var_instance.is_set() is True

    def test_is_set_false(self):
        """Test is_set when variable is not set."""
        env_var_instance = EnvVar("NONEXISTENT_VAR", "default", str)
        assert env_var_instance.is_set() is False

    def test_is_set_empty_string(self, monkeypatch):
        """Test is_set with empty string.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        assert env_var_instance.is_set() is False

    def test_get_with_env_value(self, monkeypatch):
        """Test get method when environment variable is set.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "env_value")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        result = env_var_instance.get()
        assert result == "env_value"

    def test_get_with_default(self):
        """Test get method when environment variable is not set."""
        env_var_instance = EnvVar("NONEXISTENT_VAR", "default", str)
        result = env_var_instance.get()
        assert result == "default"

    def test_set_string_value(self):
        """Test setting a string value."""
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        env_var_instance.set("new_value")
        assert os.environ.get("TEST_VAR") == "new_value"
        # Clean up
        del os.environ["TEST_VAR"]

    def test_set_none_value(self, monkeypatch):
        """Test setting None value removes the environment variable.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("TEST_VAR", "value")
        env_var_instance = EnvVar("TEST_VAR", "default", str)
        env_var_instance.set(None)
        assert "TEST_VAR" not in os.environ

    def test_set_enum_value(self):
        """Test setting an enum value."""
        env_var_instance = EnvVar("TEST_VAR", _TestEnum.VALUE1, _TestEnum)
        env_var_instance.set(_TestEnum.VALUE2)
        assert os.environ.get("TEST_VAR") == "value2"
        # Clean up
        del os.environ["TEST_VAR"]

    def test_set_list_value(self):
        """Test setting a list value."""
        env_var_instance = EnvVar("TEST_VAR", [], list[int])
        env_var_instance.set([1, 2, 3])
        assert os.environ.get("TEST_VAR") == "1:2:3"
        # Clean up
        del os.environ["TEST_VAR"]


class TestEnvVarDescriptor:
    """Test the env_var descriptor."""

    def test_descriptor_get_normal(self):
        """Test getting EnvVar from descriptor."""

        class TestEnv:
            TEST_VAR: EnvVar[str] = env_var("default")

        env_var_instance = TestEnv.TEST_VAR
        assert isinstance(env_var_instance, EnvVar)
        assert env_var_instance.name == "TEST_VAR"
        assert env_var_instance.default == "default"

    def test_descriptor_get_internal(self):
        """Test getting internal EnvVar from descriptor."""

        class TestEnv:
            INTERNAL_VAR: EnvVar[str] = env_var("default", internal=True)

        env_var_instance = TestEnv.INTERNAL_VAR
        assert isinstance(env_var_instance, EnvVar)
        assert env_var_instance.name == "__INTERNAL_VAR"
        assert env_var_instance.default == "default"


class TestUtilityFunctions:
    """Test utility functions."""

    def test_get_type_hints_environment(self):
        """Test get_type_hints_environment function."""

        class TestClass:
            var1: str
            var2: int

        hints = get_type_hints_environment(TestClass)
        assert "var1" in hints
        assert "var2" in hints
        assert hints["var1"] is str
        assert hints["var2"] is int

    def test_paths_from_env_files(self):
        """Test _paths_from_env_files function."""
        env_files = "/path/one" + os.pathsep + "/path/two" + os.pathsep + "/path/three"
        result = _paths_from_env_files(env_files)

        # Should be reversed order
        expected = [Path("/path/three"), Path("/path/two"), Path("/path/one")]
        assert result == expected

    def test_paths_from_env_files_with_spaces(self):
        """Test _paths_from_env_files with spaces."""
        env_files = (
            " /path/one " + os.pathsep + " /path/two " + os.pathsep + " /path/three "
        )
        result = _paths_from_env_files(env_files)

        expected = [Path("/path/three"), Path("/path/two"), Path("/path/one")]
        assert result == expected

    def test_paths_from_env_files_empty(self):
        """Test _paths_from_env_files with empty string."""
        result = _paths_from_env_files("")
        assert result == []

    def test_paths_from_environment_set(self, monkeypatch):
        """Test _paths_from_environment when REFLEX_ENV_FILE is set.

        Args:
            monkeypatch: pytest monkeypatch fixture.
        """
        monkeypatch.setenv("REFLEX_ENV_FILE", "/path/one" + os.pathsep + "/path/two")
        result = _paths_from_environment()
        expected = [Path("/path/two"), Path("/path/one")]
        assert result == expected

    def test_paths_from_environment_not_set(self):
        """Test _paths_from_environment when REFLEX_ENV_FILE is not set."""
        # Ensure the env var is not set
        if "REFLEX_ENV_FILE" in os.environ:
            del os.environ["REFLEX_ENV_FILE"]

        result = _paths_from_environment()
        assert result == []

    @patch("reflex_base.environment.load_dotenv")
    def test_load_dotenv_from_files_with_dotenv(self, mock_load_dotenv):
        """Test _load_dotenv_from_files when dotenv is available.

        Args:
            mock_load_dotenv: Mock for the load_dotenv function.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            file1 = Path(temp_dir) / "file1.env"
            file2 = Path(temp_dir) / "file2.env"
            file1.touch()
            file2.touch()

            _load_dotenv_from_files([file1, file2])

            assert mock_load_dotenv.call_count == 2
            mock_load_dotenv.assert_any_call(file1, override=True)
            mock_load_dotenv.assert_any_call(file2, override=True)

    @patch("reflex_base.environment.load_dotenv", None)
    def test_load_dotenv_from_files_without_dotenv(self, caplog):
        """Test _load_dotenv_from_files when dotenv is not available.

        Args:
            caplog: Pytest log capture fixture.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            file1 = Path(temp_dir) / "file1.env"
            file1.touch()

            _load_dotenv_from_files([file1])
            errors = [r for r in caplog.records if r.levelno == logging.ERROR]
            assert len(errors) == 1

    def test_load_dotenv_from_files_empty_list(self):
        """Test _load_dotenv_from_files with empty file list."""
        # Should not raise any errors
        _load_dotenv_from_files([])

    @patch("reflex_base.environment.load_dotenv")
    def test_load_dotenv_from_files_nonexistent_file(self, mock_load_dotenv):
        """Test _load_dotenv_from_files with non-existent file.

        Args:
            mock_load_dotenv: Mock for the load_dotenv function.
        """
        nonexistent_file = Path("/non/existent/file.env")
        _load_dotenv_from_files([nonexistent_file])

        # Should not call load_dotenv for non-existent files
        mock_load_dotenv.assert_not_called()


class TestEnvironmentVariables:
    """Test the EnvironmentVariables class and its instances."""

    def test_environment_instance_exists(self):
        """Test that the environment instance exists and is properly typed."""
        assert isinstance(environment, EnvironmentVariables)

    def test_environment_variables_have_correct_types(self):
        """Test that environment variables have the correct types."""
        # Test a few key environment variables
        assert isinstance(environment.REFLEX_USE_NPM, EnvVar)
        assert isinstance(environment.REFLEX_USE_GRANIAN, EnvVar)
        assert isinstance(environment.REFLEX_WEB_WORKDIR, EnvVar)
        assert isinstance(environment.REFLEX_FRONTEND_PORT, EnvVar)
        assert isinstance(environment.REFLEX_BACKEND_PORT, EnvVar)

    def test_environment_variables_defaults(self):
        """Test that environment variables have the expected defaults."""
        assert environment.REFLEX_USE_NPM.get() is False
        assert environment.REFLEX_USE_GRANIAN.get() is False
        assert environment.REFLEX_USE_SYSTEM_BUN.get() is False
        assert environment.REFLEX_WEB_WORKDIR.get() == Path(constants.Dirs.WEB)
        assert environment.REFLEX_STATES_WORKDIR.get() == Path(constants.Dirs.STATES)

    def test_internal_environment_variables(self):
        """Test internal environment variables have correct names."""
        assert environment.REFLEX_COMPILE_CONTEXT.name == "__REFLEX_COMPILE_CONTEXT"
        assert environment.REFLEX_SKIP_COMPILE.name == "__REFLEX_SKIP_COMPILE"
        assert (
            environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name
            == "__REFLEX_DEV_BACKEND_RELOAD_ACTIVE"
        )

    def test_performance_mode_enum(self):
        """Test PerformanceMode enum."""
        assert PerformanceMode.WARN.value == "warn"
        assert PerformanceMode.RAISE.value == "raise"
        assert PerformanceMode.OFF.value == "off"

        # Test that the default is WARN
        assert environment.REFLEX_PERF_MODE.get() == PerformanceMode.WARN


class TestGetDefaultValueForField:
    """Test the get_default_value_for_field function."""

    def test_get_default_value_for_field_with_default(self):
        """Test field with default value."""
        import dataclasses

        @dataclasses.dataclass
        class TestClass:
            field: str = "default_value"

        field = dataclasses.fields(TestClass)[0]
        result = get_default_value_for_field(field)
        assert result == "default_value"

    def test_get_default_value_for_field_with_default_factory(self):
        """Test field with default factory."""
        import dataclasses

        @dataclasses.dataclass
        class TestClass:
            field: list = dataclasses.field(default_factory=list)

        field = dataclasses.fields(TestClass)[0]
        result = get_default_value_for_field(field)
        assert result == []

    def test_get_default_value_for_field_without_default(self):
        """Test field without default value or factory."""
        import dataclasses

        @dataclasses.dataclass
        class TestClass:
            field: str

        field = dataclasses.fields(TestClass)[0]
        with pytest.raises(ValueError, match="Missing value for environment variable"):
            get_default_value_for_field(field)


@pytest.fixture(autouse=True)
def cleanup_env_vars():
    """Clean up test environment variables after each test.

    Yields:
        None: Fixture yields control back to the test.
    """
    test_vars = [
        "TEST_VAR",
        "NONEXISTENT_VAR",
        "BLUBB",
        "__INTERNAL",
        "BOOLEAN",
        "LIST",
        "__INTERNAL_VAR",
        # `EnvVar.set` writes `os.environ` directly, so monkeypatch never sees it
        "TEST_TIMEOUT_ROUNDTRIP",
        "TEST_PATHS_ROUNDTRIP",
        "TEST_ENUMS_ROUNDTRIP",
    ]

    yield

    for var in test_vars:
        if var in os.environ:
            print(var)
            del os.environ[var]


def test_interpret_timedelta_env_defaults_to_seconds() -> None:
    """A bare number is read as seconds."""
    assert interpret_timedelta_env("30", "TEST_FIELD") == timedelta(seconds=30)
    assert interpret_timedelta_env("1.5", "TEST_FIELD") == timedelta(seconds=1.5)
    assert interpret_timedelta_env("0", "TEST_FIELD") == timedelta(0)


def test_interpret_timedelta_env_units() -> None:
    """A suffix overrides the default unit."""
    assert interpret_timedelta_env("1us", "TEST_FIELD") == timedelta(microseconds=1)
    assert interpret_timedelta_env("500ms", "TEST_FIELD") == timedelta(milliseconds=500)
    assert interpret_timedelta_env("30s", "TEST_FIELD") == timedelta(seconds=30)
    assert interpret_timedelta_env("5m", "TEST_FIELD") == timedelta(minutes=5)
    assert interpret_timedelta_env("2h", "TEST_FIELD") == timedelta(hours=2)
    assert interpret_timedelta_env("1d", "TEST_FIELD") == timedelta(days=1)


def test_interpret_timedelta_env_tolerates_spacing_and_case() -> None:
    """Values come from a shell, where spacing and case are easily off."""
    assert interpret_timedelta_env(" 5 M ", "TEST_FIELD") == timedelta(minutes=5)


def test_interpret_timedelta_env_negative() -> None:
    """``timedelta`` is signed, so a negative offset is a legitimate value."""
    assert interpret_timedelta_env("-5m", "TEST_FIELD") == timedelta(minutes=-5)


def test_interpret_timedelta_env_invalid() -> None:
    """Test duration interpretation with invalid values."""
    for value in ("not_a_number", "30 weeks", "30y", "", "s"):
        with pytest.raises(EnvironmentVarValueError, match="Invalid duration value"):
            interpret_timedelta_env(value, "TEST_FIELD")


def test_interpret_timedelta_env_out_of_range() -> None:
    """A well-formed value can still be more than a timedelta holds.

    ``timedelta`` raises ``OverflowError``, which is not a ``ValueError``, so
    letting it out would escape both this function's contract and the union
    fallback in ``interpret_env_var_value``.
    """
    for value in ("999999999999d", "9" * 400):
        with pytest.raises(EnvironmentVarValueError, match="out of range"):
            interpret_timedelta_env(value, "TEST_FIELD")


class _Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


class _Delay(enum.Enum):
    SHORT = timedelta(seconds=30)
    LONG = timedelta(minutes=5)


def test_interpret_enum_env_reads_a_non_str_value_in_the_form_set_writes() -> None:
    """The value of an ``IntEnum`` member is an int, never the str in the env."""
    assert interpret_enum_env("1", _Level, "TEST_FIELD") is _Level.LOW
    assert interpret_enum_env("300s", _Delay, "TEST_FIELD") is _Delay.LONG
    assert interpret_env_var_value("2:1", list[_Level], "TEST_FIELD") == [
        _Level.HIGH,
        _Level.LOW,
    ]
    with pytest.raises(EnvironmentVarValueError) as exc_info:
        interpret_enum_env("3", _Level, "TEST_FIELD")
    assert str(exc_info.value) == "Invalid enum value: '3' for TEST_FIELD"


@pytest.mark.parametrize(
    ("member", "expected_raw"), [(_Level.HIGH, "2"), (_Delay.LONG, "300s")]
)
def test_non_str_enum_env_var_round_trips_through_set(
    monkeypatch: pytest.MonkeyPatch, member: enum.Enum, expected_raw: str
) -> None:
    """``set`` writes a member as its value, in the form ``get`` reads back.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        member: The member to set.
        expected_raw: The value written to the environment.
    """
    # registers the variable with monkeypatch, which removes it after the test
    monkeypatch.setenv("TEST_ENUM_ROUNDTRIP", "")
    env_var_instance = EnvVar("TEST_ENUM_ROUNDTRIP", None, type(member))

    env_var_instance.set(member)  # type: ignore[arg-type]

    assert os.environ["TEST_ENUM_ROUNDTRIP"] == expected_raw
    assert env_var_instance.get() is member


class _Delimited(enum.Enum):
    COMMA = "a,b"
    PADDED = " x "
    PLAIN = "x"


class _Color(enum.Enum):
    RED = "#ff0000"
    GREEN = "#00ff00"


class _Swapped(enum.Enum):
    ON = "OFF"
    OFF = "ON"


class _Cased(enum.Enum):
    Mode = 1
    MODE = 2


class _Aliased(enum.Enum):
    CRIMSON = 1
    Crimson = 1  # noqa: PIE796 # an alias of CRIMSON


def test_interpret_enum_env_reads_a_member_name() -> None:
    """A name matches exactly, or ignoring case when that leaves one member."""
    assert interpret_enum_env("RED", _Color, "TEST_FIELD") is _Color.RED
    assert interpret_enum_env("green", _Color, "TEST_FIELD") is _Color.GREEN
    assert interpret_enum_env("Green", _Color, "TEST_FIELD") is _Color.GREEN
    assert interpret_enum_env("#ff0000", _Color, "TEST_FIELD") is _Color.RED
    # an alias spelled like its canonical name in another case is one member
    assert interpret_enum_env("crimson", _Aliased, "TEST_FIELD") is _Aliased.CRIMSON


def test_interpret_enum_env_prefers_a_value_to_a_name() -> None:
    """A value matches before a name, so existing values keep their meaning."""
    assert interpret_enum_env("OFF", _Swapped, "TEST_FIELD") is _Swapped.ON
    assert interpret_enum_env("ON", _Swapped, "TEST_FIELD") is _Swapped.OFF
    # no value is "off", so the name matches ignoring case
    assert interpret_enum_env("off", _Swapped, "TEST_FIELD") is _Swapped.OFF


def test_interpret_enum_env_reads_an_int_enum_member_name() -> None:
    """An ``IntEnum`` member is read by its name as well as by its value."""
    assert interpret_enum_env("LOW", _Level, "TEST_FIELD") is _Level.LOW
    assert interpret_enum_env("high", _Level, "TEST_FIELD") is _Level.HIGH
    assert interpret_env_var_value(" low ", _Level | None, "TEST_FIELD") is _Level.LOW
    # an enum listed before str in a union claims its member names
    assert interpret_env_var_value("low", _Level | str, "TEST_FIELD") is _Level.LOW
    assert interpret_env_var_value("lower", _Level | str, "TEST_FIELD") == "lower"


@pytest.mark.parametrize(
    ("setting_type", "members", "raw"),
    [
        (
            Annotated[list[_Color], SequenceOptions(delimiter=",")],
            [_Color.RED, _Color.GREEN],
            "#ff0000,#00ff00",
        ),
        (
            Annotated[list[_Delimited], SequenceOptions(delimiter=",", strip=True)],
            [_Delimited.COMMA, _Delimited.PADDED, _Delimited.PLAIN],
            "COMMA,PADDED,x",
        ),
        (list[_Delay], [_Delay.LONG], "300s"),
        (list[_Level], [_Level.HIGH], "2"),
    ],
)
def test_enum_list_round_trip(monkeypatch, setting_type, members, raw) -> None:
    """List items use the same serialized values as scalar enum settings."""
    monkeypatch.setenv("TEST_ENUM_LIST", "")
    setting = EnvVar("TEST_ENUM_LIST", [], setting_type)
    setting.set(members)
    assert os.environ["TEST_ENUM_LIST"] == raw
    assert setting.get() == members


def test_interpret_enum_list_reads_member_names() -> None:
    """Each item of an enum list is read by value or by name."""
    assert interpret_env_var_value("low:HIGH:1", list[_Level], "TEST_FIELD") == [
        _Level.LOW,
        _Level.HIGH,
        _Level.LOW,
    ]
    assert interpret_env_var_value(
        "red, Green",
        Annotated[list[_Color], SequenceOptions(delimiter=",", strip=True)],
        "TEST_FIELD",
    ) == [_Color.RED, _Color.GREEN]


def test_interpret_enum_env_rejects_a_name_matching_several_members() -> None:
    """A name that matches several members only ignoring case picks none of them."""
    assert interpret_enum_env("Mode", _Cased, "TEST_FIELD") is _Cased.Mode
    assert interpret_enum_env("MODE", _Cased, "TEST_FIELD") is _Cased.MODE
    with pytest.raises(EnvironmentVarValueError) as exc_info:
        interpret_enum_env("mode", _Cased, "TEST_FIELD")
    assert str(exc_info.value) == (
        "Ambiguous enum value: 'mode' for TEST_FIELD matches Mode, MODE ignoring case"
    )


def test_interpret_enum_env_rejects_an_unknown_name() -> None:
    """A string that is neither a value nor a name is still an error."""
    for value in ("BLUE", "RE", "#FF0000"):
        with pytest.raises(EnvironmentVarValueError) as exc_info:
            interpret_enum_env(value, _Color, "TEST_FIELD")
        assert str(exc_info.value) == f"Invalid enum value: {value!r} for TEST_FIELD"
    with pytest.raises(EnvironmentVarValueError) as exc_info:
        interpret_env_var_value("low:medium", list[_Level], "TEST_FIELD")
    assert str(exc_info.value) == "Invalid enum value: 'medium' for TEST_FIELD[1]"


def test_timedelta_env_var_reads_a_duration(monkeypatch: pytest.MonkeyPatch) -> None:
    """A duration setting reads like any other typed environment variable.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("TEST_TIMEOUT", "90s")
    env_var_instance = EnvVar("TEST_TIMEOUT", timedelta(seconds=30), timedelta)

    assert env_var_instance.getenv() == timedelta(seconds=90)


def test_timedelta_env_var_falls_back_to_its_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unset duration keeps the default the app declared.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("TEST_TIMEOUT_UNSET", raising=False)
    env_var_instance = EnvVar("TEST_TIMEOUT_UNSET", timedelta(minutes=3), timedelta)

    assert env_var_instance.get() == timedelta(minutes=3)


def test_timedelta_env_var_round_trips_through_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``set`` has to write a form the interpreter reads back.

    ``str(timedelta)`` renders ``0:01:30``, and ``-1 day, 23:58:30`` below zero,
    neither of which is valid input.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("TEST_TIMEOUT_ROUNDTRIP", raising=False)
    env_var_instance = EnvVar("TEST_TIMEOUT_ROUNDTRIP", timedelta(0), timedelta)

    for value in (
        timedelta(minutes=1, seconds=30),
        timedelta(days=1, seconds=30),
        timedelta(seconds=-90),
        # sub-second and boundary values are where a float round trip loses the
        # microseconds or rounds past what a timedelta holds
        timedelta(microseconds=1),
        timedelta(seconds=90, microseconds=500000),
        timedelta(days=999999998, microseconds=1),
        timedelta.max,
        timedelta.min,
    ):
        env_var_instance.set(value)
        assert env_var_instance.get() == value


@pytest.fixture(autouse=True)
def _forget_superseded_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test sees the deprecation warning as if the process had just started.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setattr("reflex_base.environment._WARNED_SUPERSEDED", set())


def test_a_superseded_duration_setting_warns_once_per_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every code path that reads the setting must not repeat the warning.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME", raising=False)
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME_MS", "250")

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        oplock_hold_time()
        oplock_hold_time()

    deprecate.assert_called_once()


def test_duration_env_vars_accept_a_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    """The duration settings read a unit, not just a count of seconds.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_SOCKET_TIMEOUT", "2m")

    assert environment.REFLEX_SOCKET_TIMEOUT.get() == timedelta(minutes=2)


def test_duration_env_vars_still_read_a_bare_number_as_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Values set before these became durations keep their meaning.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("SQLALCHEMY_POOL_TIMEOUT", "45")

    assert environment.SQLALCHEMY_POOL_TIMEOUT.get() == timedelta(seconds=45)


def test_a_superseded_duration_setting_is_still_honoured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its value counts the unit in its name, not seconds.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME", raising=False)
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME_MS", "250")

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert oplock_hold_time() == timedelta(milliseconds=250)

    deprecate.assert_called_once()
    assert deprecate.call_args.kwargs["feature_name"] == "REFLEX_OPLOCK_HOLD_TIME_MS"
    # The exact replacement, so nobody renames the variable and loses the unit.
    assert "REFLEX_OPLOCK_HOLD_TIME=250ms" in deprecate.call_args.kwargs["reason"]


def test_a_superseded_seconds_setting_names_its_replacement_in_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fractional count of seconds converts to the matching suffixed value.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_STATE_MANAGER_DISK_DEBOUNCE", raising=False)
    monkeypatch.setenv("REFLEX_STATE_MANAGER_DISK_DEBOUNCE_SECONDS", "0.5")

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert state_manager_disk_debounce() == timedelta(milliseconds=500)

    assert (
        "REFLEX_STATE_MANAGER_DISK_DEBOUNCE=0.5s"
        in deprecate.call_args.kwargs["reason"]
    )


@pytest.mark.parametrize(
    ("superseded_value", "suggested"),
    [(".5", "0.5s"), ("1e3", "1000.0s"), ("2.0", "2.0s")],
)
def test_the_suggested_replacement_always_parses(
    monkeypatch: pytest.MonkeyPatch, superseded_value: str, suggested: str
) -> None:
    """A bare float accepts forms the duration parser rejects.

    Suggesting the raw text would tell a project to set a value that fails to
    start the app, so the number comes from the parsed value instead.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        superseded_value: The value set on the superseded setting.
        suggested: The replacement the warning should name.
    """
    monkeypatch.delenv("REFLEX_STATE_MANAGER_DISK_DEBOUNCE", raising=False)
    monkeypatch.setenv("REFLEX_STATE_MANAGER_DISK_DEBOUNCE_SECONDS", superseded_value)

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        state_manager_disk_debounce()

    reason = deprecate.call_args.kwargs["reason"]
    assert f"REFLEX_STATE_MANAGER_DISK_DEBOUNCE={suggested}" in reason
    # The suggestion has to survive being pasted back into the environment.
    assert interpret_timedelta_env(suggested, "REFLEX_STATE_MANAGER_DISK_DEBOUNCE")


def test_a_blank_superseded_setting_counts_as_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blank value is unset everywhere else in the environment, so no warning.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME", raising=False)
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME_MS", "   ")

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert oplock_hold_time() == timedelta(0)

    deprecate.assert_not_called()


def test_a_blank_duration_setting_does_not_shadow_the_one_it_supersedes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Templated deployments leave the new name present but empty.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME", "")
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME_MS", "250")

    with patch("reflex_base.utils.console.deprecate"):
        assert oplock_hold_time() == timedelta(milliseconds=250)


def test_the_duration_setting_wins_over_the_one_it_supersedes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setting both is how a project migrates, so the new name has to lead.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME_MS", "250")
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME", "2s")

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert oplock_hold_time() == timedelta(seconds=2)

    deprecate.assert_called_once()


def test_a_duration_setting_left_alone_does_not_warn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The deprecation only fires for projects that actually set the old name.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME_MS", raising=False)
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME", raising=False)

    with patch("reflex_base.utils.console.deprecate") as deprecate:
        assert oplock_hold_time() == timedelta(0)

    deprecate.assert_not_called()


def test_env_var_set_runs_callbacks_for_its_name(monkeypatch: pytest.MonkeyPatch):
    """``EnvVar.set`` notifies callbacks registered for that variable only.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    name = "TEST_CALLBACK_VAR"
    monkeypatch.setattr("reflex_base.environment._SET_CALLBACKS", {})
    monkeypatch.delenv(name, raising=False)
    calls = []
    _on_env_var_set(name, lambda: calls.append(os.environ.get(name)))

    EnvVar("OTHER_TEST_VAR", None, str).set(None)
    assert calls == []

    env_var_instance = EnvVar(name, None, str)
    env_var_instance.set("value")
    env_var_instance.set(None)
    assert calls == ["value", None]


class _OverrideEnv:
    """Environment variables declared the way an app declares its own."""

    TEST_OVERRIDE_FLAG: EnvVar[bool] = env_var(False)
    TEST_OVERRIDE_TIMEOUT: EnvVar[timedelta] = env_var(timedelta(seconds=30))
    TEST_OVERRIDE_MODE: EnvVar[PerformanceMode] = env_var(PerformanceMode.WARN)
    TEST_OVERRIDE_PATHS: EnvVar[list[Path]] = env_var([])


def test_env_var_override_restores_the_previous_raw_value(
    monkeypatch: pytest.MonkeyPatch,
):
    """``override`` puts back the value as it was written, not re-serialized.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    var = _OverrideEnv.TEST_OVERRIDE_TIMEOUT
    monkeypatch.setenv(var.name, "90")

    with var.override(timedelta(minutes=5)):
        assert os.environ[var.name] == "300s"
        assert var.get() == timedelta(minutes=5)

    assert os.environ[var.name] == "90"


def test_env_var_override_leaves_an_unset_variable_unset(
    monkeypatch: pytest.MonkeyPatch,
):
    """A variable that was unset before the block is unset after it.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    var = _OverrideEnv.TEST_OVERRIDE_FLAG
    monkeypatch.delenv(var.name, raising=False)

    with var.override(True):
        assert os.environ[var.name] == "True"
        assert var.get() is True

    assert var.name not in os.environ


def test_env_var_override_with_none_unsets_for_the_block(
    monkeypatch: pytest.MonkeyPatch,
):
    """Overriding with None hides a set variable until the block ends.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    var = _OverrideEnv.TEST_OVERRIDE_FLAG
    monkeypatch.setenv(var.name, "yes")

    with var.override(None):
        assert var.name not in os.environ
        assert var.get() is False

    assert os.environ[var.name] == "yes"


@pytest.mark.parametrize(
    ("var", "value", "expected_raw"),
    [
        (
            _OverrideEnv.TEST_OVERRIDE_TIMEOUT,
            timedelta(milliseconds=1500),
            "1500000us",
        ),
        (_OverrideEnv.TEST_OVERRIDE_TIMEOUT, timedelta(days=-1), "-86400s"),
        (_OverrideEnv.TEST_OVERRIDE_MODE, PerformanceMode.RAISE, "raise"),
        (
            _OverrideEnv.TEST_OVERRIDE_PATHS,
            [Path("a"), Path("b")],
            f"a{os.pathsep}b",
        ),
    ],
)
def test_env_var_override_writes_what_get_reads_back(
    monkeypatch: pytest.MonkeyPatch, var: EnvVar[Any], value: Any, expected_raw: str
):
    """``override`` serializes a typed value the way ``set`` does.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        var: The environment variable to override.
        value: The typed value to set.
        expected_raw: The value written to the environment.
    """
    monkeypatch.delenv(var.name, raising=False)

    with var.override(value):
        assert os.environ[var.name] == expected_raw
        assert var.get() == value


def test_env_var_override_unwinds_nested_blocks_on_error(
    monkeypatch: pytest.MonkeyPatch,
):
    """Each block restores what it saw, an exception included, and notifies callbacks.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    var = _OverrideEnv.TEST_OVERRIDE_TIMEOUT
    monkeypatch.setattr("reflex_base.environment._SET_CALLBACKS", {})
    monkeypatch.setenv(var.name, "1m")
    calls = []
    _on_env_var_set(var.name, lambda: calls.append(os.environ.get(var.name)))
    msg = "inner block failed"

    with var.override(timedelta(seconds=2)):
        with pytest.raises(RuntimeError, match=f"^{msg}$"), var.override(None):
            raise RuntimeError(msg)
        assert os.environ[var.name] == "2s"

    assert os.environ[var.name] == "1m"
    assert calls == ["2s", None, "2s", "1m"]


def test_path_list_env_value_splits_on_pathsep(monkeypatch: pytest.MonkeyPatch):
    """The colon of a Windows drive letter stays inside its path.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setattr(os, "pathsep", ";")

    result = interpret_env_var_value(r"C:\app;D:\lib", list[Path], "TEST_FIELD")

    assert result == [Path(r"C:\app"), Path(r"D:\lib")]


def test_path_list_env_value_keeps_its_explicit_delimiter(
    monkeypatch: pytest.MonkeyPatch,
):
    """SequenceOptions on a path list wins over ``os.pathsep``.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setattr(os, "pathsep", ";")
    annotated_type = Annotated[list[Path], SequenceOptions(delimiter=",")]

    result = interpret_env_var_value("a,b;c", annotated_type, "TEST_FIELD")

    assert result == [Path("a"), Path("b;c")]


def test_non_path_list_env_value_still_splits_on_colon(
    monkeypatch: pytest.MonkeyPatch,
):
    """Only path lists follow ``os.pathsep``.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setattr(os, "pathsep", ";")

    assert interpret_env_var_value("a:b", list[str], "TEST_FIELD") == ["a", "b"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("data:evaluation", ["data", "evaluation"]),
        ("mule_hacks:backend:rxconfig.py", ["mule_hacks", "backend", "rxconfig.py"]),
        ("a:b", ["a", "b"]),
        (r"D:\work\shared", [r"D:\work\shared"]),
        ("D:/work/shared", ["D:/work/shared"]),
        (r"C:\app:D:\lib", [r"C:\app", r"D:\lib"]),
        (r"data:C:\lib:d:/x", ["data", r"C:\lib", "d:/x"]),
        (r"data:evaluation;C:\lib", ["data:evaluation", r"C:\lib"]),
    ],
)
def test_path_list_env_value_accepts_colon_list_without_pathsep(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: list[str]
):
    """A colon list written before ``os.pathsep`` was used still splits.

    Only a colon that follows a drive letter and precedes a slash stays inside
    its path, and a value containing ``os.pathsep`` is split on that alone.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        value: The environment variable value.
        expected: The paths it is split into.
    """
    monkeypatch.setattr(os, "pathsep", ";")

    result = interpret_env_var_value(value, list[Path], "TEST_FIELD")

    assert result == [Path(path) for path in expected]


@pytest.mark.parametrize(
    ("field_type", "expected_raw"),
    [
        (list[Path], r"C:\app;D:\lib"),
        (list[Path] | None, r"C:\app;D:\lib"),
        (Annotated[list[Path], "meta"], r"C:\app;D:\lib"),
        (
            Annotated[list[Path], "meta"] | None,  # pyright: ignore[reportOperatorIssue]
            r"C:\app;D:\lib",
        ),
        (Annotated[list[Path], SequenceOptions(delimiter=",")], r"C:\app,D:\lib"),
    ],
)
def test_path_list_env_var_round_trips_through_set(
    monkeypatch: pytest.MonkeyPatch, field_type: Any, expected_raw: str
):
    """``set`` joins a path list with the delimiter the interpreter splits on.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        field_type: The type of the environment variable.
        expected_raw: The value written to the environment.
    """
    monkeypatch.setattr(os, "pathsep", ";")
    monkeypatch.delenv("TEST_PATHS_ROUNDTRIP", raising=False)
    env_var_instance = EnvVar("TEST_PATHS_ROUNDTRIP", [], field_type)
    value = [Path(r"C:\app"), Path(r"D:\lib")]

    env_var_instance.set(value)

    assert os.environ["TEST_PATHS_ROUNDTRIP"] == expected_raw
    assert env_var_instance.get() == value


class _Mixed(enum.Enum):
    INT = 1
    TEXT = "1"


def test_enum_collision_preserves_value_priority(monkeypatch):
    """Manual settings prefer values. Writes disambiguate with the member name."""
    monkeypatch.setenv("TEST_MIXED", "1")
    setting = EnvVar("TEST_MIXED", _Mixed.INT, _Mixed)
    assert setting.get() is _Mixed.TEXT
    setting.set(_Mixed.INT)
    assert os.environ["TEST_MIXED"] == "INT"
    assert setting.get() is _Mixed.INT
    setting.set(_Mixed.TEXT)
    assert os.environ["TEST_MIXED"] == "1"
    assert setting.get() is _Mixed.TEXT


def test_enum_list_collision_round_trip(monkeypatch):
    """Each item retains its identity when values have identical text."""
    monkeypatch.setenv("TEST_MIXED", "1:1")
    setting = EnvVar("TEST_MIXED", [], list[_Mixed])
    assert setting.get() == [_Mixed.TEXT, _Mixed.TEXT]
    setting.set([_Mixed.INT, _Mixed.TEXT])
    assert os.environ["TEST_MIXED"] == "INT:1"
    assert setting.get() == [_Mixed.INT, _Mixed.TEXT]


def test_unrepresentable_enum_write_is_atomic(monkeypatch):
    """A value shadowing both the name and the serialized value blocks the write."""

    class Shadowed(enum.Enum):
        INT = 1
        TEXT = "1"
        OTHER = "INT"

    monkeypatch.setenv("TEST_SHADOWED", "1")
    setting = EnvVar("TEST_SHADOWED", [], list[Shadowed])
    with pytest.raises(EnvironmentVarValueError) as exc:
        setting.set([Shadowed.TEXT, Shadowed.INT])
    assert (
        str(exc.value)
        == "Cannot serialize Shadowed.INT for TEST_SHADOWED without changing its value"
    )
    assert os.environ["TEST_SHADOWED"] == "1"


def test_enum_override_restores_original_spelling(monkeypatch):
    """A temporary disambiguated member restores the exact prior environment text."""
    monkeypatch.setenv("TEST_MIXED", "text")
    setting = EnvVar("TEST_MIXED", _Mixed.INT, _Mixed)
    with setting.override(_Mixed.INT):
        assert os.environ["TEST_MIXED"] == "INT"
        assert setting.get() is _Mixed.INT
    assert os.environ["TEST_MIXED"] == "text"
    assert setting.get() is _Mixed.TEXT


class _Role(enum.Enum):
    """Role of a client configured through grouped environment variables."""

    ADMIN = "admin"
    VIEWER = "viewer"


@dataclasses.dataclass
class _Client:
    """A client configured through grouped environment variables."""

    secret: str
    role: _Role = _Role.VIEWER
    enabled: bool = True
    max_sessions: int = 1
    # Quoted as under `from __future__ import annotations`, so it has to be resolved.
    timeout: "timedelta | None" = None
    scopes: Annotated[list[str], SequenceOptions(delimiter=",", strip=True)] = (
        dataclasses.field(default_factory=list)
    )
    label: str = dataclasses.field(init=False)

    def __post_init__(self):
        """Derive the label, which no environment variable sets."""
        self.label = f"{self.role.value}:{self.secret}"


class _ClientEnvironment:
    TEST_CLIENTS: EnvVar[Mapping[str, _Client]] = env_var({})


def _test_clients_environ() -> dict[str, str]:
    """Get the variables of the TEST_CLIENTS group.

    Returns:
        The variables whose name starts with ``TEST_CLIENTS__``.
    """
    return {
        name: value
        for name, value in os.environ.items()
        if name.startswith("TEST_CLIENTS__")
    }


_CASE_SENSITIVE_ENVIRON = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows upper-cases environment variable names"
)


@pytest.fixture
def grouped_environ() -> Iterator[None]:
    """Restore os.environ, which `EnvVar.set` writes directly, after the test.

    Yields:
        None: Fixture yields control back to the test.
    """
    with patch.dict(os.environ):
        for name in _test_clients_environ():
            del os.environ[name]
        yield


@pytest.mark.usefixtures("grouped_environ")
def test_grouped_env_var_reads_a_dataclass_per_key():
    """Each key's variables are interpreted as the types of its dataclass's fields."""
    os.environ.update({
        "TEST_CLIENTS__POS__SECRET": "s3cr3t",
        "TEST_CLIENTS__POS__ROLE": "admin",
        "TEST_CLIENTS__POS__ENABLED": "no",
        "TEST_CLIENTS__POS__MAX_SESSIONS": "3",
        "TEST_CLIENTS__POS__TIMEOUT": "5m",
        "TEST_CLIENTS__POS__SCOPES": "read, write",
        "TEST_CLIENTS__MY_APP__SECRET": "other",
        # Blank counts as unset, like for a plain variable.
        "TEST_CLIENTS__MY_APP__ROLE": " ",
    })

    expected = {
        "pos": _Client(
            secret="s3cr3t",
            role=_Role.ADMIN,
            enabled=False,
            max_sessions=3,
            timeout=timedelta(minutes=5),
            scopes=["read", "write"],
        ),
        "my_app": _Client(secret="other"),
    }
    assert _ClientEnvironment.TEST_CLIENTS.is_set() is True
    assert _ClientEnvironment.TEST_CLIENTS.getenv() == expected
    clients = _ClientEnvironment.TEST_CLIENTS.get()
    assert clients == expected
    assert clients["pos"].label == "admin:s3cr3t"


@pytest.mark.usefixtures("grouped_environ")
@pytest.mark.parametrize("value", ["", "  "])
def test_grouped_env_var_without_a_value_falls_back_to_its_default(value: str):
    """A group with no variables, or only blank ones, is unset.

    Args:
        value: The value of the only variable of the group.
    """
    os.environ["TEST_CLIENTS__POS__SECRET"] = value

    assert _ClientEnvironment.TEST_CLIENTS.is_set() is False
    assert _ClientEnvironment.TEST_CLIENTS.getenv() is None
    assert _ClientEnvironment.TEST_CLIENTS.get() == {}


@pytest.mark.usefixtures("grouped_environ")
@pytest.mark.parametrize(
    ("environ", "message"),
    [
        (
            {"TEST_CLIENTS__POS": "x"},
            "Invalid environment variable name 'TEST_CLIENTS__POS': expected TEST_CLIENTS__<KEY>__<FIELD>.",
        ),
        (
            {"TEST_CLIENTS____SECRET": "x"},
            "Invalid environment variable name 'TEST_CLIENTS____SECRET': expected TEST_CLIENTS__<KEY>__<FIELD>.",
        ),
        (
            {"TEST_CLIENTS__POS__": "x"},
            "Invalid environment variable name 'TEST_CLIENTS__POS__': expected TEST_CLIENTS__<KEY>__<FIELD>.",
        ),
        pytest.param(
            {"TEST_CLIENTS__pos__SECRET": "x"},
            "Invalid environment variable name 'TEST_CLIENTS__pos__SECRET': the key and field must be upper case.",
            marks=_CASE_SENSITIVE_ENVIRON,
        ),
        pytest.param(
            {"TEST_CLIENTS__POS__secret": "x"},
            "Invalid environment variable name 'TEST_CLIENTS__POS__secret': the key and field must be upper case.",
            marks=_CASE_SENSITIVE_ENVIRON,
        ),
        (
            {"TEST_CLIENTS__POS__SECRET": "x", "TEST_CLIENTS__POS__LABEL": "x"},
            "Invalid environment variable name 'TEST_CLIENTS__POS__LABEL': LABEL is not a field of _Client, expected one of SECRET, ROLE, ENABLED, MAX_SESSIONS, TIMEOUT, SCOPES.",
        ),
        (
            {"TEST_CLIENTS__POS__SECRET": "x", "TEST_CLIENTS__POS__ENABLED": "maybe"},
            "Invalid boolean value: 'maybe' for TEST_CLIENTS__POS__ENABLED",
        ),
        (
            {"TEST_CLIENTS__POS__SECRET": "x", "TEST_CLIENTS__POS__ROLE": "owner"},
            "Invalid enum value: 'owner' for TEST_CLIENTS__POS__ROLE",
        ),
        (
            {"TEST_CLIENTS__POS__ROLE": "admin", "TEST_CLIENTS__POS__SECRET": " "},
            "Missing environment variable TEST_CLIENTS__POS__SECRET for the required field 'secret' of _Client.",
        ),
    ],
)
def test_grouped_env_var_rejects_invalid_variables(
    environ: dict[str, str], message: str
):
    """A malformed name, an unknown field, a bad value or a missing field is an error.

    Args:
        environ: The variables of the group.
        message: The expected error message.
    """
    os.environ.update(environ)

    with pytest.raises(EnvironmentVarValueError) as error:
        _ClientEnvironment.TEST_CLIENTS.get()

    assert str(error.value) == message


@pytest.mark.usefixtures("grouped_environ")
def test_grouped_env_var_round_trips_through_set(monkeypatch: pytest.MonkeyPatch):
    """``set`` replaces all variables of the group with the given dataclasses.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setattr("reflex_base.environment._SET_CALLBACKS", {})
    calls = []
    _on_env_var_set("TEST_CLIENTS", lambda: calls.append(_test_clients_environ()))
    os.environ["TEST_CLIENTS__STALE__SECRET"] = "x"
    clients = {
        "pos": _Client(
            secret="s3cr3t",
            role=_Role.ADMIN,
            enabled=False,
            max_sessions=3,
            timeout=timedelta(minutes=5, milliseconds=1),
            scopes=["read", "write"],
        ),
        "my_app": _Client(secret="other"),
    }

    _ClientEnvironment.TEST_CLIENTS.set(clients)

    written = {
        "TEST_CLIENTS__POS__SECRET": "s3cr3t",
        "TEST_CLIENTS__POS__ROLE": "admin",
        "TEST_CLIENTS__POS__ENABLED": "False",
        "TEST_CLIENTS__POS__MAX_SESSIONS": "3",
        "TEST_CLIENTS__POS__TIMEOUT": "300001000us",
        "TEST_CLIENTS__POS__SCOPES": "read,write",
        "TEST_CLIENTS__MY_APP__SECRET": "other",
        "TEST_CLIENTS__MY_APP__ROLE": "viewer",
        "TEST_CLIENTS__MY_APP__ENABLED": "True",
        "TEST_CLIENTS__MY_APP__MAX_SESSIONS": "1",
        "TEST_CLIENTS__MY_APP__SCOPES": "",
    }
    assert _test_clients_environ() == written
    assert _ClientEnvironment.TEST_CLIENTS.get() == clients

    _ClientEnvironment.TEST_CLIENTS.set(None)

    assert _test_clients_environ() == {}
    assert calls == [written, {}]


@pytest.mark.usefixtures("grouped_environ")
@pytest.mark.parametrize(
    "value", [{"my_app": _Client(secret="y", role=_Role.ADMIN)}, None]
)
def test_grouped_env_var_override_restores_every_variable_of_the_group(
    value: dict[str, _Client] | None,
):
    """``override`` replaces the whole group for the block and puts back its raw variables.

    Args:
        value: The value to override the group with.
    """
    previous = {
        "TEST_CLIENTS__POS__SECRET": "x",
        "TEST_CLIENTS__POS__ENABLED": "no",
        "TEST_CLIENTS__POS__ROLE": " ",
    }
    os.environ.update(previous)

    with _ClientEnvironment.TEST_CLIENTS.override(value):
        assert _ClientEnvironment.TEST_CLIENTS.getenv() == value

    assert _test_clients_environ() == previous


@pytest.mark.usefixtures("grouped_environ")
@pytest.mark.parametrize("key", ["", "My_App", "my__app", "my_app_"])
def test_grouped_env_var_set_rejects_a_key_it_cannot_read_back(key: str):
    """A key must be the lower case form of a KEY in a variable name.

    Args:
        key: The invalid key.
    """
    os.environ["TEST_CLIENTS__POS__SECRET"] = "x"

    with pytest.raises(ValueError) as error:
        _ClientEnvironment.TEST_CLIENTS.set({key: _Client(secret="y")})

    assert str(error.value) == (
        f"Invalid key {key!r} for TEST_CLIENTS: keys must be non-empty and lower "
        "case, and must neither contain '__' nor end with '_'."
    )
    assert _test_clients_environ() == {"TEST_CLIENTS__POS__SECRET": "x"}


@pytest.mark.usefixtures("grouped_environ")
def test_grouped_env_var_set_rejects_none_for_a_required_field():
    """None leaves a variable unset, which reads back as missing for a required field."""
    os.environ["TEST_CLIENTS__POS__SECRET"] = "x"

    with pytest.raises(ValueError) as error:
        _ClientEnvironment.TEST_CLIENTS.set({"pos": _Client(secret=None)})  # pyright: ignore[reportArgumentType]

    assert str(error.value) == (
        "Invalid value for TEST_CLIENTS__POS__SECRET: the required field 'secret' "
        "of _Client is None, which no environment variable can hold."
    )
    assert _test_clients_environ() == {"TEST_CLIENTS__POS__SECRET": "x"}


@pytest.mark.usefixtures("grouped_environ")
def test_grouped_env_var_set_keeps_the_group_when_the_os_refuses_a_variable():
    """A variable the OS cannot store leaves the previous variables in place."""
    os.environ["TEST_CLIENTS__POS__SECRET"] = "x"

    with pytest.raises(ValueError) as error:
        _ClientEnvironment.TEST_CLIENTS.set({
            "pos": _Client(secret="y"),
            "a=b": _Client(secret="z"),
        })

    assert str(error.value) == "illegal environment variable name"
    assert _test_clients_environ() == {"TEST_CLIENTS__POS__SECRET": "x"}


def test_grouped_env_var_set_rejects_a_value_that_is_not_a_mapping():
    """A grouped variable is set from a mapping of dataclasses by key."""
    with pytest.raises(TypeError) as error:
        _ClientEnvironment.TEST_CLIENTS.set(_Client(secret="x"))  # pyright: ignore[reportArgumentType]

    assert str(error.value) == (
        "TEST_CLIENTS must be set to a mapping of _Client by key, not _Client."
    )


@pytest.mark.usefixtures("grouped_environ")
@pytest.mark.parametrize(
    ("field_type", "expected"),
    [
        (str, None),
        (dict[str, int], None),
        (dict[str, _Client], {"pos": _Client(secret="x")}),
        (Mapping[str, _Client] | None, {"pos": _Client(secret="x")}),
    ],
)
def test_only_a_mapping_of_dataclasses_reads_grouped_variables(
    field_type: Any, expected: dict[str, _Client] | None
):
    """Other types, including a mapping of anything else, ignore grouped variables.

    Args:
        field_type: The type of the environment variable.
        expected: The value it reads.
    """
    os.environ["TEST_CLIENTS__POS__SECRET"] = "x"
    env_var_instance = EnvVar("TEST_CLIENTS", None, field_type)

    assert env_var_instance.is_set() is (expected is not None)
    assert env_var_instance.get() == expected


@dataclasses.dataclass
class _Ranked:
    """A group dataclass whose fields are enums."""

    mixed: _Mixed
    levels: list[_Level] = dataclasses.field(default_factory=list)


@pytest.mark.usefixtures("grouped_environ")
def test_grouped_env_var_fields_read_and_write_enum_members_like_plain_variables():
    """A field reads an enum member by name and writes a member its value cannot name by name."""
    env_var_instance = EnvVar("TEST_CLIENTS", {}, dict[str, _Ranked])
    os.environ.update({
        "TEST_CLIENTS__POS__MIXED": "int",
        "TEST_CLIENTS__POS__LEVELS": "high:LOW:2",
    })

    assert env_var_instance.get() == {
        "pos": _Ranked(mixed=_Mixed.INT, levels=[_Level.HIGH, _Level.LOW, _Level.HIGH])
    }

    value = {
        "pos": _Ranked(mixed=_Mixed.INT, levels=[_Level.LOW]),
        "my_app": _Ranked(mixed=_Mixed.TEXT),
    }
    env_var_instance.set(value)

    assert _test_clients_environ() == {
        "TEST_CLIENTS__POS__MIXED": "INT",
        "TEST_CLIENTS__POS__LEVELS": "1",
        "TEST_CLIENTS__MY_APP__MIXED": "1",
        "TEST_CLIENTS__MY_APP__LEVELS": "",
    }
    assert env_var_instance.get() == value
