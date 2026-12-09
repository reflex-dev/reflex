"""A pytest plugin that runs a test session on the native parts.

    REFLEX_RS_NATIVE=all uv run pytest tests/units -p reflex_rs_transport.pytest_accel

Besides `accel.install`, the `json` part replaces
`reflex_base.utils.format.json_dumps`, so the tests of Reflex's own encoder
check the native one.
"""

from __future__ import annotations

from typing import Any

from reflex_base.utils import format as format_module

from . import accel

_python_json_dumps = format_module.json_dumps


def _json_dumps(obj: Any, separators: tuple[str, str] | None = None, **kwargs) -> str:
    """Encode natively what `json_dumps` encodes with its shared encoder.

    Args:
        obj: The object.
        separators: The item and key separators.
        **kwargs: Options only Python's encoder has.

    Returns:
        The JSON.
    """
    if kwargs or not (separators is None or isinstance(separators, tuple)):
        return _python_json_dumps(obj, separators, **kwargs)
    return accel.dumps(obj, separators)


def pytest_configure(config: Any) -> None:
    """Install the parts named in `REFLEX_RS_NATIVE` before tests are collected.

    Args:
        config: The pytest config.
    """
    parts = accel.parts_from_env()
    accel.install(parts)
    if "json" in parts:
        format_module.json_dumps = _json_dumps
