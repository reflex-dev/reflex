"""Regression checks for the initial docs page payload."""

import re
from pathlib import Path
from unittest.mock import patch

import pytest
import reflex as rx
from matplotlib.figure import Figure
from reflex.state import all_base_state_classes
from reflex_base.registry import RegistrationContext

APP = Path(__file__).resolve().parents[1]
INTER_STACK = "Inter, 'Inter Fallback', 'Inter Roboto Fallback', Arial, sans-serif"


@pytest.mark.parametrize(
    "family,variable,expected_stack,size,ascent,descent",
    [
        ("Inter", "--font-sans", INTER_STACK, "107.71%", "89.94%", "22.4%"),
        (
            "Geist",
            "--font-heading",
            f"Geist, 'Geist Fallback', 'Geist Roboto Fallback', {INTER_STACK}",
            "105.08%",
            "95.64%",
            "28.07%",
        ),
    ],
)
def test_roboto_fallback(
    family: str,
    variable: str,
    expected_stack: str,
    size: str,
    ascent: str,
    descent: str,
):
    """Devices without Arial can use a separately adjusted local Roboto."""
    css = (APP / "assets/docs-theme.css").read_text()
    stack = css.split(f"{variable}:", 1)[1].split(";", 1)[0]
    assert stack.strip() == expected_stack
    faces = re.findall(r"@font-face\s*\{([^}]*)\}", css)
    family_rule = f"font-family: '{family} Roboto Fallback';"
    assert [" ".join(face.split()) for face in faces if family_rule in face] == [
        f"{family_rule} src: local('Roboto'), local('Roboto-Regular'); "
        f"size-adjust: {size}; ascent-override: {ascent}; "
        f"descent-override: {descent}; line-gap-override: 0%;"
    ]


# RegistrationContext isolates substates, but their names are process-global.
@patch.dict(all_base_state_classes)
def test_scatter_data_is_lazy(monkeypatch):
    """The example starts empty and preserves its data across repeat mounts."""
    source = (APP.parent / "library/graphing/other-charts/pyplot.md").read_text()
    blocks = re.findall(
        r"^```python[^\n]*exec\n(.*?)^```", source, re.MULTILINE | re.DOTALL
    )
    namespace: dict = {"__name__": __name__}
    with RegistrationContext(_config=rx.Config(app_name="reflex_docs")):
        exec(next(block for block in blocks if "class PyplotState" in block), namespace)
        saved = []
        savefig = Figure.savefig

        def record_savefig(fig, *args, **kwargs):
            """Record the figure and save it with the original method.

            Args:
                fig: The figure to record and save.
                *args: Positional arguments passed to savefig.
                **kwargs: Keyword arguments passed to savefig.

            Returns:
                The result of the original savefig method.
            """
            saved.append(fig)
            return savefig(fig, *args, **kwargs)

        monkeypatch.setattr(Figure, "savefig", record_savefig)
        state = namespace["PyplotState"](_reflex_internal_init=True)
        assert (state.fig_light, state.fig_dark) == (None, None)
        assert saved == []
        state.load()
        images = (state.fig_light, state.fig_dark)
        assert len(saved) == 2
        for image, figure in zip(images, saved, strict=True):
            assert re.fullmatch(r"data:image/png;base64,[A-Za-z0-9+/]+=*", image)
            series = figure.axes[0].collections
            assert len(series) == 2
            assert [len(points.get_offsets()) for points in series] == [
                state.num_points
            ] * 2
        state.load()
        assert (state.fig_light, state.fig_dark) == images
        assert len(saved) == 2
        state.randomize()
        assert len(saved) == 4
