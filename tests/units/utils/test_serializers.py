import datetime
import decimal
import json
import os
import subprocess
import sys
from enum import Enum
from pathlib import Path
from typing import Any

import pytest
from reflex_base.constants.colors import Color
from reflex_base.utils.format import json_dumps
from reflex_base.vars.base import LiteralVar

from reflex.utils import serializers

pytest.importorskip("pydantic")

from pydantic import BaseModel as Base


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires fork")
@pytest.mark.parametrize("lookup", ["get_serializer", "get_serializer_type"])
def test_serializer_lookup_after_fork(lookup: str) -> None:
    """Forking during a lookup must not leave the child with an orphaned lock.

    Args:
        lookup: The serializer lookup to exercise.
    """
    script = """
import os
import select
import signal
import threading
import warnings
from reflex_base.utils import serializers

entered = threading.Event()
release = threading.Event()

class HashMeta(type):
    calls = 0

    def __hash__(cls):
        if threading.current_thread().name == "lookup":
            HashMeta.calls += 1
            # First hash is the cache key; second is the locked registry lookup.
            if HashMeta.calls == 2:
                entered.set()
                assert release.wait(5)
        return type.__hash__(cls)

class Target(metaclass=HashMeta):
    pass

lookup = getattr(serializers, LOOKUP)
thread = threading.Thread(target=lookup, args=(Target,), name="lookup")
thread.start()
assert entered.wait(5)
# Let a pre-fork synchronization hook wait for the active lookup to finish.
timer = threading.Timer(0.5, release.set)
timer.start()
read_fd, write_fd = os.pipe()
with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    pid = os.fork()
if pid == 0:
    os.close(read_fd)
    lookup(int)
    os.write(write_fd, b"OK")
    os._exit(0)

os.close(write_fd)
try:
    ready, _, _ = select.select([read_fd], [], [], 3)
    assert ready, "forked child hung in serializer lookup"
    assert os.read(read_fd, 2) == b"OK"
finally:
    release.set()
    thread.join(5)
    timer.join(5)
    os.close(read_fd)
    finished, _ = os.waitpid(pid, os.WNOHANG)
    if not finished:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
""".replace("LOOKUP", repr(lookup))
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_serializer_with_no_module_name() -> None:
    """Custom serializers must accept classes without a string module name."""
    script = """
import reflex as rx
from reflex_base.utils import serializers

class Value:
    __module__ = None

assert serializers.get_serializer(Value) is None
assert serializers.get_serializer_type(Value) is None

@rx.serializer
def serialize_value(value: Value) -> str:
    return "custom"

assert serializers.serialize(Value(), get_type=True) == ("custom", str)
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("reverse_bases", [False, True])
@pytest.mark.parametrize("first_lookup", ["get_serializer", "get_serializer_type"])
@pytest.mark.parametrize("module_name", [None, "application"])
def test_optional_multiple_inheritance_precedence(
    reverse_bases: bool, first_lookup: str, module_name: str | None
) -> None:
    """Optional base serializers must have stable precedence on first use.

    Args:
        reverse_bases: Whether to reverse the optional base classes.
        first_lookup: The lookup to perform before either library is registered.
        module_name: The optional subclass's module name.
    """
    pytest.importorskip("pandas")
    pytest.importorskip("PIL")
    script = (
        """
from pandas import DataFrame
from PIL.Image import Image
from reflex_base.utils import serializers

bases = (Image, DataFrame) if REVERSE_BASES else (DataFrame, Image)
Both = type("Both", bases, {"__module__": MODULE_NAME})
expected = {
    "get_serializer": serializers.serialize_image,
    "get_serializer_type": str,
}
assert getattr(serializers, FIRST_LOOKUP)(Both) is expected[FIRST_LOOKUP]
for value_type in (DataFrame, Image):
    serializers.get_serializer(value_type)
    serializers.get_serializer_type(value_type)
    serializers.get_serializer.cache_clear()
    serializers.get_serializer_type.cache_clear()
    assert serializers.get_serializer(Both) is serializers.serialize_image
    assert serializers.get_serializer_type(Both) is str

@serializers.serializer
def fallback(value: object) -> int:
    return 1

assert serializers.get_serializer(Both) is fallback
assert serializers.get_serializer_type(Both) is int
assert serializers.get_serializer(Image) is serializers.serialize_image

@serializers.serializer
def exact(value: Both) -> str:
    return "custom"

assert serializers.get_serializer(Both) is exact
assert serializers.get_serializer_type(Both) is str
"""
        .replace("REVERSE_BASES", repr(reverse_bases))
        .replace("FIRST_LOOKUP", repr(first_lookup))
        .replace("MODULE_NAME", repr(module_name))
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_optional_serializer_dependencies_are_lazy() -> None:
    """Importing serializers must not import heavyweight optional libraries."""
    script = """
import sys

from reflex_base.utils import serializers  # noqa: F401

optional_modules = ("pandas", "plotly", "PIL", "sqlmodel", "sqlalchemy")
loaded = [name for name in optional_modules if name in sys.modules]
assert not loaded, f"optional serializer dependencies imported eagerly: {loaded}"
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )

    assert result.returncode == 0, result.stderr


def test_lazy_serializer_preserves_custom_registration() -> None:
    """Loading an optional output type must preserve custom serializers."""
    pytest.importorskip("pandas")
    script = """
from pandas import DataFrame
from reflex_base.utils import serializers

@serializers.serializer(overwrite=True)
def custom_dataframe(value: DataFrame):
    return "custom"

assert serializers.get_serializer(DataFrame) is custom_dataframe
assert serializers.get_serializer_type(DataFrame) is dict
serializers.get_serializer.cache_clear()
assert serializers.get_serializer(DataFrame) is custom_dataframe
assert serializers.serialize(DataFrame()) == "custom"
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_lazy_serializer_preserves_exact_type_precedence() -> None:
    """A broad fallback must not mask a built-in exact-type serializer."""
    pytest.importorskip("pandas")
    script = """
from pandas import DataFrame
from reflex_base.utils import serializers

class CustomFrame(DataFrame):
    pass

@serializers.serializer
def fallback(value: object) -> str:
    return "fallback"

assert serializers.get_serializer(DataFrame) is serializers.serialize_dataframe
assert serializers.get_serializer_type(DataFrame) is dict
assert serializers.get_serializer(CustomFrame) is fallback
assert serializers.get_serializer_type(CustomFrame) is str
serializers.get_serializer.cache_clear()
assert serializers.get_serializer(CustomFrame) is fallback
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_optional_serializer_annotations_resolve() -> None:
    """Runtime introspection must resolve optional serializer argument types."""
    pytest.importorskip("pandas")
    pytest.importorskip("plotly")
    pytest.importorskip("PIL")
    script = """
from typing import get_type_hints
from reflex_base.utils import serializers

for name in (
    "format_dataframe_values", "serialize_dataframe", "serialize_figure",
    "serialize_template", "serialize_image",
):
    hints = get_type_hints(getattr(serializers, name))
    assert all(isinstance(value, type) for key, value in hints.items() if key != "return")
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("lookup", ["get_serializer", "get_serializer_type"])
def test_optional_registration_during_subclass_lookup(lookup: str) -> None:
    """Concurrent first use must not invalidate an active registry iteration.

    Args:
        lookup: The serializer lookup to exercise.
    """
    pytest.importorskip("pandas")
    script = """
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pandas import DataFrame
from reflex_base.utils import serializers

entered = Event()
registered = Event()

class Target:
    pass

class BlockingMeta(type):
    def __subclasscheck__(cls, candidate):
        if candidate is Target:
            entered.set()
            assert registered.wait(5), "optional registration blocked"
        return False

class Sentinel(metaclass=BlockingMeta):
    pass

@serializers.serializer
def sentinel(value: Sentinel) -> str:
    return "sentinel"

with ThreadPoolExecutor(max_workers=1) as pool:
    pending = pool.submit(getattr(serializers, LOOKUP), Target)
    assert entered.wait(5), "subclass lookup did not start"
    try:
        assert serializers.get_serializer(DataFrame) is serializers.serialize_dataframe
    finally:
        registered.set()
    assert pending.result(timeout=5) is None
""".replace("LOOKUP", repr(lookup))
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("type_", "expected"),
    [(Enum, True)],
)
def test_has_serializer(type_: type, expected: bool):
    """Test that has_serializer returns the correct value.

    Args:
        type_: The type to check.
        expected: The expected result.
    """
    assert serializers.has_serializer(type_) == expected


@pytest.mark.parametrize(
    ("type_", "expected"),
    [
        (datetime.datetime, serializers.serialize_datetime),
        (datetime.date, serializers.serialize_datetime),
        (datetime.time, serializers.serialize_datetime),
        (datetime.timedelta, serializers.serialize_datetime),
        (Enum, serializers.serialize_enum),
    ],
)
def test_get_serializer(type_: type, expected: serializers.Serializer):
    """Test that get_serializer returns the correct value.

    Args:
        type_: The type to check.
        expected: The expected result.
    """
    assert serializers.get_serializer(type_) == expected


def test_add_serializer():
    """Test that adding a serializer works."""

    class Foo:  # noqa: B903
        """A test class."""

        def __init__(self, name: str):
            self.name = name

    def serialize_foo(value: Foo) -> str:
        """Serialize an foo to a string.

        Args:
            value: The value to serialize.

        Returns:
            The serialized value.
        """
        return value.name

    # Initially there should be no serializer for int.
    assert not serializers.has_serializer(Foo)
    assert serializers.serialize(Foo("hi")) is None

    # Register the serializer.
    assert serializers.serializer(serialize_foo) == serialize_foo

    # There should now be a serializer for int.
    assert serializers.has_serializer(Foo)
    assert serializers.get_serializer(Foo) == serialize_foo
    assert serializers.serialize(Foo("hi")) == "hi"

    # Remove the serializer.
    serializers.SERIALIZERS.pop(Foo)
    # LRU cache will still have the serializer, so we need to clear it.
    assert serializers.has_serializer(Foo)
    serializers.get_serializer.cache_clear()
    assert not serializers.has_serializer(Foo)


class StrEnum(str, Enum):
    """An enum also inheriting from str."""

    FOO = "foo"
    BAR = "bar"


class FooBarEnum(Enum):
    """A lone enum class."""

    FOO = "foo"
    BAR = "bar"


class EnumWithPrefix(Enum):
    """An enum with a serializer adding a prefix."""

    FOO = "foo"
    BAR = "bar"


@serializers.serializer
def serialize_EnumWithPrefix(enum: EnumWithPrefix) -> str:
    return "prefix_" + enum.value


class BaseSubclass(Base):
    """A class inheriting from Base for testing."""

    ts: datetime.timedelta = datetime.timedelta(1, 1, 1)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("test", "test"),
        (1, 1),
        (1.0, 1.0),
        (True, True),
        (False, False),
        (None, None),
        ([1, 2, 3], [1, 2, 3]),
        ([1, "2", 3.0], [1, "2", 3.0]),
        ([{"key": 1}, {"key": 2}], [{"key": 1}, {"key": 2}]),
        (StrEnum.FOO, "foo"),
        ([StrEnum.FOO, StrEnum.BAR], ["foo", "bar"]),
        (
            {"key1": [1, 2, 3], "key2": [StrEnum.FOO, StrEnum.BAR]},
            {
                "key1": [1, 2, 3],
                "key2": ["foo", "bar"],
            },
        ),
        (EnumWithPrefix.FOO, "prefix_foo"),
        ([EnumWithPrefix.FOO, EnumWithPrefix.BAR], ["prefix_foo", "prefix_bar"]),
        (
            {"key1": EnumWithPrefix.FOO, "key2": EnumWithPrefix.BAR},
            {
                "key1": "prefix_foo",
                "key2": "prefix_bar",
            },
        ),
        (FooBarEnum.FOO, "foo"),
        ([FooBarEnum.FOO, FooBarEnum.BAR], ["foo", "bar"]),
        (
            {"key1": FooBarEnum.FOO, "key2": FooBarEnum.BAR},
            {
                "key1": "foo",
                "key2": "bar",
            },
        ),
        (
            BaseSubclass(ts=datetime.timedelta(1, 1, 1)),
            {
                "ts": "1 day, 0:00:01.000001",
            },
        ),
        (
            [1, LiteralVar.create("hi")],
            [1, "hi"],
        ),
        (
            (1, LiteralVar.create("hi")),
            [1, "hi"],
        ),
        ({1: 2, 3: 4}, {1: 2, 3: 4}),
        (
            {1: LiteralVar.create("hi")},
            {1: "hi"},
        ),
        (datetime.datetime(2021, 1, 1, 1, 1, 1, 1), "2021-01-01 01:01:01.000001"),
        (datetime.date(2021, 1, 1), "2021-01-01"),
        (datetime.time(1, 1, 1, 1), "01:01:01.000001"),
        (datetime.timedelta(1, 1, 1), "1 day, 0:00:01.000001"),
        (
            [datetime.timedelta(1, 1, 1), datetime.timedelta(1, 1, 2)],
            ["1 day, 0:00:01.000001", "1 day, 0:00:01.000002"],
        ),
        (Color(color="slate", shade=1), "var(--slate-1)"),
        (Color(color="orange", shade=1, alpha=True), "var(--orange-a1)"),
        (Color(color="accent", shade=1, alpha=True), "var(--accent-a1)"),
        (decimal.Decimal("123.456"), 123.456),
        (decimal.Decimal("-0.5"), -0.5),
        (decimal.Decimal(0), 0.0),
    ],
)
def test_serialize(value: Any, expected: str):
    """Test that serialize returns the correct value.

    Args:
        value: The value to serialize.
        expected: The expected result.
    """
    assert json.loads(json_dumps(value)) == json.loads(json_dumps(expected))


class _ReversedSet(set):
    """A set that iterates in descending order, unlike small-int sets."""

    def __iter__(self):
        """Iterate in descending order.

        Returns:
            The descending iterator.
        """
        return iter(sorted(set.__iter__(self), reverse=True))


def test_sorted_set_is_deterministic_and_serialize_set_is_not_sorted():
    """Compiled output sorts sets; a state delta keeps the cheap list.

    Compiled output and cache fingerprints embed serialized sets; a
    hash-seed-dependent order churns files on every process restart. A delta
    is serialized on every update and its order carries no meaning.
    """
    from reflex_base.vars import LiteralVar

    assert serializers.sorted_set({"b", "c", "a"}) == ["a", "b", "c"]
    assert serializers.sorted_set({3, 1, 2}) == [1, 2, 3]
    # Unsortable element mixes sort by their serialized form.
    assert serializers.sorted_set({1, "a"}) == serializers.sorted_set({"a", 1})
    assert set(serializers.serialize_set({1, "a"})) == {1, "a"}
    # The state-delta path keeps the set's own order: no sort per delta.
    assert serializers.serialize_set(_ReversedSet({1, 2, 3})) == [3, 2, 1]
    assert str(LiteralVar.create({"b", "c", "a"})) == '["a", "b", "c"]'
    assert str(LiteralVar.create({3, 1, 2})) == "[1, 2, 3]"


@pytest.mark.parametrize(
    ("value", "expected", "exp_var_is_string"),
    [
        ("test", '"test"', False),
        (1, "1", False),
        (1.0, "1.0", False),
        (True, "true", False),
        (False, "false", False),
        ([1, 2, 3], "[1, 2, 3]", False),
        ([{"key": 1}, {"key": 2}], '[({ ["key"] : 1 }), ({ ["key"] : 2 })]', False),
        (StrEnum.FOO, '"foo"', False),
        ([StrEnum.FOO, StrEnum.BAR], '["foo", "bar"]', False),
        (
            BaseSubclass(ts=datetime.timedelta(1, 1, 1)),
            '({ ["ts"] : "1 day, 0:00:01.000001" })',
            False,
        ),
        (
            datetime.datetime(2021, 1, 1, 1, 1, 1, 1),
            '"2021-01-01 01:01:01.000001"',
            True,
        ),
        (datetime.date(2021, 1, 1), '"2021-01-01"', True),
        (Color(color="slate", shade=1), '"var(--slate-1)"', True),
        (BaseSubclass, '"BaseSubclass"', True),
        (Path(), '"."', True),
        (decimal.Decimal("123.456"), "123.456", True),
        (decimal.Decimal("-0.5"), "-0.5", True),
    ],
)
def test_serialize_var_to_str(value: Any, expected: str, exp_var_is_string: bool):
    """Test that serialize with `to=str` passed to a Var is marked with _var_is_string.

    Args:
        value: The value to serialize.
        expected: The expected result.
        exp_var_is_string: The expected value of _var_is_string.
    """
    v = LiteralVar.create(value)
    assert str(v) == expected


def test_serialize_unordered_enum_set_is_deterministic():
    """Non-orderable enum values serialize independently of set iteration."""
    from enum import Enum

    class Choice(Enum):
        A = "a"
        B = "b"

    class ReversedSet(set):
        """Model a different process's iteration order."""

        def __iter__(self):
            """Iterate in the opposite order.

            Returns:
                The reversed iterator.
            """
            return reversed(list(super().__iter__()))

    values = {Choice.A, Choice.B}
    assert serializers.sorted_set(values) == serializers.sorted_set(ReversedSet(values))


def test_serialize_numpy_values():
    """Numpy scalars and arrays serialize as the Python values they hold.

    Values computed with pandas or numpy, such as ``df["price"].sum()``, are
    numpy scalars. Without a serializer they reached the browser as null.
    """
    np = pytest.importorskip("numpy")

    assert json.loads(
        json_dumps({
            "total": np.int64(6),
            "flag": np.bool_(True),
            "ratio": np.float32(0.5),
            "big": np.uint64(2**64 - 1),
            "precise": np.longdouble(1.5),
            "complex": np.clongdouble(1 + 2j),
            "day": np.datetime64("2026-01-02"),
            "missing": np.datetime64("NaT"),
            "grid": np.array([[1, 2], [3, 4]]),
            "nested": [np.int8(-3), {"k": np.array([True, False])}],
        })
    ) == {
        "total": 6,
        "flag": True,
        "ratio": 0.5,
        "big": 2**64 - 1,
        "precise": 1.5,
        "complex": None,
        "day": "2026-01-02",
        "missing": None,
        "grid": [[1, 2], [3, 4]],
        "nested": [-3, {"k": [True, False]}],
    }
