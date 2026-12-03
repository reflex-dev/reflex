"""The rx.ui pages of the component library and the differences they list."""

import importlib
from pathlib import Path
from typing import Literal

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


@pytest.fixture
def allowlist(tmp_path) -> Path:
    path = tmp_path / "allowlist.toml"
    path.write_text(ALLOWLIST_TEXT, encoding="utf-8")
    return path


def test_differences_of_a_page_cover_its_namespaces(allowlist):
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
    """A difference the harness records reaches a page that documents it."""
    from reflex_docs.pages.docs import ui_library_pages

    documented = {
        name.removeprefix("rx.ui.")
        for _, _, components in ui_library_pages.values()
        for _, name in components
    }
    components = set(differences_by_component()) - {EVERY_COMPONENT}
    assert {
        component
        for component in components
        if not any(
            name == component or name.startswith(component + ".") for name in documented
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

    from reflex_docs.pages.docs import ui_library_pages

    documented = {
        name.removeprefix("rx.ui.").split(".")[0]
        for _, _, components in ui_library_pages.values()
        for _, name in components
    }
    assert set(UI_ALIASES.values()) <= documented
    # Not components: the theme of the plugin and the design tokens, which the
    # theming guide documents, the options of the agent bridge and the
    # details of a change, which the agents guide documents, and the options
    # a list loads, which a page of its own documents.
    assert set(reflex_components_ui.__all__) - documented - set(UI_ALIASES) == {
        "Agent",
        "ChangeDetails",
        "Theme",
        "async_options",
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

    from reflex_docs.pages.docs import ui_library_pages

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

    from reflex_docs.pages.docs import ui_library_pages

    unresolved = [
        name
        for _, _, components in ui_library_pages.values()
        for component, name in components
        if not name.startswith("rx.ui.") or not issubclass(component, UIComponent)
    ]
    assert unresolved == []


def test_library_variant_path():
    assert library_variant_path("/docs/library/forms/button.md", "-ui") == (
        "/docs/library/forms/button-ui.md"
    )


def test_rx_ui_page_titles_name_the_component():
    assert component_title_name(["rx.ui.button", "rx.ui.icon_button"]) == "rx.ui.button"
    assert component_title_name(["rx.ui.dialog.root", "rx.ui.dialog.content"]) == (
        "rx.ui.dialog"
    )


def test_rx_ui_breadcrumbs(monkeypatch):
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
    from reflex_docs.pages.docs import library_variant_suffix

    assert library_variant_suffix(doc) == expected


def _cell_texts(component) -> list[list[str]]:
    """Collect the text of each cell of each body row of a rendered table."""
    rows = []

    def texts(node) -> list[str]:
        if (contents := getattr(node, "contents", None)) is not None:
            return [contents._var_value]
        return [text for child in node.children for text in texts(child)]

    def walk(node):
        if getattr(node, "tag", None) == "tbody":
            rows.extend(
                ["".join(texts(cell)) for cell in row.children] for row in node.children
            )
            return
        for child in getattr(node, "children", ()):
            walk(child)

    walk(component)
    return rows


def test_compact_props_table_lists_props_without_triggers():
    import reflex as rx
    from reflex_docgen import PropDocumentation

    from reflex_docs.pages.docs.component import compact_props_table

    props = [
        PropDocumentation(
            name="size",
            type=rx.Var[Literal["1", "2"]],
            description="Button size.",
            default_value='"2"',
        ),
        PropDocumentation(
            name="on_click", type=rx.Var[str], description=None, default_value=None
        ),
        PropDocumentation(
            name="loading", type=rx.Var[bool], description=None, default_value=None
        ),
    ]
    assert _cell_texts(compact_props_table(props)) == [
        ["size", 'Literal["1", "2"]', 'Button size. Defaults to "2".'],
        ["loading", "bool", ""],
    ]


def test_ui_api_reference_lists_each_component_in_the_toc():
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

    from reflex_docs.pages.docs import all_docs, ui_library_pages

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
