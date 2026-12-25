"""Tests for the shared API reference layout."""

import re
from enum import Flag
from pathlib import Path

import pytest
import reflex as rx
from reflex.constants import LogLevel
from reflex_docgen import FieldDocumentation, generate_class_documentation
from reflex_docgen.markdown import parse_document
from reflex_site_shared.docs.markdown import (
    _spans_to_plaintext,
    iter_doc_demos,
    render_docgen_document,
)

from reflex_docs.component_reference import portable_default
from reflex_docs.pages.docs.api_reference_layout import (
    Parameter,
    ReferencePageTransformer,
    _highlight,
    field_row,
    generate_class_reference,
    group_members,
    method_details,
    permalink,
    render_reference,
    signature_parts,
    toggle,
)


def test_signature_splits_parameters_without_splitting_nested_types():
    """Commas inside type arguments and string defaults remain intact."""
    parameters, returns = signature_parts(
        "(values: dict[str, tuple[int, str]], callback: Callable[[int, str], None], "
        "*, label: str = 'one,two', **context: Any) -> None"
    )
    assert parameters == [
        Parameter("values", "dict[str, tuple[int, str]]"),
        Parameter("callback", "Callable[[int, str], None]"),
        Parameter("*"),
        Parameter("label", "str", "'one,two'"),
        Parameter("**context", "Any"),
    ]
    assert returns == "None"
    assert signature_parts("() -> set[str]") == ([], "set[str]")


def test_every_method_parameter_keeps_its_type_and_default():
    """Types left out of the short signature are listed below it."""
    for method in generate_class_documentation(rx.App).methods:
        rendered = str(rx.fragment(*method_details(rx.App, method)))
        for parameter in signature_parts(method.signature)[0]:
            for text in (parameter.name, parameter.type_display):
                assert text in rendered
            if parameter.default not in {None, "None"}:
                assert str(rx.el.code(parameter.default)) in rendered


@pytest.mark.parametrize(
    "cls", [rx.App, rx.Component, rx.ComponentState, rx.Config, rx.State, rx.Var]
)
def test_reference_navigation_has_matching_member_anchors(cls):
    """Methods are in the navigation, and every member can be linked directly."""
    toc, content = generate_class_reference(cls)
    rendered = str(content)
    doc = generate_class_documentation(cls)
    assert toc[0] == (1, cls.__name__)
    assert sorted(title for level, title in toc if level == 3) == sorted(
        method.name for method in doc.methods
    )
    for member in (*doc.class_fields, *doc.fields, *doc.methods):
        assert f'id:"{member.name.lower()}"' in rendered
        assert f'to:"#{member.name.lower()}"' in rendered


def test_long_member_lists_fold_without_dropping_members():
    """Rows past the first ones stay in the HTML inside a native disclosure."""
    _, content = generate_class_reference(rx.App)
    rendered = str(content)
    assert "Show 10 more fields" in rendered
    assert '"details"' in rendered


def test_default_is_hidden_only_when_it_is_none():
    """A None default says nothing beyond the optional type."""
    field = {"name": "a", "type": str, "type_display": "str", "description": "A."}
    assert "Default " not in str(field_row(FieldDocumentation(**field, default="None")))
    assert "Default " in str(field_row(FieldDocumentation(**field, default="False")))


def test_optional_parameters_show_a_none_default():
    """Only a missing default marks a parameter as required."""

    class Pages:
        def add(self, path: str, title: str | None = None) -> None:
            """Add a page.

            Args:
                path: The route.
                title: The title.
            """

    [method] = generate_class_documentation(Pages).methods
    parameters = method_details(Pages, method)[1]
    assert [
        re.findall(r'api-default".*?"code",\{\},"(\w+)"', str(row))
        for row in parameters.children[1:]
    ] == [[], ["None"]]


@pytest.mark.parametrize(
    "code",
    [
        'f"Hi {name!r:>{width}}"',
        'f"""a\n{f\'{b}\'}\nc"""',
        "'plain'",
    ],
)
def test_a_formatted_string_is_colored_whole(code):
    """An f-string looks like any other string, whatever it contains."""
    before, string, after = _highlight(f"x = {code}\ny", "python")
    assert (before, after) == ("x = ", "\ny")
    assert string.class_name == "api-code-string"
    assert string.children[0].contents._var_value == code


def test_event_members_become_rows_with_their_content():
    """Members are grouped in order, with only a long section list folded."""
    names = [f"on_{index}" for index in range(11)]
    source = "".join(f"### {name}\n\nFirst. Second.\n\n" for name in names)
    grouped = group_members(
        parse_document(f"## Events\n\n{source}## Next\n\nText.").blocks
    )
    assert [getattr(block, "name", None) for block in grouped] == [
        None,
        *["api-member"] * 8,
        "api-more",
        None,
        None,
    ]
    assert [block.args for block in grouped[1:4]] == [("open",), (), ()]
    rendered = str(render_reference(f"## Events\n\n{source}"))
    assert "Show 3 more events" in rendered
    for name in names:
        assert f'id:"{name}"' in rendered
    assert "Second." in rendered


@pytest.mark.parametrize("name", ["event_triggers", "special_events", "cli"])
def test_reference_markdown_keeps_every_heading_and_demo(name):
    """Grouping a page into rows drops neither its anchors nor its live demos."""
    path = Path(__file__).resolve().parents[2] / f"api-reference/{name}.md"
    document = parse_document(path.read_text())
    body, _ = render_docgen_document(
        # Its own document identity: other tests define this page's states too.
        f"reference-layout/{name}.md",
        path,
        transformer_cls=ReferencePageTransformer,
    )
    rendered = str(body)
    for heading in document.headings:
        assert f'"{_spans_to_plaintext(heading.children)}"' in rendered
    demos = list(iter_doc_demos(document.blocks))
    assert re.findall(r'"data-docs-demo":"(\d+)"', rendered) == [
        str(index) for index in range(len(demos))
    ]


def test_option_lists_become_rows():
    """A command option's flags, choices and default are shown apart."""
    rendered = str(
        render_reference("* `--env [dev|prod]`: The environment. Default: `dev`")
    )
    for text in ('"--env"', '"dev | prod"', '"The environment. "', '"Default "'):
        assert text in rendered


def test_method_details_preserve_parameter_and_return_documentation():
    """Keep source sections omitted by the old summary table."""
    methods = {
        method.name: method for method in generate_class_documentation(rx.App).methods
    }
    add_page = str(method_details(rx.App, methods["add_page"]))
    assert "Parameters" in add_page
    assert "The component to display at the page." in add_page
    assert "Raises" in add_page
    assert "RouteValueError" in add_page
    contexts = str(method_details(rx.App, methods["set_contexts"]))
    assert "Returns" in contexts
    assert (
        "A context manager that resets any contexts that were set on exit." in contexts
    )


def test_config_preserves_environment_variable_metadata():
    """Config rows retain their generated environment variable names."""
    _, component = generate_class_reference(rx.Config, env_var_prefix="REFLEX_")
    assert "REFLEX_FRONTEND_PORT" in str(component)


def test_methods_only_reference_has_no_empty_fields_section():
    """Do not add empty section headings when a class has only methods."""
    toc, _ = generate_class_reference(rx.Var)
    assert (2, "Fields") not in toc
    assert (2, "Methods") in toc


def test_environment_variables_use_shared_fields_and_member_navigation():
    """Environment references preserve names, defaults, and deep links."""
    from reflex_docs.pages.docs.env_vars import EnvVarDocs, env_vars_page

    fields = EnvVarDocs.get_documented_fields()
    (toc, _), page = env_vars_page()
    rendered = str(page)
    assert fields
    # Every section and variable has exactly one anchor.
    assert sorted(re.findall(r'id:"([^"]+)"', rendered)) == sorted([
        *(field.name.lower() for field in fields),
        *(title.lower().replace(" ", "-") for level, title in toc if level == 2),
    ])
    assert "Default " in rendered


def test_reference_samples_name_their_language():
    """Python samples after the opening one carry a title and a copy button."""
    body = render_reference(
        "## One\n\n```python\nx = 1\n```\n\n```bash\nreflex run\n```"
    )
    cards = [
        child
        for child in body.children
        if "api-code" in str(getattr(child, "class_name", ""))
    ]
    assert [re.findall(r'"(Python|Copy code)"', str(card)) for card in cards] == [
        ["Python", "Copy code"],
        [],
    ]


def test_defaults_do_not_describe_the_building_computer():
    """Absolute paths and object addresses differ on every computer."""
    assert portable_default(None) is None
    assert portable_default(Path("/home/me/reflex")) is None
    assert portable_default("PosixPath('/home/me/reflex')") is None
    assert portable_default("WindowsPath('C:/Users/me/reflex')") is None
    assert portable_default("<object object at 0x1>") is None
    assert portable_default(Path("uploaded_files")) == "uploaded_files"
    assert portable_default("/ping") == "/ping"
    assert portable_default(False) == "False"
    assert portable_default(LogLevel.DEFAULT) == "LogLevel.DEFAULT"
    assert portable_default("<LogLevel.DEFAULT: 'default'>") == "LogLevel.DEFAULT"
    combined = re.IGNORECASE | re.MULTILINE
    assert portable_default(combined) == "re.IGNORECASE|re.MULTILINE"
    access = Flag("Access", ["READ", "WRITE"])
    assert portable_default(access.READ | access.WRITE) == "Access.READ|WRITE"
    assert portable_default("<Access.READ|WRITE: 3>") == "Access.READ|WRITE"
    assert portable_default(access(0)) == "Access(0)"


def test_toggle_links_to_its_row_from_outside_its_summary():
    """A link inside the summary would be a control within a control."""
    summary, body = toggle("Row", rx.el.p("Details"), size="group").children
    assert "href" not in str(summary)
    assert [str(child) for child in body.children] == [
        str(permalink("Row", "row")),
        str(rx.el.p("Details")),
    ]


def test_toggle_heading_follows_the_requested_level():
    """A row names itself one level below the section it sits in."""
    headings = [toggle("Row", level=level).children[0].children[0] for level in (2, 3)]

    assert [heading.children[0].tag for heading in headings] == ["h2", "h3"]
