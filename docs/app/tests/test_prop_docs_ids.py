"""Regression coverage for stable property-control identities."""


def test_prop_ids_do_not_depend_on_evaluation_order():
    """Partial page compiles must reuse the same state variable names."""
    from reflex_docs.pages.docs.component import get_id

    first = get_id("module.Button.size")
    other = get_id("module.Text.size")
    expanded = get_id("module.Button.size.expanded")
    assert get_id("module.Button.size") == first
    assert len({first, other, expanded}) == 3


def test_repeated_prop_controls_reuse_their_state_variable():
    """The same component documented twice can share its stable control ID."""
    from typing import Literal

    import reflex as rx
    from reflex_components_radix.themes.components.button import Button
    from reflex_docgen import PropDocumentation

    from reflex_docs.pages.docs.component import render_select

    prop = PropDocumentation(
        name="size",
        type=rx.Var[Literal["1", "2", "3"]],
        description="Size of the button.",
        default_value="1",
    )
    first = {}
    second = {}
    render_select(prop, Button, first)
    render_select(prop, Button, second)
    assert str(first["size"]) == str(second["size"])


def test_preview_defaults_follow_declared_literal_order():
    """Sharing a cached Var must not change a component's first option."""
    from reflex_components_radix.primitives.accordion import AccordionRoot
    from reflex_components_radix.themes.components.slider import Slider
    from reflex_docgen import generate_documentation

    from reflex_docs.pages.docs.component import PropDocsState, get_id, render_select

    defaults = {}
    for component in (AccordionRoot, Slider):
        props = generate_documentation(component).props
        orientation = next(p for p in props if p.name == "orientation")
        render_select(orientation, component, {})
        key = get_id(f"{component.__module__}.{component.__qualname__}.orientation")
        defaults[component] = PropDocsState.__fields__[key].default
    assert defaults == {AccordionRoot: "vertical", Slider: "horizontal"}


def test_markdown_preserves_declared_literal_order():
    """A warm import from another API page must not reorder the options."""
    from pathlib import Path

    from agent_files._plugin import _component_api_reference_markdown

    library = Path(__file__).resolve().parents[2] / "library"
    types = [
        line.split("|")[2].strip()
        for source in ("disclosure/accordion.md", "forms/slider.md")
        for line in _component_api_reference_markdown(library / source).splitlines()
        if line.startswith("| `orientation` |")
    ]
    assert types == [
        '`Literal["vertical", "horizontal"]`',
        '`Literal["horizontal", "vertical"]`',
    ]


def test_cached_prop_types_keep_declared_literal_and_union_order():
    """An equivalent type can have the opposite argument order in Var's cache."""
    from dataclasses import replace
    from types import GenericAlias
    from typing import Literal, get_args

    from reflex_base.vars.base import Var
    from reflex_components_moment.moment import Moment
    from reflex_components_radix.themes.components.hover_card import HoverCardContent
    from reflex_docgen import generate_documentation

    from reflex_docs.component_reference import prop_entry
    from reflex_docs.utils.library import prop_value_type

    for component, name, cached, expected, label in (
        (
            HoverCardContent,
            "align",
            Literal["center", "start", "end"],
            ("start", "center", "end"),
            'Literal["start", "center", "end"]',
        ),
        (Moment, "trim", str | bool, (bool, str), "bool | str"),
    ):
        prop = next(
            p for p in generate_documentation(component).props if p.name == name
        )
        # GenericAlias keeps the test independent of the interpreter's import order.
        reordered = replace(prop, type=GenericAlias(Var, cached))
        assert get_args(prop_value_type(component, reordered)) == expected
        # The web and Markdown reference tables print the same declared order.
        assert prop_entry(reordered, component).label == label


def test_every_playground_sample_is_valid_python():
    """Selected options are added without breaking the preview's own code."""
    from pathlib import Path

    from reflex_docgen.markdown import parse_document

    from reflex_docs.playground import playground_lines

    library = Path(__file__).parents[2] / "library"
    previews = {
        (path.name, preview.name): preview.source
        for path in library.rglob("*.md")
        if (meta := parse_document(path.read_text(encoding="utf-8")).frontmatter)
        for preview in meta.component_previews
    }
    assert ("heading.md", "Heading") in previews
    for name, preview in previews.items():
        sample = "\n".join(
            line if isinstance(line, str) else f'{line.indent}{line.name}="1",'
            for line in playground_lines("rx.x", preview, ["size", "variant"])
        )
        compile(sample, str(name), "exec")


def test_every_playground_sample_runs():
    """The code readers copy creates the preview, without the page's own names."""
    from pathlib import Path

    import reflex as rx
    from reflex_docgen import generate_documentation
    from reflex_docgen.markdown import parse_document

    from agent_files._plugin import _component_from_frontmatter_ref
    from reflex_docs.playground import playground_code

    library = Path(__file__).parents[2] / "library"
    samples = {}
    for path in library.rglob("*.md"):
        meta = parse_document(path.read_text(encoding="utf-8")).frontmatter
        if meta is None:
            continue
        preview_meta = meta
        if path.name.endswith("-ll.md"):
            # A low-level page shows the previews that its main page defines.
            main = path.with_name(path.name.removesuffix("-ll.md") + ".md")
            preview_meta = parse_document(main.read_text(encoding="utf-8")).frontmatter
        previews = {
            preview.name: preview.source
            for preview in (preview_meta.component_previews if preview_meta else ())
        }
        for name in meta.components:
            component = _component_from_frontmatter_ref(name)
            if isinstance(component, tuple):
                component = component[0]
            samples[path.name, name] = playground_code(
                name,
                component,
                generate_documentation(component).props,
                previews.get(component.__name__, ""),
            )
    for sample in filter(None, samples.values()):
        assert isinstance(eval(sample, {"rx": rx}), rx.Component), sample
    assert samples["code.md", "rx.code"].startswith('rx.code(\n    "Preview",\n')


def test_a_stack_opens_in_its_own_direction():
    """A preview starts from the component's default, not from the first option."""
    import reflex as rx
    from reflex_docgen import generate_documentation

    from reflex_docs.playground import playground_props

    assert [
        playground_props(stack, generate_documentation(stack).props)[
            "direction"
        ].opening
        for stack in (type(rx.vstack()), type(rx.hstack()))
    ] == ["column", "row"]
