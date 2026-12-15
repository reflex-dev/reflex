"""Regression checks for the initial docs page payload."""

import re
from pathlib import Path

import pytest
import reflex as rx
from reflex_base.registry import RegistrationContext

APP = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "family,variable", [("Inter", "--font-sans"), ("Geist", "--font-heading")]
)
def test_roboto_fallback(family: str, variable: str):
    """Devices without Arial can use a separately adjusted local Roboto."""
    css = (APP / "assets/docs-theme.css").read_text()
    stack = css.split(f"{variable}:", 1)[1].split(";", 1)[0]
    fallback = f"'{family} Roboto Fallback'"
    assert fallback in stack
    face = css.split(f"font-family: {fallback};", 1)[1].split("}", 1)[0]
    assert "local('Roboto')" in face
    assert "size-adjust:" in face


def test_scatter_data_is_lazy():
    """The example starts empty and preserves its data across repeat mounts."""
    source = (APP.parent / "library/graphing/other-charts/pyplot.md").read_text()
    blocks = re.findall(
        r"^```python[^\n]*exec\n(.*?)^```", source, re.MULTILINE | re.DOTALL
    )
    namespace: dict = {"__name__": __name__}
    with RegistrationContext(_config=rx.Config(app_name="reflex_docs")):
        for block in blocks:
            if (
                "class PyplotState" in block
                or "from matplotlib.figure import Figure" in block
            ):
                exec(block, namespace)
        state = namespace["PyplotState"](_reflex_internal_init=True)
        assert not state.plot_data and not state.scale
        state.load()
        assert len(state.plot_data) == 2
        assert len(state.scale) == state.num_points
        scale = list(state.scale)
        state.load()
        assert state.scale == scale
