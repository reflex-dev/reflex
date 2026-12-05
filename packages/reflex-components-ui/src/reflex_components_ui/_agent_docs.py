"""The docs of rx.ui written for coding agents: an index and a page per component.

They are rendered from :mod:`reflex_components_ui._reference`, so they cover
every component of the registry, and ship in the package under ``docs/``:
``docs/llms.txt`` is the index, ``docs/components/<name>.md`` a component.
The examples come from the rx.ui pages of the component library, the
``*-ui.md`` files under ``docs/library`` in the Reflex repository.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from reflex_base import breakpoints

from reflex_components_ui._reference import (
    ACCENT_COLORS,
    ComponentReference,
    EventReference,
    PartReference,
    references,
)
from reflex_components_ui._ui_sdk_primitives import SDK_PRIMITIVES
from reflex_components_ui.agents import DOCS_DIR
from reflex_components_ui.constants import UI_SDK_VERSION
from reflex_components_ui.style.lower import PROP_BREAKPOINTS

# The site the human docs are published on.
SITE = "https://reflex.dev"

_SITE_LINK = re.compile(r"\]\(/")
_DEMO = re.compile(r"^```python demo(?: exec)?\n(.*?)^```", re.MULTILINE | re.DOTALL)
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class LibraryPage:
    """An rx.ui page of the component library.

    Attributes:
        url: Where it is published.
        components: The names it documents, as its front matter lists them.
        demos: The code of each demo on it, in order.
    """

    url: str
    components: tuple[str, ...]
    demos: tuple[str, ...]


def library_pages(library: Path) -> list[LibraryPage]:
    """Read the rx.ui pages of the component library.

    Args:
        library: The ``docs/library`` directory of the Reflex repository.

    Returns:
        Each ``*-ui.md`` page, sorted by path.
    """
    pages = []
    for path in sorted(library.glob("**/*-ui.md")):
        text = path.read_text(encoding="utf-8")
        front = _FRONT_MATTER.match(text)
        components = (
            tuple(
                line.strip().removeprefix("- ").strip()
                for line in front[1].splitlines()
                if line.strip().startswith("- ")
            )
            if front
            else ()
        )
        route = path.relative_to(library).with_suffix("").as_posix()
        pages.append(
            LibraryPage(
                url=f"{SITE}/docs/library/{route.removesuffix('-ui')}/ui/",
                components=components,
                demos=tuple(match[1].rstrip() for match in _DEMO.finditer(text)),
            )
        )
    return pages


def _names(component: ComponentReference) -> list[str]:
    """List every name an app creates a component or its parts by.

    Args:
        component: The component.

    Returns:
        The names, such as ``rx.ui.select`` and ``rx.ui.select.item``.
    """
    names = [f"rx.ui.{name}" for name in (component.name, *component.aliases)]
    for part in component.parts:
        names.extend((part.name, *part.aliases))
    return names


def _page_of(
    component: ComponentReference, pages: Sequence[LibraryPage]
) -> LibraryPage | None:
    """Find the library page that documents a component.

    Args:
        component: The component.
        pages: The library pages.

    Returns:
        The page, or None when none lists it.
    """
    names = set(_names(component))
    return next((page for page in pages if names.intersection(page.components)), None)


def _example(component: ComponentReference, page: LibraryPage | None) -> str | None:
    """Choose the example of a component: the first demo of its page that uses it.

    Args:
        component: The component.
        page: Its library page.

    Returns:
        The code, or None when no demo of its page uses it.
    """
    if page is None:
        return None
    uses = re.compile(
        "|".join(
            re.escape(name) + r"[.(]"
            for name in (
                f"rx.ui.{component.name}",
                *(f"rx.ui.{alias}" for alias in component.aliases),
            )
        )
    )
    return next((demo for demo in page.demos if uses.search(demo)), None)


def _code(text: str) -> str:
    """Quote a name or a type as inline code.

    Args:
        text: The name or type.

    Returns:
        The code span, wide enough for any backticks in it.
    """
    return f"`` {text} ``" if "`" in text else f"`{text}`"


def _text(text: str) -> str:
    """Make a description read outside the docs site: its links absolute.

    Args:
        text: The description.

    Returns:
        The text, each link to a page of the site written with the site.
    """
    return _SITE_LINK.sub(f"]({SITE}/", text)


def _cell(text: str) -> str:
    """Escape text for a cell of a Markdown table.

    Args:
        text: The text.

    Returns:
        The text, its pipes escaped and its links absolute.
    """
    return _text(text).replace("|", "\\|") or " "


def _payload(event: EventReference) -> str:
    """Describe what a handler of an event receives.

    Args:
        event: The event.

    Returns:
        The types of its arguments, or that it receives none.
    """
    if not event.payload:
        return "nothing"
    return ", ".join(_code(argument) for argument in event.payload)


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    """Write a Markdown table.

    Args:
        header: The heading of each column.
        rows: The cells of each row.

    Returns:
        The lines of the table.
    """
    return [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
        *("| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows),
    ]


def _main_part(component: ComponentReference) -> PartReference | None:
    """Find the part that describes a component best: its root, else the first.

    Args:
        component: The component.

    Returns:
        The part, or None for a component without parts.
    """
    root = f"rx.ui.{component.name}.root"
    return next(
        (part for part in component.parts if part.name == root),
        component.parts[0] if component.parts else None,
    )


def description(component: ComponentReference) -> str:
    """Describe a component in a sentence.

    Args:
        component: The component.

    Returns:
        The description of its root, else of its first part.
    """
    main = _main_part(component)
    return (
        main.description
        if main is not None and main.description
        else component.description
    )


def _landings(part: PartReference) -> str:
    """Say where the attributes an app passes to a part end up.

    Args:
        part: The part.

    Returns:
        A sentence for each group of attributes.
    """
    sentences = []
    for landing in part.landings:
        names = ", ".join(_code(name) for name in landing.attributes)
        if landing.outcome == "reaches":
            sentences.append(f"{names} → {', '.join(landing.elements)}.")
        elif landing.outcome == "dropped":
            sentences.append(f"{names} → dropped: no element of the page gets them.")
        else:
            sentences.append(f"{names} → refused: passing them is an error.")
    return " ".join(sentences)


def _part_section(part: PartReference) -> list[str]:
    """Write the API reference of a part.

    Args:
        part: The part.

    Returns:
        The lines of its section.
    """
    lines = [f"### {part.name}", ""]
    if part.description:
        lines += [_text(part.description), ""]
    facts = [f"- Renders: {part.element}."]
    if part.aliases:
        facts.append(
            f"- Also created by {', '.join(_code(alias) for alias in part.aliases)}."
        )
    if part.parents:
        facts.append(f"- Goes inside: {', '.join(_code(p) for p in part.parents)}.")
    if part.landings:
        facts.append(f"- Attributes: {_landings(part)}")
    extras = []
    if part.as_child:
        extras.append("`as_child`")
    if part.html_attributes:
        extras.append("the global HTML attributes (`title`, `tab_index`, `role`, ...)")
    if part.dom_events:
        extras.append("the DOM events (`on_click`, `on_focus`, `on_blur`, ...)")
    if extras:
        facts.append(f"- Also takes {', '.join(extras)}.")
    lines += [*facts, ""]
    if part.props:
        lines += [
            *_table(
                ("Prop", "Type", "Description"),
                (
                    (_code(prop.name), _code(prop.type), prop.description)
                    for prop in part.props
                ),
            ),
            "",
        ]
    if part.events:
        lines += [
            *_table(
                ("Event", "Handler receives", "Fires"),
                (
                    (_code(event.name), _payload(event), event.description)
                    for event in part.events
                ),
            ),
            "",
        ]
    styling = []
    if part.slot:
        styling.append(f'- Selector: `[data-slot="{part.slot}"]`')
    for attribute in part.state_attributes:
        values = (
            f" ({', '.join(_code(value) for value in attribute.values)})"
            if attribute.values
            else ""
        )
        text = f": {attribute.description}" if attribute.description else ""
        styling.append(f"- `{attribute.name}`{values}{text}")
    if part.styled_states:
        styling.append(
            "- rx.ui's own styles select it by "
            + ", ".join(_code(state) for state in part.styled_states)
            + "."
        )
    if styling:
        lines += ["Styling hooks:", "", *styling, ""]
    return lines


def events_markdown(parts: Iterable[PartReference]) -> str:
    """Write the events of several parts in one Markdown table.

    The agent page of a component and the rx.ui page of the human docs both
    list a component's events this way.

    Args:
        parts: The parts, in order.

    Returns:
        A sentence and the table, or an empty string when no part has an
        event.
    """
    rows: dict[tuple[str, str, str], list[str]] = {}
    for part in parts:
        for event in part.events:
            key = (event.name, _payload(event), event.description)
            rows.setdefault(key, []).append(_code(part.name))
    if not rows:
        return ""
    return "\n".join([
        (
            "A handler takes the arguments listed, or fewer: "
            "`def set_value(self, value: str)`."
        ),
        "",
        *_table(
            ("Event", "On", "Handler receives", "Fires"),
            (
                (_code(name), ", ".join(on), payload, text)
                for (name, payload, text), on in rows.items()
            ),
        ),
    ])


def component_page(component: ComponentReference, page: LibraryPage | None) -> str:
    """Write the agent page of a component.

    Args:
        component: The component.
        page: Its library page, for its example and its link.

    Returns:
        The Markdown of the page.
    """
    lines = [f"# rx.ui.{component.name}", ""]
    summary = description(component)
    if summary:
        lines += [summary, ""]
    if component.aliases:
        lines += [
            "Same component: "
            + ", ".join(_code(f"rx.ui.{alias}") for alias in component.aliases)
            + ".",
            "",
        ]
    if page is not None:
        lines += [f"Human docs, with live demos: {page.url}", ""]
    example = _example(component, page)
    if example is not None:
        lines += ["## Example", "", "```python", example, "```", ""]
    lines += [
        "## Parts",
        "",
        *_table(
            ("Call", "Renders", "Goes inside"),
            (
                (
                    _code(part.name),
                    part.element,
                    ", ".join(_code(parent) for parent in part.parents),
                )
                for part in component.parts
            ),
        ),
        "",
    ]
    events = events_markdown(component.parts)
    if events:
        lines += ["## Events", "", events, ""]
    lines += ["## API Reference", ""]
    for part in component.parts:
        lines += _part_section(part)
    return "\n".join(lines).rstrip() + "\n"


# The events that report a new value, which the index lists by component.
VALUE_EVENTS = ("on_change", "on_value_change", "on_checked_change")

INDEX_INTRO = """\
# rx.ui

> rx.ui is a set of Reflex components in Python. Each takes the props of the
> Radix-backed `rx` component of the same name, compiles its styles to static
> CSS at build time, and, where it has behaviour (menus, dialogs, selects,
> tabs...), renders the parts of UI SDK {ui_sdk_version} for keyboard, focus
> and ARIA.

This file is the context an agent needs to build with rx.ui. It is generated
from the components of the installed reflex-components-ui. Read the pages of
the components you use: each lists its parts, which element each renders and
where `aria_label`, `id`, `class_name`, `style`, `custom_attrs` and `on_click`
end up, every prop, every event with the arguments its handler receives, and
the attributes to style each state by.

The rx-ui skill adds how to build an interface, style it, name its controls
and test it: `python -m reflex_components_ui.agents install-skill` copies it
into `.claude/skills/rx-ui`.

## Setup

- Install `reflex[ui]` and add `rx.plugins.UIPlugin()` to `plugins` in
  `rxconfig.py`. Without it a compile stops.
- Call components as `rx.ui.<name>(...)`. A component with parts is a
  namespace: `rx.ui.select.root(...)`, `rx.ui.select.item(...)`; calling the
  namespace, `rx.ui.select([...])`, builds the common composition.
- Children are positional, props are keyword arguments in snake_case.
- **Icons are `rx.icon`.** `rx.icon("plus")` (Lucide) is the icon set of
  rx.ui: put it in any rx.ui component, as in
  `rx.ui.button(rx.icon("plus"), "Add")` or
  `rx.ui.icon_button(rx.icon("trash-2"), aria_label="Delete")`. Building with
  rx.ui does not mean avoiding every `rx.*`: `rx.icon`, `rx.cond`,
  `rx.foreach`, `rx.el` and `rx.State` are meant to be used with it. Never
  draw icons as hand-written SVG.

## Responsive values

A value per breakpoint, `rx.breakpoints(initial=..., sm=..., md=...)`,
switches at different widths depending on where it goes:

| Given to | `xs` | `sm` | `md` | `lg` | `xl` |
| --- | --- | --- | --- | --- | --- |
{breakpoint_rows}

So `md` is {prop_md} in a prop and {style_md} in a style. Use the prop
where the component has one, such as `columns` on `rx.ui.grid`, and don't
mix the two in one layout.

## Conventions

- **Events.** An event prop takes a handler of your `rx.State`. The handler
  gets the arguments the page lists under "Handler receives", or fewer. The
  event that reports a new value is named after the `rx` component each one
  mirrors, so the name differs between components:
{value_events}
- **Details of a change.** Where "Handler receives" ends in `ChangeDetails`,
  the handler may take it as a second argument,
  `def set_plan(self, value: str, details: rx.ui.ChangeDetails)`, or leave it
  out. It is a dict: `reason` says what asked for the change, such as
  `"item-press"`; `source` what it came from, `"agent"` for a step of the agent
  bridge that `rx.plugins.UIPlugin(agent=True)` turns on
  (https://reflex.dev/docs/rx-ui/agents/).
- **Controlled or not.** `default_value`/`default_checked`/`default_open` set
  the starting state; `value`/`checked`/`open` bound to a state var, with the
  matching event to update it, control it.
- **Attributes.** A part that renders no element drops the attributes and
  DOM events it is given, such as `aria_label`, `style` and `on_click`: pass
  them to the part that renders the control, such as the trigger. Each page
  says where each one lands. These render no element:
  {no_element}.
- **Styling.** Use `size`, `variant`, `color_scheme`, `radius` and
  `high_contrast` first. Then keyword styles or `style={{...}}` with the tokens
  of `rx.ui.tokens`. Select a state with a condition key, such as
  `"[data-open]"` or `":hover"`, on the part that has it.
- **A custom brand.** Set a brand color, fonts and look once, on the theme
  of the app: `rx.ui.Theme(accent_color="#0f62fe", background=(light, dark),
  fonts={{"body": ..., "heading": ..., "code": ...}}, radius="none",
  shadows="none")` in `UIPlugin(theme=...)`. The accent takes any CSS color,
  and every component and `rx.ui.tokens` value follows it
  (https://reflex.dev/docs/rx-ui/theming/#a-design-of-your-own).
- **Colors.** `AccentColor` in a type is one of {accents}.
  `rx.ui.tokens.accent` and `rx.ui.tokens.gray` are defined everywhere. A
  scale by name, `rx.ui.tokens.scale("ruby")` or `rx.color("ruby", 9)`, is
  defined only on a page where an rx.ui style uses it: a color given only to a
  chart or another non-rx.ui component stays undefined.
- **Names.** Name every control: a visible label, or `aria_label` on the part
  that renders the control.

## New components

For a component rx.ui doesn't ship, build it from UI SDK's primitives, in
Python, under UI SDK's own names, so UI SDK's docs apply
(https://reflex.dev/docs/rx-ui/primitives/). Never write keyboard, focus,
drag or ARIA logic UI SDK already has. Try these in order: reuse a primitive,
else define one, and keep JavaScript of your own for logic that reads better
there. A complete knob on UI SDK's slider, with its focus ring, drag and
wheel, is in the rx-ui skill's `references/new-components.md`.

- **Reuse a primitive** of UI SDK's own components with parts of your own:
  `knob = rx.ui.primitives.slider.create_parts(root="div", control="div",
  track="div", thumb="div", thumb_input="input")`, then
  `knob.root(knob.control(...), value=..., on_value_change=...)`. The root
  takes the primitive's options; each part the props of its slot. A
  primitive with no root slot (dialog, menu, popover, tooltip...) takes no
  `root=`: its `parts.root(...)` renders no element and takes the options.
  An "action" option, such as a menu's `on_action`, gets the value alone. The
  primitives: {primitives}.
- **Define a primitive** as `definePrimitive` does:
  `rx.ui.define_primitive("star-rating", options={{...}}, state=...,
  api=..., slots={{"root": rx.ui.slot(...), "star": rx.ui.slot(...)}})`.
  Each function is Python run once at compile time with `rx.ui.js`: attributes
  read in camel case, `js.const`, `js.do`, `js.if_`, `js.cond`; UI SDK's
  behaviours are `rx.ui.core.create_change`, `rx.ui.core.create_roving_focus`...
- **JavaScript of your own**: `rx.ui.js.module("js/knob.js")`, relative to
  the Python file, links the module and the scripts of its directory; a
  React component it exports is an `rx.ui.SDKComponent` whose `library` is
  its `.specifier`; its other exports go
  where a value does: `format=knob_js.gain_text`, `api=knob_js.knob_api`.
- **A part's child can be a function of its slot's state**, as in React:
  `knob.track(lambda state: rx.ui.box(rotate=...))`. Parts take styles,
  `slots` by their `data-slot` (`<name>-<slot>`), state binding and
  `rx.ui.ChangeDetails`, as every rx.ui component.

## Components

"""


def _with_pixels(width: str) -> str:
    """Write a width in em with the pixels it is at the default font size.

    Args:
        width: The width, such as ``"62em"`` or ``"768px"``.

    Returns:
        The width, such as ``62em (992px)``, or as it is when not in em.
    """
    if not width.endswith("em") or width.endswith("rem"):
        return width
    pixels = float(width.removesuffix("em")) * 16
    return f"{width} ({pixels:g}px)"


def index(components: Sequence[ComponentReference]) -> str:
    """Write the index of the agent docs.

    Args:
        components: Every component.

    Returns:
        The text of ``llms.txt``.
    """
    value_events: dict[str, list[str]] = {}
    no_element = [
        _code(part.name)
        for component in components
        for part in component.parts
        if not part.renders_element
    ]
    for component in components:
        named = dict.fromkeys(
            event.name
            for part in component.parts
            for event in part.events
            if event.name in VALUE_EVENTS
        )
        for event in named:
            value_events.setdefault(event, []).append(_code(f"rx.ui.{component.name}"))
    prop_widths = [
        value.removeprefix("@media (min-width: ").removesuffix(")")
        for value in PROP_BREAKPOINTS.values()
    ]
    style_widths = [_with_pixels(width) for width in breakpoints.breakpoints_values]
    intro = INDEX_INTRO.format(
        accents=", ".join(f'"{color}"' for color in ACCENT_COLORS),
        value_events="\n".join(
            f"  - `{event}`: {', '.join(value_events[event])}."
            for event in VALUE_EVENTS
            if event in value_events
        ),
        no_element=", ".join(no_element),
        ui_sdk_version=UI_SDK_VERSION,
        primitives=", ".join(_code(name) for name in SDK_PRIMITIVES),
        breakpoint_rows="\n".join([
            "| A prop: `size`, `spacing`, `columns`, `direction`... | "
            + " | ".join(prop_widths)
            + " |",
            "| A style: a keyword style or a key of `style` | "
            + " | ".join(style_widths)
            + " |",
        ]),
        prop_md=prop_widths[2],
        style_md=style_widths[2],
    )
    lines = []
    for component in components:
        parts = [part.name for part in component.parts]
        names = ", ".join(_code(name) for name in parts[:1])
        more = len(parts) - 1
        suffix = f" and {more} part{'s' * (more != 1)}" if more > 0 else ""
        lines.append(
            f"- [rx.ui.{component.name}](./components/{component.name}.md): "
            f"{description(component)} {names}{suffix}."
        )
    return intro + "\n".join(lines) + "\n"


def render(library: Path) -> dict[str, str]:
    """Render the agent docs of every component of the registry.

    Args:
        library: The ``docs/library`` directory, for the examples and links.

    Returns:
        The text of each file, by its path under the docs directory.

    Raises:
        FileNotFoundError: If the directory holds no rx.ui page.
    """
    pages = library_pages(library)
    if not pages:
        msg = f"No rx.ui page (*-ui.md) under {library}: is it docs/library?"
        raise FileNotFoundError(msg)
    components = references()
    files = {"llms.txt": index(components)}
    for component in components:
        files[f"components/{component.name}.md"] = component_page(
            component, _page_of(component, pages)
        )
    return files


def stale(files: Mapping[str, str], directory: Path | None = None) -> list[str]:
    """Find the files on disk that differ from what is rendered.

    Args:
        files: The rendered files, by path.
        directory: Where the docs are, ``DOCS_DIR`` when left out.

    Returns:
        The paths that differ, are missing, or are on disk but not rendered.
    """
    directory = DOCS_DIR if directory is None else directory
    on_disk = {
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    }
    differ = [
        path
        for path, text in files.items()
        if not (directory / path).is_file()
        or (directory / path).read_text(encoding="utf-8") != text
    ]
    return sorted([*differ, *(on_disk - set(files))])


def write(files: Mapping[str, str], directory: Path | None = None) -> None:
    """Write the docs, removing any file no longer rendered.

    Args:
        files: The rendered files, by path.
        directory: Where the docs go, ``DOCS_DIR`` when left out.
    """
    directory = DOCS_DIR if directory is None else directory
    if directory.is_dir():
        for path in directory.rglob("*"):
            if path.is_file() and path.relative_to(directory).as_posix() not in files:
                path.unlink()
    for path, text in files.items():
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
