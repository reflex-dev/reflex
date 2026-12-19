"""The intended differences between rx.ui and Radix, read from the parity allowlist.

The parity harness fails when a difference it finds is not listed in
``allowlist.toml``, and when a listed one no longer happens, so a page that
renders the file cannot describe a difference that is gone.
"""

import tomllib
from collections import defaultdict
from functools import cache
from pathlib import Path

ALLOWLIST = (
    Path(__file__).resolve().parents[5]
    / "packages"
    / "reflex-components-ui"
    / "parity"
    / "allowlist.toml"
)

# The allowlist's name for a difference every component shares.
EVERY_COMPONENT = "*"

# The harness's names of components that a page documents under another name.
DOCUMENTED_AS = {"text_field": "input"}


def _engines(entry: dict) -> str:
    """Name the browser engines an entry is limited to.

    Args:
        entry: An allowlist entry.

    Returns:
        ``" in chromium, webkit"``, or nothing when it holds in every engine.
    """
    engines = entry.get("engines")
    return f" in {', '.join(engines)}" if engines else ""


def _codes(names: list[str]) -> str:
    """Join names as inline code.

    Args:
        names: Props, event triggers or CSS properties.

    Returns:
        The names separated by commas, each in backticks unless it is a
        description such as "length without a unit".
    """
    return ", ".join(name if " " in name else f"`{name}`" for name in names)


def _api_item(entry: dict) -> str:
    """Describe a prop, type, event or style keyword that differs.

    Args:
        entry: An ``[[api]]`` entry.

    Returns:
        The list item's text.
    """
    kind = {"prop": "Props", "type": "Prop types", "event": "Events"}.get(
        entry["kind"], "Style keywords"
    )
    return f"**{kind}** {_codes(entry['names'])}: {entry['reason']}"


def _contract_item(entry: dict) -> str:
    """Describe a step of a behaviour contract one system does not pass.

    Args:
        entry: A ``[[contract]]`` entry.

    Returns:
        The list item's text.
    """
    system = entry.get("system", "rx.ui")
    return (
        f"**Behaviour**, *{entry['step']}*: `{system}` does not{_engines(entry)}. "
        f"{entry['reason']}"
    )


def _look_item(entry: dict) -> str:
    """Describe pixels, computed style or accessibility that differ.

    Args:
        entry: A ``[[look]]`` entry.

    Returns:
        The list item's text.
    """
    check = {
        "pixels": "Pixels",
        "style": "Computed style",
        "a11y": "Accessibility tree",
    }
    what = _codes(entry["properties"]) if entry.get("properties") else ""
    if not what and entry.get("cells"):
        what = f"cells `{entry['cells']}`"
    detail = f" ({what}{_engines(entry)})" if what or entry.get("engines") else ""
    return f"**{check[entry['check']]}**{detail}: {entry['reason']}"


@cache
def differences_by_component(path: Path = ALLOWLIST) -> dict[str, tuple[str, ...]]:
    """Read the allowlist as one markdown list item per difference.

    Args:
        path: The allowlist file.

    Returns:
        The items of each component, by its name in the allowlist: ``"text"``,
        ``"text.span"``, or ``"*"`` for every component. A component a page
        documents under another name is filed under that name.
    """
    document = tomllib.loads(path.read_text(encoding="utf-8"))
    items: defaultdict[str, list[str]] = defaultdict(list)
    for table, render in (
        ("api", _api_item),
        ("contract", _contract_item),
        ("look", _look_item),
    ):
        for entry in document.get(table, ()):
            component = entry["component"]
            items[DOCUMENTED_AS.get(component, component)].append(render(entry))
    return {component: tuple(lines) for component, lines in items.items()}


def differences_markdown(components: list[str], path: Path = ALLOWLIST) -> str:
    """List the differences of the components a page documents.

    Args:
        components: Their names, as the frontmatter lists them: ``rx.ui.dialog.root``.
        path: The allowlist file.

    Returns:
        A markdown list, empty when none of them differs.
    """
    names = {name.removeprefix("rx.ui.") for name in components}
    by_component = differences_by_component(path)
    return "\n".join(
        f"- {item}"
        for component, items in sorted(by_component.items())
        if component != EVERY_COMPONENT
        and any(name == component or name.startswith(component + ".") for name in names)
        for item in items
    )


def shared_differences_markdown(path: Path = ALLOWLIST) -> str:
    """List the differences every rx.ui component shares.

    Args:
        path: The allowlist file.

    Returns:
        A markdown list.
    """
    return "\n".join(
        f"- {item}" for item in differences_by_component(path).get(EVERY_COMPONENT, ())
    )
