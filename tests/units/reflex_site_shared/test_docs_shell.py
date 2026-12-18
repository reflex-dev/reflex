"""Tests for the shared documentation shell."""

from pathlib import Path
from typing import cast

import pytest
from reflex_base.components.component import BaseComponent
from reflex_components_core.base.bare import Bare
from reflex_components_core.el.elements.sectioning import H4
from reflex_components_internal.components.base.input import InputRoot
from reflex_components_internal.components.base.textarea import Textarea
from reflex_components_radix.themes.typography.link import Link
from reflex_site_shared.components import docs_shell
from reflex_site_shared.components.docs_shell import (
    DocsFeedbackState,
    _docs_external_page_footer_memo,
    docs_feedback_button,
    docs_feedback_button_toc,
    docs_left_sidebar,
    docs_page_footer,
    docs_right_sidebar,
    docs_sidebar_category,
    docs_sidebar_group,
    docs_sidebar_leaf,
    docs_sidebar_section,
)
from reflex_site_shared.docs.models import DocsLayoutConfig, DocsPage, NavigationItem
from reflex_site_shared.templates.docs import docs_layout

import reflex as rx
from reflex.istate.data import ReflexURL, RouterData


def test_sidebar_active_marker_aligns_with_section_guide() -> None:
    """Use the same guide alignment and row spacing as a nested Learn group."""
    rendered = str(docs_sidebar_leaf._definition.component)
    section = docs_sidebar_section("MCP", "/mcp/", rx.text("Overview"))
    group = docs_sidebar_group("Getting Started", rx.text("Installation"))
    section_rows = section.children[1]
    group_rows = group.children[0].children[1]

    for rows in (section_rows, group_rows):
        assert "left-[2.5rem]" in str(cast(rx.Component, rows.children[0]).class_name)
        assert "gap-1" in str(cast(rx.Component, rows).class_name)
    assert "-bottom-1 -top-1 left-0" in rendered


def test_sidebar_active_focus_ring_matches_indented_pill() -> None:
    """Keep the active highlight and focus ring aligned with the label (#7999).

    The pill must not carry classes matched by the Reference/Changelog
    guide-hiding selector.
    """
    rendered = docs_sidebar_leaf._definition.component.render()

    def find_pill(node, parents):
        """Find the active-highlight pill in a render dict.

        Args:
            node: The render-dict node to search from.
            parents: The ancestors of node, outermost first.

        Returns:
            The ancestor list of the pill node (excluding the pill itself),
            or None if no node carries the pill's exact className.
        """
        if not isinstance(node, dict):
            return None
        props = node.get("props") or []
        cls = next(
            (p for p in props if isinstance(p, str) and p.startswith("className:")),
            "",
        )
        if (
            cls
            == 'className:"absolute left-0 top-1/2 h-8 w-full -translate-y-1/2 rounded-lg bg-accent"'
        ):
            return parents
        for child in node.get("children", []):
            found = find_pill(child, [*parents, node])
            if found is not None:
                return found
        for key in ("true_value", "false_value"):
            branch = node.get(key)
            if isinstance(branch, dict):
                found = find_pill(branch, [*parents, node])
                if found is not None:
                    return found
        return None

    parents = find_pill(rendered, [])
    assert parents is not None, "active highlight pill not found"
    flex = next(n for n in reversed(parents) if n.get("name") == "RadixThemesFlex")
    assert (flex.get("props") or []) == [
        'className:(isTrue(activeRxMemo) ? "relative flex h-8 w-full items-center" : "relative flex h-8 items-center pl-4")'
    ]

    link = next(n for n in parents if n.get("name") == "RadixThemesLink")
    link_class = next(
        prop for prop in link.get("props", []) if prop.startswith("className:")
    )
    assert link_class == (
        "className:(isTrue(activeRxMemo) ? "
        '("relative block w-auto max-w-[14rem] "+guideMarginClassRxMemo+" rounded-lg '
        "focus-visible:outline-2 focus-visible:outline-offset-2 "
        'focus-visible:outline-ring") : '
        '("block w-full "+guideMarginClassRxMemo+" rounded-lg '
        "focus-visible:outline-2 focus-visible:outline-offset-2 "
        'focus-visible:outline-ring"))'
    )

    label = next(
        n for n in flex.get("children", []) if n.get("name") == "RadixThemesText"
    )
    assert (label.get("props") or []) == [
        'as:"p"',
        'className:(isTrue(activeRxMemo) ? "relative m-0 min-w-0 truncate pl-4 text-sm font-[475] text-foreground transition-color" : "m-0 min-w-0 w-full truncate text-sm font-[475] text-foreground transition-color")',
        "title:titleRxMemo",
    ]

    pill_top = next(n for n in reversed(parents) if n in flex.get("children", []))
    assert flex["children"].index(pill_top) < flex["children"].index(label)


def test_feedback_choices_are_individual_popover_triggers():
    """Each feedback choice is a real button, without an interactive div parent."""
    choices = docs_feedback_button().children[0]
    assert choices.tag == "div"
    assert len(choices.children) == 2
    assert all("Trigger" in (child.tag or "") for child in choices.children)


def test_shared_feedback_preserves_the_official_form_structure() -> None:
    """Keep the feedback form layout and accessible clear control."""
    rendered = str(docs_feedback_button_toc())

    assert "w-full gap-4 flex flex-col" in rendered
    assert "flex flex-col gap-4 w-full" in rendered
    assert '"aria-label":"Clear input"' in rendered
    assert "Popover.Close" not in rendered
    assert "docs_feedback_state.form_version" in rendered
    assert (
        'docs_feedback_state.open_popover_rx_state_?.valueOf?.() === "toc"' in rendered
    )


def test_feedback_fields_and_choices_have_accessible_names_and_state() -> None:
    """Keep field purposes and selected scores available beyond visual styling."""
    pending: list[BaseComponent] = [docs_shell._feedback_content()]
    fields: dict[str, InputRoot | Textarea] = {}
    while pending:
        node = pending.pop()
        pending.extend(node.children)
        if isinstance(node, (InputRoot, Textarea)):
            fields["email" if isinstance(node, InputRoot) else "feedback"] = node

    assert fields["feedback"].custom_attrs["aria-label"] == "Feedback"
    assert fields["email"].custom_attrs["aria-label"] == "Contact email (optional)"
    rendered = str(docs_feedback_button_toc())
    assert rendered.count('"aria-pressed"') == 2
    assert '"aria-pressed"' in str(docs_feedback_button())


FOOTER = docs_shell._FOOTER_FEEDBACK_POPOVER
TOC = docs_shell._TOC_FEEDBACK_POPOVER


def test_feedback_popovers_open_one_at_a_time() -> None:
    """Track which feedback popover is open, ignoring closes from the other one."""
    state = _feedback_state()

    state.set_popover_open(FOOTER, True)
    assert state.open_popover == FOOTER
    state.set_popover_open(TOC, True)
    assert state.open_popover == TOC
    state.set_popover_open(FOOTER, False)
    assert state.open_popover == TOC
    state.set_popover_open(TOC, False)
    assert state.open_popover == ""


def test_feedback_popovers_stay_put_while_sending() -> None:
    """Keep the submitting popover open until its post finishes."""
    state = _feedback_state()
    state.open_popover = TOC
    state.sending = True

    state.set_popover_open(TOC, False)
    state.set_popover_open(FOOTER, True)

    assert state.open_popover == TOC


def test_docs_layout_rejects_conflicting_footer_factories() -> None:
    """Require one unambiguous footer API per documentation site."""
    with pytest.raises(ValueError, match="page_footer and footer"):
        DocsLayoutConfig(
            page_footer=lambda page: rx.text(page.title),
            footer=lambda: rx.text("Footer"),
        )


def test_bannerless_sidebars_use_static_navbar_offsets() -> None:
    """Do not consult banner state when a site has no banner."""
    left = str(docs_left_sidebar(rx.text("Navigation"), show_banner=False))
    toc = docs_right_sidebar([(2, "Overview")], show_banner=False)
    right = str(toc)

    assert "hosting_banner_state" not in left
    assert "hosting_banner_state" not in right
    assert (
        "top-[var(--docs-header-height)] h-[calc(100vh-var(--docs-header-height))]"
        in left
    )
    nav = toc.children[0]
    assert isinstance(nav, rx.Component)
    scroll_area = nav.children[0]
    assert isinstance(scroll_area, rx.Component)
    assert (
        nav.class_name
        == "box-border h-full w-full pt-[calc(var(--docs-header-height)+2rem)]"
    )
    assert (
        scroll_area.class_name
        == "flex max-h-full flex-col justify-start gap-y-4 overflow-y-auto"
    )


def test_bannerless_layout_uses_navbar_only_content_offset() -> None:
    """Remove the announcement-height gap from bannerless page content."""
    page = DocsPage(
        source_path=Path("guide.md"),
        relative_path=Path("guide.md"),
        route="/guide",
        title="Guide",
        description=None,
        metadata={},
        content="# Guide",
    )
    rendered = str(
        docs_layout(
            page,
            rx.text("Content"),
            (NavigationItem(title="Guide", route="/guide"),),
            config=DocsLayoutConfig(
                show_banner=False,
                navbar=lambda: rx.fragment(),
                footer=lambda: rx.fragment(),
            ),
        )
    )

    assert "hosting_banner_state" not in rendered
    assert "pt-[calc(var(--docs-header-height)+2rem)]" in rendered
    assert "pt-[9.5rem]" not in rendered


def test_docs_layout_uses_site_owned_sidebar_renderer() -> None:
    """Let a site curate navigation without replacing the shared shell."""
    page = DocsPage(
        source_path=Path("guide.md"),
        relative_path=Path("guide.md"),
        route="/guide/",
        title="Guide",
        description=None,
        metadata={},
        content="# Guide",
    )
    routes: list[str] = []

    def sidebar(route: str) -> rx.Component:
        routes.append(route)
        return rx.text("Curated navigation")

    rendered = str(
        docs_layout(
            page,
            rx.text("Content"),
            (NavigationItem(title="Generated navigation", route="/guide/"),),
            config=DocsLayoutConfig(
                show_banner=False,
                navbar=lambda: rx.fragment(),
                footer=lambda: rx.fragment(),
                sidebar=sidebar,
            ),
        )
    )

    assert routes == ["/guide/"]
    assert "Curated navigation" in rendered
    assert "Generated navigation" not in rendered


def test_shared_sidebar_rows_keep_official_structure() -> None:
    """Keep category and collapsible rows visually identical across sites."""
    category = str(
        docs_sidebar_category(
            "Learn",
            "/getting-started/",
            "graduation-cap",
            True,
        )
    )
    group = str(
        docs_sidebar_group(
            "Getting Started",
            rx.text("Installation"),
            icon="rocket",
            open_=True,
        )
    )

    assert "Navigate to Learn" in category
    assert "ml-[2.5rem]" in category
    assert "LucideGraduationCap" in category
    assert "group/details" in group
    assert "ArrowDown01Icon" in group
    assert 'jsx("summary"' in group
    assert 'jsx("ul"' in group
    assert "open:true" in group


def _footer_link_groups(footer: BaseComponent) -> list[tuple[str, list[str]]]:
    """Collect each footer link group's heading and link destinations, in order.

    Args:
        footer: The rendered footer.

    Returns:
        ``(heading, hrefs)`` per link group, with values as rendered vars.
    """
    groups, pending = [], [footer]
    while pending:
        node = pending.pop(0)
        if node.children and isinstance(node.children[0], H4):
            heading = cast(Bare, node.children[0].children[0])
            hrefs = []
            for link in node.children[1:]:
                # Internal links wrap a router link that carries the destination.
                target = link.children[0] if isinstance(link, Link) else link
                href = target.to if isinstance(link, Link) else target.href  # pyright: ignore [reportAttributeAccessIssue]
                hrefs.append(str(href))
            groups.append((str(heading.contents), hrefs))
            continue
        pending.extend(node.children)
    return groups


def test_official_docs_footer_content_is_shared() -> None:
    """Keep the complete official footer available to package docs sites."""
    component = docs_page_footer(
        issue_href="https://github.com/example/project/issues/new",
        edit_href="https://github.com/example/project/blob/main/docs/index.md",
    )
    rendered = str(component)

    assert "https://github.com/example/project/issues/new" in str(component)
    assert "Raise an issue" in rendered
    assert "Edit this page" in rendered
    assert "Social link for Github" in rendered
    assert "Social link for Forum" in rendered
    assert "Pynecone, Inc." in rendered
    # The docs navbar already links the "Get started" destinations.
    assert _footer_link_groups(component) == [
        (
            '"Documentation"',
            [
                '"/library/"',
                '"/api-reference/app/"',
                '"/ai/integrations/agent-toolkit/"',
                '"/enterprise/overview/"',
            ],
        ),
        (
            '"Resources"',
            [
                '"https://reflex.dev/"',
                '"https://reflex.dev/blog/"',
                '"/changelog/"',
                '"https://reflex.dev/faq/"',
            ],
        ),
    ]
    assert _footer_link_groups(
        _docs_external_page_footer_memo._definition.component
    ) == [
        (
            '"Get started"',
            [
                '"https://reflex.dev/docs/"',
                '"https://reflex.dev/docs/ai/"',
                '"https://reflex.dev/docs/getting-started/introduction/"',
                '"https://reflex.dev/docs/hosting/deploy-quick-start/"',
            ],
        ),
        (
            '"Documentation"',
            [
                '"https://reflex.dev/docs/library/"',
                '"https://reflex.dev/docs/api-reference/app/"',
                '"https://reflex.dev/docs/ai/integrations/agent-toolkit/"',
                '"https://reflex.dev/docs/enterprise/overview/"',
            ],
        ),
        (
            '"Resources"',
            [
                '"https://reflex.dev/"',
                '"https://reflex.dev/blog/"',
                '"https://reflex.dev/docs/changelog/"',
                '"https://reflex.dev/faq/"',
            ],
        ),
    ]


def test_footer_theme_and_social_controls_can_wrap() -> None:
    """Keep the social links reachable when they cannot fit beside theme controls."""
    pending: list[BaseComponent] = [
        docs_page_footer(issue_href="/issues/", edit_href="/edit/")
    ]
    while pending:
        node = pending.pop()
        if (
            len(node.children) == 2
            and "Toggle system color mode" in str(node.children[0])
            and "Social link for Forum" in str(node.children[1])
        ):
            assert "flex-wrap" in str(cast(rx.Component, node).class_name)
            return
        pending.extend(node.children)
    pytest.fail("Footer controls were not rendered")


def test_docs_layout_uses_page_aware_footer_renderer() -> None:
    """Pass the discovered source page to a site-specific footer renderer."""
    page = DocsPage(
        source_path=Path("guide/index.md"),
        relative_path=Path("guide/index.md"),
        route="/guide/",
        title="Guide",
        description=None,
        metadata={},
        content="# Guide",
    )
    paths: list[Path] = []

    def page_footer(current_page: DocsPage) -> rx.Component:
        paths.append(current_page.relative_path)
        return rx.text("Official footer")

    rendered = str(
        docs_layout(
            page,
            rx.text("Content"),
            (NavigationItem(title="Guide", route="/guide/"),),
            config=DocsLayoutConfig(
                show_banner=False,
                navbar=lambda: rx.fragment(),
                page_footer=page_footer,
            ),
        )
    )

    assert paths == [Path("guide/index.md")]
    assert "Official footer" in rendered


def test_docs_layout_supports_a_sidebar_aware_breadcrumb() -> None:
    """Allow consumers to reuse the official mobile in-page drawer."""
    page = DocsPage(
        source_path=Path("guide/index.md"),
        relative_path=Path("guide/index.md"),
        route="/guide/",
        title="Guide",
        description=None,
        metadata={},
        content="# Guide",
    )
    received: list[tuple[Path, rx.Component]] = []

    def breadcrumb(current_page: DocsPage, sidebar: rx.Component) -> rx.Component:
        received.append((current_page.relative_path, sidebar))
        return rx.text("Mobile page drawer")

    rendered = str(
        docs_layout(
            page,
            rx.text("Content"),
            (NavigationItem(title="Guide", route="/guide/"),),
            config=DocsLayoutConfig(
                show_banner=False,
                navbar=lambda: rx.fragment(),
                breadcrumb=breadcrumb,
            ),
        )
    )

    assert received[0][0] == Path("guide/index.md")
    assert "Documentation navigation" in str(received[0][1])
    assert "Mobile page drawer" in rendered


def _mock_slack(monkeypatch, delivered: bool) -> list[tuple[str, str]]:
    """Replace the Slack post with a stub that reports a fixed outcome.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        delivered: Whether the stub reports the post as delivered.

    Returns:
        The posted ``(text, channel)`` pairs, in send order.
    """
    posts: list[tuple[str, str]] = []

    async def post_to_slack(text: str, channel: str) -> bool:  # noqa: RUF029
        posts.append((text, channel))
        return delivered

    monkeypatch.setattr(docs_shell, "post_to_slack", post_to_slack)
    monkeypatch.setattr(docs_shell, "SLACK_DOCS_FEEDBACK_CHANNEL", "docs-feedback")
    return posts


def _feedback_state() -> DocsFeedbackState:
    """Create a feedback state.

    Returns:
        The feedback state.
    """
    root = rx.State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    return cast(DocsFeedbackState, root.get_substate([DocsFeedbackState.get_name()]))


def _submitted_state(score: int = 0) -> DocsFeedbackState:
    """Create a feedback state whose TOC popover has submitted a comment.

    Args:
        score: The selected feedback score.

    Returns:
        The feedback state, with the message queued and sending.
    """
    state = _feedback_state()
    state.router = RouterData(url=ReflexURL("https://reflex.dev/docs/guide/"))
    state.score = score
    state.open_popover = TOC
    DocsFeedbackState.handle_submit.fn(
        state,
        {"feedback": "  Outdated <!channel> example.\n", "email": "dev@example.com"},
    )
    return state


def test_feedback_submission_queues_the_escaped_message() -> None:
    """Queue the trimmed, escaped comment with the score and page, then post it."""
    state = _feedback_state()
    state.router = RouterData(url=ReflexURL("https://reflex.dev/docs/guide/"))
    state.score = 0

    event = DocsFeedbackState.handle_submit.fn(
        state,
        {"feedback": "  Outdated <!channel> example.\n", "email": "dev@example.com"},
    )

    assert event is not None
    assert event.handler.fn is DocsFeedbackState.post_feedback.fn
    assert event.args == ()
    assert state.sending
    assert state._pending_message == (
        "Contact: dev@example.com\n"
        "Page: https://reflex.dev/docs/guide/\n"
        "Score: 👎\n"
        "Feedback: Outdated &lt;!channel&gt; example."
    )


def test_feedback_submission_is_ignored_while_sending() -> None:
    """Drop a second submission while the first is still being posted."""
    state = _feedback_state()
    state.sending = True

    assert (
        DocsFeedbackState.handle_submit.fn(state, {"feedback": "Great page, thanks!"})
        is None
    )
    assert state._pending_message == ""


@pytest.mark.parametrize("feedback", ["too short", " " * 10, "x" * 501])
def test_feedback_submission_rejects_invalid_length(feedback: str) -> None:
    """Warn about comments outside the accepted length without posting them."""
    state = _feedback_state()

    toast = DocsFeedbackState.handle_submit.fn(state, {"feedback": feedback})

    assert "Between 10 and 500 characters" in str(toast)
    assert not state.sending
    assert state._pending_message == ""


async def test_feedback_is_posted_to_slack(monkeypatch) -> None:
    """Post the queued message to the feedback channel, then close the form."""
    posts = _mock_slack(monkeypatch, delivered=True)
    state = _submitted_state()
    message = state._pending_message

    toast = await DocsFeedbackState.post_feedback.fn(state)

    assert posts == [(message, "docs-feedback")]
    assert "Thank you for your feedback!" in str(toast)
    assert not state.sending
    assert state._pending_message == ""
    assert state.open_popover == ""
    assert state.form_version == 1


async def test_feedback_post_reports_undelivered_posts(monkeypatch) -> None:
    """Tell the reader when their feedback could not be delivered."""
    posts = _mock_slack(monkeypatch, delivered=False)
    state = _submitted_state(score=1)

    toast = await DocsFeedbackState.post_feedback.fn(state)

    assert len(posts) == 1
    assert "An error occurred while submitting your feedback" in str(toast)
    # The popover stays open with the draft so the reader can retry.
    assert not state.sending
    assert state.open_popover == TOC
    assert state.form_version == 0


async def test_feedback_post_without_a_submission_sends_nothing(monkeypatch) -> None:
    """Ignore a direct post_feedback call that skipped handle_submit's validation."""
    posts = _mock_slack(monkeypatch, delivered=True)

    assert await DocsFeedbackState.post_feedback.fn(_feedback_state()) is None
    assert posts == []


async def test_feedback_post_clears_sending_when_posting_raises(monkeypatch) -> None:
    """Never leave the form locked, even if the Slack post raises."""

    async def post_to_slack(text: str, channel: str) -> bool:  # noqa: RUF029
        msg = "unexpected"
        raise RuntimeError(msg)

    monkeypatch.setattr(docs_shell, "post_to_slack", post_to_slack)
    state = _submitted_state()

    with pytest.raises(RuntimeError):
        await DocsFeedbackState.post_feedback.fn(state)

    assert not state.sending
    assert state.open_popover == TOC


@pytest.mark.parametrize(
    ("active", "aria_current"),
    [
        (False, '(false ? "page" : "false")'),
        (True, '(true ? "page" : "false")'),
        (rx.Var("isLanding", _var_type=bool), '(isTrue(isLanding) ? "page" : "false")'),
    ],
)
def test_sidebar_section_heading_announces_its_landing_page(
    active: rx.Var[bool] | bool, aria_current: str
) -> None:
    """The section heading is the current page on a landing page without a leaf."""
    section = docs_sidebar_section("State", "/state/overview/", active=active)

    assert str(section.children[0]) == (
        f'jsx(RadixThemesLink,{{"aria-current":{aria_current},asChild:true,'
        'className:"relative mb-2 flex h-8 w-full items-center justify-start '
        "rounded-lg pl-[2.5rem] focus-visible:outline-2 "
        "focus-visible:outline-offset-2 focus-visible:outline-ring "
        "[&[aria-current=page]]:bg-accent [&[aria-current=page]]:pl-[3.5rem] "
        "[&[aria-current=page]]:before:absolute "
        "[&[aria-current=page]]:before:-bottom-1 "
        "[&[aria-current=page]]:before:-top-1 "
        "[&[aria-current=page]]:before:left-[2.5rem] "
        "[&[aria-current=page]]:before:w-px "
        "[&[aria-current=page]]:before:bg-primary-hover "
        '[&[aria-current=page]_h2]:text-foreground",'
        'css:({ ["&:hover"] : ({ ["color"] : "var(--accent-8)" }) }),'
        'underline:"none"},jsx(ReactRouterLink,{to:"/state/overview/"},'
        'jsx("h2",{className:"m-0 font-mono text-[0.8125rem] font-[450] uppercase '
        'leading-6 text-muted-foreground hover:text-foreground"},"State")))'
    )
