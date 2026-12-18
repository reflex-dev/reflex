"""Accessible, fragment-addressable disclosure groups for documentation pages."""

import json

import reflex as rx
import reflex_components_internal as ui
from reflex.vars.base import VarData

_Item = tuple[str, str, rx.Component]
_FOCUS = (
    "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
)


def _selection(
    items: tuple[_Item, ...], *, multiple: bool, heading_aliases: bool = True
) -> dict:
    """Keep local selection in sync with incoming links after hydration.

    Returns:
        Controlled Base UI props. The server renders a deterministic initial
        value and all panel contents, including those hidden by default.

    Raises:
        ValueError: If the group has no items or contains ambiguous anchors.
    """
    slugs = [slug for slug, _, _ in items]
    if not slugs or not all(slugs) or len(set(slugs)) != len(slugs):
        msg = "Provide at least one item with a unique, nonempty slug per item."
        raise ValueError(msg)

    # Preserve links to headings that became panels, including punctuation.
    aliases = (
        {title.lower().replace(" ", "-"): slug for slug, title, _ in items}
        if heading_aliases
        else {}
    )
    state = rx.client_state([] if multiple else slugs[0], prefix="docsDisclosure")
    select = "open => open.includes(id) ? open : [...open, id]" if multiple else "id"
    # React Router changes the hash without a native hashchange on client-side
    # navigation. Listen for both, including ordinary fragment links in prose.
    effect = f"""
useEffect(() => {{
  let frame;
  function reveal() {{
    cancelAnimationFrame(frame);
    let hash;
    try {{ hash = decodeURIComponent(window.location.hash.slice(1)); }}
    catch {{ return; }}
    if (!hash) return;
    const slugs = {json.dumps(slugs)};
    const alias = ({json.dumps(aliases)})[hash];
    const target = document.getElementById(hash) ?? (alias && document.getElementById(alias));
    if (!target) return;
    let id = target.id;
    for (let parent = target.parentElement; !slugs.includes(id) && parent; parent = parent.parentElement) {{
      id = parent.dataset.guidePanel;
    }}
    if (!slugs.includes(id)) return;
    {state.set!s}({select});
    // Wait until React has revealed any previously hidden ancestor panels.
    frame = requestAnimationFrame(() => {{
      frame = requestAnimationFrame(() =>
        target.scrollIntoView({{block: "start", inline: "nearest"}}));
    }});
  }}
  // A reader can close a panel and follow its link again without a hash change.
  function repeatLink(event) {{
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    const link = event.target.closest?.("a[href]:not([download])");
    if (!link?.hash || (link.target && link.target !== "_self")) return;
    if (link.href === window.location.href) reveal();
  }}
  reveal();
  document.addEventListener("click", repeatLink, true);
  window.addEventListener("hashchange", reveal);
  return () => {{
    cancelAnimationFrame(frame);
    document.removeEventListener("click", repeatLink, true);
    window.removeEventListener("hashchange", reveal);
  }};
}}, [docsDisclosureLocation.hash]);
"""
    return {
        "value": state.value._replace(
            merge_var_data=VarData(
                imports={
                    "react": ["useEffect"],
                    "react-router": [rx.ImportVar(tag="useLocation", install=False)],
                },
                hooks=["const docsDisclosureLocation = useLocation();", effect],
            ),
        ),
        "on_value_change": state.set,
    }


def tabs(*items: _Item, label: str, heading_aliases: bool = True) -> rx.Component:
    """Show one panel at a time, with arrow-key navigation and scrollable labels.

    Args:
        items: Triples of page-unique anchor slug, tab title and content.
        label: Accessible name of the tab list.
        heading_aliases: Preserve links to former Markdown headings.

    Returns:
        A tab group with its first panel initially selected.
    """
    return ui.tabs.root(
        ui.tabs.list(
            *(
                ui.tabs.tab(
                    title,
                    id=slug,
                    value=slug,
                    unstyled=True,
                    class_name=(
                        "min-h-11 shrink-0 cursor-pointer scroll-mt-28 border-b-2 "
                        "border-transparent py-2 text-sm font-medium whitespace-nowrap "
                        "text-muted-foreground hover:text-foreground "
                        "aria-selected:border-foreground aria-selected:text-foreground "
                        + _FOCUS
                    ),
                )
                for slug, title, _ in items
            ),
            aria_label=label,
            activate_on_focus=True,
            unstyled=True,
            class_name=(
                "flex min-w-0 gap-5 overflow-x-auto border-b border-border "
                "sm:gap-6 [scrollbar-width:thin]"
            ),
        ),
        *(
            ui.tabs.panel(
                content,
                value=slug,
                keep_mounted=True,
                custom_attrs={"data-guide-panel": slug},
                unstyled=True,
                class_name="min-w-0 pt-4 " + _FOCUS,
            )
            for slug, _, content in items
        ),
        unstyled=True,
        class_name="docs-tabs my-4 w-full min-w-0",
        **_selection(items, multiple=False, heading_aliases=heading_aliases),
    )


def accordion(*items: _Item) -> rx.Component:
    """Render independently expandable sections separated by thin rules.

    Args:
        items: Triples of page-unique anchor slug, section title and content.

    Returns:
        An accordion with its content available to in-page search.
    """
    return ui.accordion.root(
        *(
            ui.accordion.item(
                ui.accordion.header(
                    ui.accordion.trigger(
                        title,
                        rx.icon(
                            "chevron-down",
                            size=16,
                            aria_hidden=True,
                            class_name=(
                                "shrink-0 text-muted-foreground "
                                "group-aria-expanded:rotate-180"
                            ),
                        ),
                        id=slug,
                        unstyled=True,
                        class_name=(
                            "group flex w-full cursor-pointer scroll-mt-28 items-center "
                            "justify-between gap-4 py-3.5 text-left text-base "
                            "font-medium leading-6 text-foreground "
                            "hover:[&_svg]:text-foreground " + _FOCUS
                        ),
                    ),
                    unstyled=True,
                    class_name="m-0",
                ),
                ui.accordion.panel(
                    rx.el.div(content, class_name="min-w-0 pb-4"),
                    custom_attrs={"data-guide-panel": slug},
                    unstyled=True,
                ),
                value=slug,
                unstyled=True,
            )
            for slug, title, content in items
        ),
        multiple=True,
        hidden_until_found=True,
        keep_mounted=True,
        unstyled=True,
        class_name="docs-accordion my-4 w-full min-w-0 divide-y divide-border border-y border-border",
        **_selection(items, multiple=True),
    )
