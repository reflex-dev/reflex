"""The rx.ui pages of the component library and the differences they list."""

import importlib
from pathlib import Path

import pytest

from reflex_docs.pages.docs.component import library_variant_path
from reflex_docs.pages.docs.metadata import component_title_name
from reflex_docs.pages.docs.ui_differences import (
    EVERY_COMPONENT,
    differences_by_component,
    differences_markdown,
    shared_differences_markdown,
)
from reflex_docs.templates.docpage.sidebar.sidebar import normalize_url

ALLOWLIST_TEXT = """
[[api]]
component = "*"
kind = "style"
names = ["p", "m"]
reason = "Shared."

[[api]]
component = "*"
kind = "style"
names = ["length without a unit"]
reason = "Units."

[[api]]
component = "text"
kind = "prop"
names = ["form", "html_for"]
reason = "Labels."

[[api]]
component = "text.span"
kind = "event"
names = ["on_click"]
reason = "Span."

[[contract]]
component = "select"
step = "opens with Enter"
reason = "Native."

[[contract]]
component = "select"
step = "the list is in the server render"
system = "rx"
engines = ["webkit"]
reason = "Portal."

[[look]]
component = "checkbox_cards"
check = "style"
properties = ["outline-color"]
engines = ["firefox"]
reason = "Focus ring."

[[look]]
component = "avatar"
check = "pixels"
cells = "size-*@800"
reason = "Letters."

[[contract]]
component = "text_field"
step = "focuses from a slot"
reason = "Caret."
"""


def resolved_ui_pages() -> dict[str, tuple[str, str, list]]:
    """Resolve the components of every rx.ui page, as evaluating the pages does.

    Returns:
        The route, the display title and the documented components of each
        rx.ui page, by its doc's filename-based key.
    """
    from reflex_docs.pages.docs import ui_library_pages

    return {
        key: (route, title, components.load())
        for key, (route, title, components) in ui_library_pages.items()
    }


@pytest.fixture
def allowlist(tmp_path) -> Path:
    """Write an allowlist of the parity harness to a temporary file.

    Args:
        tmp_path: The pytest temporary directory.

    Returns:
        The path of the allowlist.
    """
    path = tmp_path / "allowlist.toml"
    path.write_text(ALLOWLIST_TEXT, encoding="utf-8")
    return path


def test_differences_of_a_page_cover_its_namespaces(allowlist):
    """A page lists the differences of every namespace of its components.

    Args:
        allowlist: The path of the allowlist.
    """
    assert differences_markdown(["rx.ui.text", "rx.ui.text.span"], allowlist) == (
        "- **Props** `form`, `html_for`: Labels.\n- **Events** `on_click`: Span."
    )
    assert differences_markdown(
        ["rx.ui.select.root", "rx.ui.select.item"], allowlist
    ) == (
        "- **Behaviour**, *opens with Enter*: `rx.ui` does not. Native.\n"
        "- **Behaviour**, *the list is in the server render*: `rx` does not in "
        "webkit. Portal."
    )
    assert differences_markdown(["rx.ui.avatar"], allowlist) == (
        "- **Pixels** (cells `size-*@800`): Letters."
    )


def test_differences_of_a_component_reach_the_page_of_its_other_name(allowlist):
    """The harness's ``text_field`` is documented on the page of ``rx.ui.input``."""
    assert differences_markdown(["rx.ui.input", "rx.ui.input.slot"], allowlist) == (
        "- **Behaviour**, *focuses from a slot*: `rx.ui` does not. Caret."
    )


def test_differences_do_not_match_a_longer_name(allowlist):
    """``checkbox`` is not ``checkbox_cards``, and the shared entry is listed apart."""
    assert differences_markdown(["rx.ui.checkbox"], allowlist) == ""
    assert differences_markdown(["rx.ui.checkbox_cards.root"], allowlist) == (
        "- **Computed style** (`outline-color` in firefox): Focus ring."
    )
    assert shared_differences_markdown(allowlist) == (
        "- **Style keywords** `p`, `m`: Shared.\n"
        "- **Style keywords** length without a unit: Units."
    )


def test_every_allowlisted_component_has_an_rx_ui_page():
    """A difference the harness records reaches a page that documents it.

    A difference of another name of a component, such as ``radio.root``, is
    on the page of the name the page uses, ``radio_group.root``.
    """
    ui_library_pages = resolved_ui_pages()

    documented = {
        name.removeprefix("rx.ui.")
        for _, _, components in ui_library_pages.values()
        for _, name in components
    }
    components = set(differences_by_component()) - {EVERY_COMPONENT}

    def page_name(component: str) -> str:
        """Name a component as its page does.

        Args:
            component: The name of the component in the allowlist.

        Returns:
            The name, with the first part another name stands for.
        """
        first, dot, rest = component.partition(".")
        return UI_ALIASES.get(first, first) + dot + rest

    assert {
        component
        for component in components
        if not any(
            name == page_name(component) or name.startswith(page_name(component) + ".")
            for name in documented
        )
    } == set()


# Names of rx.ui that are another name of a documented component, and the
# page's name for it, which the page's lead says.
UI_ALIASES = {
    "divider": "separator",
    "list_item": "list",
    "menu": "dropdown_menu",
    "ordered_list": "list",
    "radio": "radio_group",
    "text_field": "input",
    "unordered_list": "list",
}


def test_every_rx_ui_component_has_a_page():
    """Each name of the rx.ui namespace is documented on a library page."""
    import reflex_components_ui

    ui_library_pages = resolved_ui_pages()

    documented = {
        name.removeprefix("rx.ui.").split(".")[0]
        for _, _, components in ui_library_pages.values()
        for _, name in components
    }
    assert set(UI_ALIASES.values()) <= documented
    # Not components: the theme of the plugin and the design tokens, which the
    # theming guide documents, the options of the agent bridge and the
    # details of a change, which the agents guide documents, the base of a
    # wrapped part of UI SDK, which its guide documents, the options a list
    # loads, which a page of its own documents, the color helpers, which the
    # color picker's page documents, and what primitives are built with,
    # which the primitives guide documents.
    assert set(reflex_components_ui.__all__) - documented - set(UI_ALIASES) == {
        "Agent",
        "ChangeDetails",
        "Primitive",
        "SDKComponent",
        "Theme",
        "async_options",
        "color",
        "core",
        "define_primitive",
        "js",
        "primitives",
        "slot",
        "tokens",
    }


def test_date_and_time_components_are_their_own_library_pages():
    """The date and time components of rx.ui alone each have the library page of their name."""
    from reflex_components_ui.components.date_input import (
        DateInputRoot,
        DateInputSegment,
    )
    from reflex_components_ui.components.time_input import (
        TimeInputRoot,
        TimeInputSegment,
    )

    ui_library_pages = resolved_ui_pages()

    assert (
        ui_library_pages["date_input"],
        ui_library_pages["time_input"],
        [
            (route, title, [name for _, name in components])
            for route, title, components in (
                ui_library_pages["calendar"],
                ui_library_pages["date_picker"],
            )
        ],
    ) == (
        (
            "/library/forms/date-input/",
            "Date Input",
            [
                (DateInputRoot, "rx.ui.date_input.root"),
                (DateInputSegment, "rx.ui.date_input.segment"),
            ],
        ),
        (
            "/library/forms/time-input/",
            "Time Input",
            [
                (TimeInputRoot, "rx.ui.time_input.root"),
                (TimeInputSegment, "rx.ui.time_input.segment"),
            ],
        ),
        [
            (
                "/library/forms/calendar/",
                "Calendar",
                [
                    "rx.ui.calendar.root",
                    "rx.ui.calendar.previous",
                    "rx.ui.calendar.heading",
                    "rx.ui.calendar.next",
                    "rx.ui.calendar.month_select",
                    "rx.ui.calendar.year_select",
                    "rx.ui.calendar.grid",
                    "rx.ui.calendar.weekdays",
                    "rx.ui.calendar.weekday",
                    "rx.ui.calendar.weeks",
                    "rx.ui.calendar.day",
                ],
            ),
            (
                "/library/forms/date-picker/",
                "Date Picker",
                [
                    "rx.ui.date_picker.root",
                    "rx.ui.date_picker.field",
                    "rx.ui.date_picker.input",
                    "rx.ui.date_picker.trigger",
                    "rx.ui.date_picker.clear",
                    "rx.ui.date_picker.hint",
                    "rx.ui.date_picker.content",
                    "rx.ui.date_picker.presets",
                    "rx.ui.date_picker.preset",
                ],
            ),
        ],
    )


def test_rx_ui_pages_resolve_their_components():
    """Every component an rx.ui page lists is an rx.ui component."""
    from reflex_components_ui.base import UIComponent

    ui_library_pages = resolved_ui_pages()

    unresolved = [
        name
        for _, _, components in ui_library_pages.values()
        for component, name in components
        if not name.startswith("rx.ui.") or not issubclass(component, UIComponent)
    ]
    assert unresolved == []


def test_library_variant_path():
    """A variant page's file is the main page's file with the variant's suffix."""
    assert library_variant_path("/docs/library/forms/button.md", "-ui") == (
        "/docs/library/forms/button-ui.md"
    )


def test_rx_ui_page_titles_name_the_component():
    """An rx.ui page is titled after its component's namespace."""
    assert component_title_name(["rx.ui.button", "rx.ui.icon_button"]) == "rx.ui.button"
    assert component_title_name(["rx.ui.dialog.root", "rx.ui.dialog.content"]) == (
        "rx.ui.dialog"
    )


def test_rx_ui_breadcrumbs(monkeypatch):
    """The breadcrumbs of an rx.ui page end with rx.ui.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    docpage_module = importlib.import_module("reflex_docs.templates.docpage.docpage")
    monkeypatch.setattr(
        docpage_module,
        "_REGISTERED_DOC_ROUTES",
        {"/library/", "/library/forms/button/", "/library/forms/button/ui/"},
        raising=False,
    )
    assert [
        label
        for label, _ in docpage_module._breadcrumb_items("/library/forms/button/ui/")
    ] == [
        "Components",
        "Forms",
        "Button",
        "rx.ui",
    ]
    assert [
        label for label, _ in docpage_module._breadcrumb_items("/rx-ui/styling/")
    ] == [
        "rx.ui",
        "Styling",
    ]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("/docs/library/forms/button/ui/", "/library/forms/button/"),
        ("/library/forms/select/low/", "/library/forms/select/"),
        ("/ui/overview/", "/ui/overview/"),
    ],
)
def test_variant_pages_select_their_sidebar_entry(url, expected):
    """A variant page selects the sidebar entry of its main page.

    Args:
        url: The page's URL.
        expected: The URL of the sidebar entry it selects.
    """
    assert normalize_url(url) == expected


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        ("docs/library/forms/button-ui.md", "-ui"),
        ("docs/library/forms/select-ll.md", "-ll"),
        ("docs/library/forms/button.md", None),
        # A package named like a variant is a changelog, not an rx.ui page.
        ("docs/changelog/reflex-components-ui.md", None),
    ],
)
def test_library_variant_suffix(doc, expected):
    """Only a library doc's variant page has a variant suffix.

    Args:
        doc: The doc's virtual path.
        expected: Its variant suffix, or None.
    """
    from reflex_docs.pages.docs import library_variant_suffix

    assert library_variant_suffix(doc) == expected


def _cell_texts(component) -> list[list[str]]:
    """Collect the text of each cell of each body row of a rendered table."""
    rows = []

    def texts(node) -> list[str]:
        """Collect the text below a node.

        Args:
            node: A rendered component.

        Returns:
            The literal text of each piece of text below it, in order.
        """
        if (contents := getattr(node, "contents", None)) is not None:
            return [contents._var_value]
        return [text for child in node.children for text in texts(child)]

    def walk(node):
        """Add the cell texts of each table body below a node to ``rows``.

        Args:
            node: A rendered component.
        """
        if getattr(node, "tag", None) == "tbody":
            rows.extend(
                ["".join(texts(cell)) for cell in row.children] for row in node.children
            )
            return
        for child in getattr(node, "children", ()):
            walk(child)

    walk(component)
    return rows


def test_ui_props_and_events_tables():
    """The props and events tables list each one in a row of plain text cells."""
    from reflex_components_ui._reference import EventReference, PropReference

    from reflex_docs.pages.docs.component import ui_events_table, ui_props_table

    assert _cell_texts(
        ui_props_table([
            PropReference(
                name="size", type='Responsive["1" | "2"]', description="Its size."
            ),
            PropReference(name="loading", type="bool", description=""),
        ])
    ) == [["size", 'Responsive["1" | "2"]', "Its size."], ["loading", "bool", ""]]
    assert _cell_texts(
        ui_events_table([
            EventReference(
                name="on_change", payload=("str",), description="Fires on a change."
            ),
            EventReference(name="on_open", payload=(), description="Fires on open."),
            EventReference(
                name="on_key_down",
                payload=("str", "KeyInputInfo"),
                description="Fires on a key.",
            ),
        ])
    ) == [
        ["on_change", "str", "Fires on a change."],
        ["on_open", "nothing", "Fires on open."],
        ["on_key_down", "str, KeyInputInfo", "Fires on a key."],
    ]


def test_ui_part_facts_say_where_attributes_land():
    """A part says what it renders, what it goes in, and where attributes land."""
    from reflex_components_ui._reference import part_references

    from reflex_docs.pages.docs.component import ui_part_facts

    assert ui_part_facts(part_references()["rx.ui.select.root"]) == (
        "- **Renders** no element: UI SDK's `Select` holds the state of its parts.\n"
        "- `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` "
        "reach no element: they are dropped."
    )
    assert ui_part_facts(part_references()["rx.ui.select.item"]) == (
        '- **Renders** UI SDK\'s `SelectItem` `[data-slot="select-item"]`.\n'
        "- **Goes inside** `rx.ui.select.group`, `rx.ui.select.content`.\n"
        "- `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` "
        'reach UI SDK\'s `SelectItem` `[data-slot="select-item"]`.'
    )


def test_ui_events_section_lists_the_events_of_the_page():
    """The events section is in the contents, and left out without events."""
    from reflex_components_ui._agent_docs import events_markdown
    from reflex_components_ui._reference import part_references

    from reflex_docs.docgen_pipeline import render_markdown
    from reflex_docs.pages.docs.component import ui_events_section
    from reflex_docs.templates.docpage import h2_comp

    section, toc = ui_events_section(["rx.ui.switch", "rx.ui.checkbox_group.root"])
    parts = part_references()
    assert toc == [(2, "Events")]
    assert [component.render() for component in section] == [
        h2_comp(text="Events").render(),
        render_markdown(
            events_markdown([parts["rx.ui.switch"], parts["rx.ui.checkbox_group.root"]])
        ).render(),
    ]
    assert ui_events_section(["rx.ui.box"]) == ([], [])


def test_ui_events_section_renders_the_table_of_the_agent_docs():
    """The events of a page are the table the agent docs list them in."""
    from reflex_components_ui._agent_docs import events_markdown
    from reflex_components_ui._reference import part_references

    parts = part_references()
    assert events_markdown([
        parts["rx.ui.switch"],
        parts["rx.ui.checkbox_group.root"],
    ]) == (
        "A handler takes the arguments listed, or fewer: "
        "`def set_value(self, value: str)`.\n"
        "\n"
        "| Event | On | Handler receives | Fires |\n"
        "| --- | --- | --- | --- |\n"
        "| `on_change` | `rx.ui.switch` | `bool`, `ChangeDetails` | "
        "Fired when the value of the switch changes |\n"
        "| `on_value_change` | `rx.ui.checkbox_group.root` | `list[str]`, "
        "`ChangeDetails` | "
        "Fired when the set of checked checkboxes changes. |"
    )


def test_every_name_an_rx_ui_page_lists_has_a_reference():
    """The API reference of each rx.ui page is rendered from the reference."""
    from reflex_components_ui._reference import part_references

    ui_library_pages = resolved_ui_pages()

    parts = part_references()
    assert [
        name
        for _, _, components in ui_library_pages.values()
        for _, name in components
        if name not in parts
    ] == []


def test_ui_api_reference_lists_each_component_in_the_toc():
    """The rx.ui API reference has a table of contents entry per component."""
    from reflex_components_ui.components.button import Button
    from reflex_components_ui.components.icon_button import IconButton

    from reflex_docs.pages.docs.component import ui_api_reference

    toc, section = ui_api_reference([
        (Button, "rx.ui.button"),
        (IconButton, "rx.ui.icon_button"),
    ])
    assert toc == [
        (2, "API Reference"),
        (3, "rx.ui.button"),
        (3, "rx.ui.icon_button"),
    ]
    assert len(section) == 2
    assert ui_api_reference([]) == ([], [])


def test_rx_ui_only_component_is_its_own_library_page():
    """A component of rx.ui alone is documented on the library page of its name."""
    from reflex_components_ui.components.collapsible import (
        CollapsiblePanel,
        CollapsibleRoot,
        CollapsibleTrigger,
    )

    from reflex_docs.pages.docs import all_docs

    ui_library_pages = resolved_ui_pages()

    assert ui_library_pages["collapsible"] == (
        "/library/disclosure/collapsible/",
        "Collapsible",
        [
            (CollapsibleRoot, "rx.ui.collapsible.root"),
            (CollapsibleTrigger, "rx.ui.collapsible.trigger"),
            (CollapsiblePanel, "rx.ui.collapsible.panel"),
        ],
    )
    assert {doc for doc in all_docs if "/collapsible" in doc} == {
        "docs/library/disclosure/collapsible.md"
    }


@pytest.mark.parametrize(
    ("actual_path", "expected"),
    [
        # A standalone rx.ui page is a main page, whose file alone says so.
        ("docs/library/disclosure/collapsible-ui.md", "rx.ui"),
        ("docs/library/forms/button-ui.md", "rx.ui"),
        ("docs/library/forms/button.md", "rx"),
        ("docs/library/forms/button-ll.md", "rx"),
    ],
)
def test_library_reference_documents_an_rx_ui_page_as_rx_ui(
    monkeypatch, actual_path, expected
):
    """Every rx.ui page lists its events and differences and the rx.ui reference.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        actual_path: The page's markdown file.
        expected: Which reference the page renders.
    """
    from reflex_docs.pages.docs import component

    calls = []

    def record(name, result):
        """Stand in for a section renderer, recording each call of it.

        Args:
            name: The name the calls are recorded under.
            result: What the renderer returns.

        Returns:
            The stand-in renderer.
        """

        def call(*args):
            """Record the arguments of a call.

            Args:
                *args: The arguments the page passes the renderer.

            Returns:
                The renderer's result.
            """
            calls.append((name, args))
            return result

        return call

    monkeypatch.setattr(component, "ui_events_section", record("events", ([], [])))
    monkeypatch.setattr(
        component, "ui_differences_section", record("differences", ([], []))
    )
    monkeypatch.setattr(component, "ui_api_reference", record("rx.ui", ([], [])))
    monkeypatch.setattr(component, "api_reference", record("rx", ([], [])))
    components = [(object, "rx.ui.collapsible.root")]

    component.library_reference(actual_path, components, {})

    names = ["rx.ui.collapsible.root"]
    assert calls == (
        [
            ("events", (names,)),
            ("differences", (names,)),
            ("rx.ui", (components,)),
        ]
        if expected == "rx.ui"
        else [("rx", (components, {}))]
    )
