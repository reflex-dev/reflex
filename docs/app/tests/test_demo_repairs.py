"""Regression coverage for docs demos that crashed, misled or did needless work."""

import re
from pathlib import Path
from uuid import uuid4

import pytest
import reflex as rx
from matplotlib.figure import Figure
from reflex_base.registry import RegistrationContext
from reflex_base.utils.serializers import serialize
from reflex_components_core.el.elements.forms import Label
from reflex_components_radix.primitives.form import FormLabel
from reflex_components_radix.themes.typography.text import Text

from reflex_docs.docgen_pipeline import render_docgen_document

DOCS = Path(__file__).resolve().parents[2]
THEME_CSS = Path(__file__).resolve().parents[1] / "assets" / "docs-theme.css"


@pytest.fixture(autouse=True)
def isolated_registration():
    """Keep the demos' state classes out of the shared registries other tests use."""
    with RegistrationContext(
        _config=rx.Config(app_name="reflex_docs", frontend_path="/docs")
    ):
        yield


def walk(component):
    """Yield each component in a tree.

    Args:
        component: The root of the tree.

    Yields:
        The root and every descendant.
    """
    yield component
    for child in component.children:
        yield from walk(child)


def code_blocks(page: str, kinds: set[str]) -> list[str]:
    """Return the code of a docs page's python blocks of the given kinds.

    Args:
        page: The page's path below the docs directory.
        kinds: The block kinds to keep, such as ``exec`` or ``demo exec``.

    Returns:
        The code of each matching block, in document order.
    """
    return [
        code
        for kind, code in re.findall(
            r"^```python ([^\n]+)\n(.*?)^```",
            (DOCS / page).read_text(),
            re.MULTILINE | re.DOTALL,
        )
        if kind in kinds
    ]


def exec_page(page: str) -> dict:
    """Run a docs page's exec blocks in a fresh namespace.

    Args:
        page: The page's path below the docs directory.

    Returns:
        The namespace the blocks defined.
    """
    namespace = {"__name__": f"demo_repairs_{uuid4().hex}"}
    for code in code_blocks(page, {"exec", "demo exec"}):
        exec(code, namespace)
    return namespace


def text_of(component) -> str:
    """Return the literal text a component renders as its first child.

    Args:
        component: A component whose first child is a string.

    Returns:
        The text.
    """
    return str(component.children[0].contents).strip('"')


def test_browser_storage_settings_labels_need_no_form_field():
    """The settings dialog labels its controls without Radix form labels."""
    settings = exec_page("api-reference/browser_storage.md")["app_settings_example"]()
    nodes = list(walk(settings))
    assert [node for node in nodes if isinstance(node, FormLabel)] == []
    assert [text_of(node) for node in nodes if isinstance(node, Label)] == [
        "Theme",
        "Sidebar Visible",
        "Update Frequency (seconds)",
    ]


def test_inline_style_demo_children_set_no_color_of_their_own():
    """Only the overriding child sets a color, so the other inherits the box's."""
    demo = next(
        code
        for code in code_blocks("styling/overview.md", {"demo"})
        if 'color="blue"' in code
    )
    box = eval(demo, {"rx": rx})
    assert str(box.style["color"]) == '"blue"'
    assert [
        (text_of(node), str(node.style.get("color")))
        for node in walk(box)
        if isinstance(node, Text)
    ] == [("Default Text", "None"), ("Red Text", '"red"')]


def test_custom_font_demo_family_is_served_by_the_docs_app():
    """The font family the demo sets is declared by the docs theme stylesheet."""
    demo = next(
        code
        for code in code_blocks("styling/custom-stylesheets.md", {"demo"})
        if "font_family" in code
    )
    assert str(eval(demo, {"rx": rx}).style["fontFamily"]) == '"JetBrains Mono"'
    family = "JetBrains Mono"
    faces = [
        (
            re.search(r"font-family: '([^']+)'", face)[1],
            re.search(r"src: (.*);", face)[1],
        )
        for face in re.findall(r"@font-face \{([^}]*)\}", THEME_CSS.read_text())
    ]
    assert [src for name, src in faces if name == family] == [
        "url(@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2)"
        " format('woff2-variations')",
        "url(@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-ext-wght-normal.woff2)"
        " format('woff2-variations')",
    ]


def test_dashboard_dialog_demos_open_their_own_dialog():
    """The dialog layout demo and the full app below it do not share a state."""
    body, _ = render_docgen_document(
        "docs/getting_started/dashboard_tutorial_demo_repairs.md",
        str(DOCS / "getting_started" / "dashboard_tutorial.md"),
    )
    open_states = [
        str(node.open).rpartition(".")[0].rpartition("____")[2]
        for node in walk(body)
        if type(node).__name__ == "DialogRoot"
    ]
    assert open_states == [
        "state5",
        "dialog_layout_state",
        "dialog_state3",
        "state4",
        "state4",
        "state5",
    ]


def test_pyplot_figures_are_not_drawn_before_the_demo_mounts(monkeypatch):
    """Hydrating any docs page computes the vars, which must not run matplotlib."""
    state_type = exec_page("library/graphing/other-charts/pyplot.md")["PyplotState"]
    saved = []
    savefig = Figure.savefig
    monkeypatch.setattr(
        Figure,
        "savefig",
        lambda fig, *args, **kwargs: saved.append(fig) or savefig(fig, *args, **kwargs),
    )
    state = state_type(_reflex_internal_init=True)
    assert (state.fig_light, state.fig_dark) == (None, None)
    assert serialize(state.fig_light) is None
    assert saved == []

    state_type.load.fn(state)
    state._mark_dirty_computed_vars()
    figures = [state.fig_light, state.fig_dark]
    assert [type(fig) for fig in figures] == [Figure, Figure]
    for fig in figures:
        assert re.fullmatch(r"data:image/png;base64,[A-Za-z0-9+/]+=*", serialize(fig))
    assert saved == figures


def test_match_prop_prose_describes_the_demo_cases():
    """The sentence under the match-as-prop demo names the demo's own cases."""
    page = (DOCS / "library" / "dynamic-rendering" / "match.md").read_text()
    demo = next(
        code
        for code in code_blocks("library/dynamic-rendering/match.md", {"demo exec"})
        if "def match_prop_demo_" in code
    )
    cases = re.search(
        r"color_scheme=rx\.match\(\s*MatchPropState\.value,(.*?)\n\s*\),\n\s*size=",
        demo,
        re.DOTALL,
    )[1]
    prose = re.search(r"In the example above, (.*?)\n\n", page, re.DOTALL)[1]
    assert re.findall(r"\((\d+), \"(\w+)\"\)", cases) == [
        (value, color)
        for color, value in re.findall(r"(\w+) when\s+(?:the value|it) is (\d+)", prose)
    ]
    assert re.findall(r'^\s*"(\w+)",$', cases, re.MULTILINE) == re.findall(
        r"and (\w+) for any other value", prose
    )
