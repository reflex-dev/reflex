"""An environment variable's value type is solved from the type its values are read as."""

from datetime import timedelta
from pathlib import Path
from typing import assert_type

from reflex_base.environment import EnvVar, PerformanceMode


class _NameVar(EnvVar[str]):
    def __init__(self, name: str) -> None:
        """Initialize a string environment variable.

        Args:
            name: The environment variable name.
        """
        super().__init__(name=name, default="", type_=str)


assert_type(EnvVar("NAME", "", str), EnvVar[str])
assert_type(EnvVar[str]("NAME", "", type_=str), EnvVar[str])
assert_type(EnvVar("PORTS", [], list[int]).get(), list[int])
assert_type(EnvVar("DIR", Path(), Path).get(), Path)
assert_type(EnvVar("TIMEOUT", timedelta(0), timedelta).get(), timedelta)
assert_type(
    EnvVar("MODE", PerformanceMode.WARN, PerformanceMode).get(), PerformanceMode
)
assert_type(_NameVar("NAME").get(), str)

EnvVar("TIMEOUT", timedelta(0), timedelta).set(timedelta(seconds=1))
