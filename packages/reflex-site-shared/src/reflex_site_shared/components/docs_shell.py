"""Shared structural components for documentation sites."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

import reflex_components_internal as ui
from reflex_components_internal.blocks.demo_form import demo_form_dialog

import reflex as rx
from reflex_site_shared.backend.demo_requests import DemoRequestState
from reflex_site_shared.backend.slack import escape_slack_text, post_to_slack
from reflex_site_shared.backend.status import StatusState
from reflex_site_shared.components.icons import get_icon
from reflex_site_shared.components.marketing_button import button
from reflex_site_shared.components.server_status import server_status
from reflex_site_shared.constants import (
    DISCORD_URL,
    FORUM_URL,
    GITHUB_URL,
    LINKEDIN_URL,
    SLACK_DOCS_FEEDBACK_CHANNEL,
    TWITTER_URL,
)
from reflex_site_shared.views.footer import dark_mode_toggle
from reflex_site_shared.views.hosting_banner import hosting_banner

# Identifiers of the two feedback popovers, stored in DocsFeedbackState.open_popover.
_FOOTER_FEEDBACK_POPOVER = "footer"
_TOC_FEEDBACK_POPOVER = "toc"


class DocsFeedbackState(rx.State):
    """Store the feedback selection shared by documentation shells."""

    score: int = -1
    # Which feedback popover is open, or "" for neither.
    open_popover: str = ""
    # Bumped after a delivered post to remount, and so clear, the feedback form.
    form_version: int = 0
    # Whether a submission is being posted; blocks resubmitting and switching popovers.
    sending: bool = False
    # The validated message handle_submit queued for post_feedback. Backend-only,
    # so a client cannot supply the text post_feedback sends.
    _pending_message: str = ""

    @rx.event
    def set_popover_open(self, location: str, open_: bool) -> None:
        """Open or close one of the feedback popovers, unless a post is pending.

        Args:
            location: The feedback control requesting the change.
            open_: Whether that control should be open.
        """
        if self.sending:
            return
        if open_:
            self.open_popover = location
        elif self.open_popover == location:
            self.open_popover = ""

    @rx.event
    def set_score(self, score: int) -> None:
        """Select a documentation feedback score.

        Args:
            score: Positive or negative feedback value.
        """
        self.score = score

    @rx.event
    def handle_submit(self, form_data: dict[str, Any]) -> rx.event.EventSpec | None:
        """Validate the feedback, then post it with the selected score and page.

        Runs in order with the reader's score selection, and hands the Slack
        request to a background task so it does not hold the state lock.

        Args:
            form_data: Submitted feedback fields.

        Returns:
            A validation warning, the background event that posts the feedback,
            or None while an earlier submission is still being posted.
        """
        if self.sending:
            return None
        feedback = form_data.get("feedback", "").strip()
        if not 10 <= len(feedback) <= 500:
            return rx.toast.warning(
                "Please enter your feedback. Between 10 and 500 characters.",
                close_button=True,
            )
        self.sending = True
        self._pending_message = (
            f"Contact: {escape_slack_text(form_data.get('email', ''))}\n"
            f"Page: {escape_slack_text(self.router.url)}\n"
            f"Score: {({1: '👍', 0: '👎'}).get(self.score, 'none')}\n"
            f"Feedback: {escape_slack_text(feedback)}"
        )
        return DocsFeedbackState.post_feedback()

    @rx.event(background=True)
    async def post_feedback(self) -> rx.event.EventSpec | None:
        """Post the message handle_submit queued to the docs feedback Slack channel.

        Returns:
            A toast telling the reader whether the feedback was sent, or None
            when no message is queued.
        """
        async with self:
            message, self._pending_message = self._pending_message, ""
        if not message:
            return None
        delivered = False
        try:
            delivered = await post_to_slack(message, SLACK_DOCS_FEEDBACK_CHANNEL)
        finally:
            async with self:
                self.sending = False
                # Popovers cannot switch while sending, so the open one is the
                # one that submitted.
                if delivered:
                    self.open_popover = ""
                    self.form_version += 1
        if not delivered:
            return rx.toast.error(
                "An error occurred while submitting your feedback. If the issue "
                "persists, please file a GitHub issue or stop by our Discord.",
                close_button=True,
            )
        return rx.toast.success("Thank you for your feedback!", close_button=True)


def docs_navbar_frame(
    logo: rx.Component,
    navigation: rx.Component,
    *,
    show_banner: bool = True,
) -> rx.Component:
    """Render the navbar frame shared by official and package docs sites.

    Args:
        logo: Site-specific navbar logo.
        navigation: Site-specific navigation menu.
        show_banner: Whether to render the shared announcement banner.

    Returns:
        Fixed documentation navbar.
    """
    return rx.el.div(
        hosting_banner() if show_banner else rx.fragment(),
        rx.el.header(
            rx.el.div(
                logo,
                navigation,
                class_name="mx-auto flex h-full w-full max-w-[108rem] flex-row items-center justify-between gap-6",
            ),
            class_name="relative [&_nav]:!static [&_ul]:!static mx-auto flex h-16 w-full max-w-full flex-row items-center border-b border-border-subtle bg-background px-6 shadow-[0_2px_6px_-2px_rgba(0,0,0,0.08)] 3xl:px-16",
        ),
        class_name="docs-nav-frame fixed top-0 z-[9999] flex w-full flex-col self-center",
    )


def docs_left_sidebar(
    content: rx.Component,
    *,
    show_banner: bool = True,
) -> rx.Component:
    """Render the shared fixed-width documentation sidebar column.

    Args:
        content: Site-specific sidebar navigation.
        show_banner: Whether the shared announcement banner is rendered.

    Returns:
        Responsive left sidebar column.
    """
    return rx.box(
        content,
        class_name=ui.cn(
            "docs-sidebar sticky left-0 z-10 hidden w-[19.5rem] shrink-0 border-r border-border-subtle before:absolute before:bottom-0 before:right-0 before:top-0 before:-z-10 before:w-[100vw] before:bg-white-1 lg:block",
            "top-[var(--docs-header-height)] h-[calc(100vh-var(--docs-header-height))]",
        ),
        style={} if show_banner else {"--docs-header-height": "4rem"},
    )


@rx.memo
def docs_sidebar_leaf(
    title: rx.vars.StringVar[str],
    href: rx.vars.StringVar[str],
    active: rx.vars.BooleanVar,
    guide_margin_class: rx.vars.StringVar[str],
) -> rx.Component:
    """Render the leaf row shared by every documentation sidebar.

    Args:
        title: Visible navigation label.
        href: Documentation route.
        active: Whether this route is selected.
        guide_margin_class: Indentation aligned with the section guide.

    Returns:
        Official documentation sidebar leaf.
    """
    return rx.el.li(
        rx.link(
            rx.flex(
                rx.cond(
                    active,
                    rx.el.div(
                        class_name="absolute left-0 top-1/2 h-8 w-full -translate-y-1/2 rounded-lg bg-accent",
                    ),
                    rx.fragment(),
                ),
                rx.cond(
                    active,
                    rx.el.div(
                        class_name="pointer-events-none absolute -bottom-1 -top-1 left-0 w-px bg-primary-hover",
                    ),
                    rx.fragment(),
                ),
                rx.text(
                    title,
                    # Show the full label on hover, since long labels truncate.
                    title=title,
                    # Truncate so a long label never wraps past the fixed-height row
                    # and its active highlight.
                    class_name=rx.cond(
                        active,
                        "relative m-0 min-w-0 truncate pl-4 text-sm font-[475] text-foreground transition-color",
                        "m-0 min-w-0 w-full truncate text-sm font-[475] text-foreground transition-color",
                    ),
                ),
                class_name=rx.cond(
                    active,
                    "relative flex h-8 w-full items-center",
                    "relative flex h-8 items-center pl-4",
                ),
            ),
            href=href,
            underline="none",
            aria_current=rx.cond(active, "page", "false"),
            class_name=rx.cond(
                active,
                f"relative block w-auto max-w-[14rem] {guide_margin_class} rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                f"block w-full {guide_margin_class} rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            ),
        ),
        class_name="relative m-0 w-full list-none p-0 !overflow-visible",
    )


def docs_sidebar_section(
    title: str,
    href: str,
    *children: rx.Component,
    connected_line: bool = True,
    active: rx.Var[bool] | bool = False,
) -> rx.Component:
    """Render a titled documentation sidebar section.

    Args:
        title: Section heading.
        href: Section landing route.
        *children: Sidebar leaves or nested groups.
        connected_line: Whether to draw the shared vertical guide.
        active: Whether the landing route is the selected page, for a section
            whose landing route has no leaf of its own.

    Returns:
        Official documentation sidebar section.
    """
    return rx.el.li(
        rx.link(
            rx.el.h2(
                title,
                class_name="m-0 font-mono text-[0.8125rem] font-[450] uppercase leading-6 text-muted-foreground hover:text-foreground",
            ),
            underline="none",
            href=href,
            aria_current=rx.cond(active, "page", "false"),
            class_name="relative mb-2 flex h-8 w-full items-center justify-start rounded-lg pl-[2.5rem] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&[aria-current=page]]:bg-accent [&[aria-current=page]]:pl-[3.5rem] [&[aria-current=page]]:before:absolute [&[aria-current=page]]:before:-bottom-1 [&[aria-current=page]]:before:-top-1 [&[aria-current=page]]:before:left-[2.5rem] [&[aria-current=page]]:before:w-px [&[aria-current=page]]:before:bg-primary-hover [&[aria-current=page]_h2]:text-foreground",
        ),
        rx.el.ul(
            *(
                (
                    rx.el.li(
                        class_name="pointer-events-none absolute bottom-0 left-[2.5rem] top-0 -z-10 m-0 w-px list-none !rounded-none bg-border-subtle p-0",
                    ),
                )
                if connected_line
                else ()
            ),
            *children,
            class_name=ui.cn(
                "m-0 ml-0 flex w-full list-none flex-col rounded-none p-0 pl-0 !bg-transparent !shadow-none",
                "relative gap-1" if connected_line else "gap-1",
            ),
        ),
        class_name="m-0 ml-0 flex w-full list-none flex-col items-start p-0",
    )


def docs_sidebar_category(
    name: str,
    href: str,
    icon: str | None,
    active: rx.Var[bool] | bool,
) -> rx.Component:
    """Render an official top-level documentation category row.

    Args:
        name: Visible category label.
        href: Category landing route.
        icon: Lucide icon identifier, or None for a text-only row.
        active: Whether the category is selected.

    Returns:
        Documentation category row.
    """
    return rx.el.li(
        rx.link(
            rx.cond(
                active,
                rx.el.div(
                    class_name="absolute left-0 top-1/2 -translate-y-1/2 w-full h-8 rounded-lg bg-accent z-[-1]",
                ),
                rx.fragment(),
            ),
            rx.box(
                rx.icon(tag=icon, size=16) if icon is not None else rx.fragment(),
                rx.el.h3(name, class_name="m-0 w-full font-[475]"),
                class_name="cursor-pointer flex flex-row justify-start items-center gap-2.5 ml-[2.5rem] text-sm text-foreground h-8",
            ),
            href=href,
            underline="none",
            class_name="block w-full relative no-underline",
            aria_current=rx.cond(active, "true", "false"),
            custom_attrs={"aria-label": f"Navigate to {name}"},
        ),
        class_name="m-0 p-0 w-full relative list-none",
    )


def docs_sidebar_group(
    title: str,
    *children: rx.Component,
    icon: str | None = None,
    open_: rx.Var[bool] | bool = False,
) -> rx.Component:
    """Render an official collapsible documentation sidebar group.

    Args:
        title: Visible group label.
        *children: Nested sidebar rows.
        icon: Optional Lucide icon identifier.
        open_: Whether the group is expanded.

    Returns:
        Collapsible documentation group row.
    """
    has_icon = icon is not None
    guide_left = "left-[3rem]" if has_icon else "left-[2.5rem]"
    return rx.el.li(
        rx.el.details(
            rx.el.summary(
                rx.icon(tag=icon, size=16, class_name="mr-4")
                if icon is not None
                else rx.fragment(),
                rx.text(title, class_name="m-0 text-sm font-[475]"),
                rx.box(class_name="flex-grow"),
                ui.icon(
                    "ArrowDown01Icon",
                    class_name="size-4 group-open/details:rotate-180 transition-transform",
                ),
                class_name="!px-0 m-0 flex items-center justify-start !ml-[2.5rem] !bg-transparent !hover:bg-transparent !py-1 !pr-0 w-[calc(100%-2.5rem)] !text-foreground transition-color group xl:max-w-[14rem] cursor-pointer list-none [&::-webkit-details-marker]:hidden [&::marker]:hidden",
            ),
            rx.el.ul(
                rx.el.li(
                    class_name=f"m-0 p-0 absolute {guide_left} top-0 bottom-0 w-px bg-border-subtle z-[-1] pointer-events-none !rounded-none list-none",
                ),
                *children,
                class_name="!my-1 p-0 flex flex-col items-start gap-1 list-none !bg-transparent !rounded-none !shadow-none relative",
            ),
            open=open_,
            class_name="group/details m-0 p-0 w-full !bg-transparent border-none",
        ),
        class_name="m-0 p-0 border-none w-full !bg-transparent list-none",
    )


def _feedback_choice_button(
    label: str,
    icon: str,
    score: int,
    class_name: str,
) -> rx.Component:
    """Render one shared feedback choice.

    Args:
        label: Visible choice label.
        icon: Icon identifier.
        score: Stored feedback score.
        class_name: Shape and layout classes.

    Returns:
        Feedback choice button.
    """
    active = DocsFeedbackState.score == score
    return rx.el.button(
        ui.icon(icon),
        label,
        type="button",
        class_name=rx.cond(
            active,
            ui.cn(
                "border-border bg-accent text-foreground shadow-small",
                class_name,
            ),
            ui.cn(
                "border-border bg-background text-subtle-foreground shadow-small hover:bg-accent hover:text-muted-foreground",
                class_name,
            ),
        ),
        aria_label=label,
        aria_pressed=active,
        on_click=DocsFeedbackState.set_score(score),
    )


def _feedback_thumb_card(score: int, icon: str, label: str) -> rx.Component:
    """Render one official feedback-form score button.

    Args:
        score: Stored feedback score.
        icon: Icon identifier.
        label: Visible choice label.

    Returns:
        Feedback-form thumb button.
    """
    return rx.el.button(
        ui.icon(icon, size=16),
        label,
        type="button",
        aria_pressed=DocsFeedbackState.score == score,
        on_click=DocsFeedbackState.set_score(score),
        class_name=rx.cond(
            DocsFeedbackState.score == score,
            "flex h-9 items-center justify-center gap-2 rounded-full shadow-small border border-border bg-accent px-3 text-sm font-medium text-foreground transition-colors",
            "flex h-9 items-center justify-center gap-2 rounded-full shadow-small border border-border bg-background px-3 text-sm font-medium text-subtle-foreground transition-colors hover:bg-accent hover:text-muted-foreground",
        ),
    )


def _feedback_content() -> rx.Component:
    """Render the shared documentation feedback form.

    Returns:
        Feedback form content.
    """
    return rx.el.div(
        rx.el.div(
            rx.form(
                rx.el.div(
                    ui.textarea(
                        name="feedback",
                        aria_label="Feedback",
                        placeholder="Write a comment…",
                        type="text",
                        max_length=500,
                        enter_key_submit=True,
                        resize="vertical",
                        required=True,
                    ),
                    rx.hstack(
                        _feedback_thumb_card(1, "ThumbsUpIcon", "Helpful"),
                        _feedback_thumb_card(0, "ThumbsDownIcon", "Not helpful"),
                        gap="8px",
                        wrap="wrap",
                    ),
                    ui.input(
                        name="email",
                        custom_attrs={"aria-label": "Contact email (optional)"},
                        type="email",
                        placeholder="Contact email (optional)",
                        max_length=100,
                    ),
                    ui.button(
                        rx.cond(DocsFeedbackState.sending, "Sending…", "Send feedback"),
                        type="submit",
                        disabled=DocsFeedbackState.sending,
                        class_name="w-full !rounded-full",
                    ),
                    class_name="w-full gap-4 flex flex-col",
                ),
                class_name="w-full",
                key=DocsFeedbackState.form_version,
                on_submit=DocsFeedbackState.handle_submit,
            ),
            class_name="flex flex-col gap-4 w-full",
        ),
        class_name="docs-feedback-content p-2",
    )


def docs_feedback_button() -> rx.Component:
    """Render the shared Yes/No footer feedback control.

    Returns:
        Feedback popover trigger.
    """
    shared_class = "flex w-full cursor-pointer flex-row items-center justify-center gap-2 whitespace-nowrap border px-3 py-0.5 font-small transition-colors"
    return ui.popover.root(
        rx.el.div(
            ui.popover.trigger(
                render_=_feedback_choice_button(
                    "Yes",
                    "ThumbsUpIcon",
                    1,
                    ui.cn("rounded-full", shared_class),
                ),
            ),
            ui.popover.trigger(
                render_=_feedback_choice_button(
                    "No",
                    "ThumbsDownIcon",
                    0,
                    ui.cn("rounded-full", shared_class),
                ),
            ),
            class_name="flex flex-row items-center gap-1.5",
        ),
        ui.popover.portal(ui.popover.positioner(ui.popover.popup(_feedback_content()))),
        open=DocsFeedbackState.open_popover == _FOOTER_FEEDBACK_POPOVER,
        on_open_change=lambda open_, details: DocsFeedbackState.set_popover_open(
            _FOOTER_FEEDBACK_POPOVER, open_
        ),
    )


def docs_feedback_button_toc() -> rx.Component:
    """Render the shared right-sidebar feedback control.

    Returns:
        Feedback popover.
    """
    return ui.popover(
        trigger=button(
            ui.icon("ThumbsUpIcon"),
            "Send feedback",
            variant="ghost",
            size="sm",
            type="button",
            on_click=DocsFeedbackState.set_score(1),
            class_name="justify-start pl-0 text-muted-foreground hover:!bg-transparent hover:!text-foreground",
        ),
        content=_feedback_content(),
        open=DocsFeedbackState.open_popover == _TOC_FEEDBACK_POPOVER,
        on_open_change=lambda open_, details: DocsFeedbackState.set_popover_open(
            _TOC_FEEDBACK_POPOVER, open_
        ),
    )


def docs_right_sidebar(
    toc: Sequence[tuple[int, str]],
    *,
    path: str = "",
    feedback: rx.Component | None = None,
    slugger: Callable[[str], str] | None = None,
    show_banner: bool = True,
) -> rx.Component:
    """Render the shared on-page table of contents.

    Args:
        toc: Heading levels and labels.
        path: Optional page route prepended to anchors.
        feedback: Optional feedback control.
        slugger: Optional heading-to-fragment converter.
        show_banner: Whether the shared announcement banner is rendered.

    Returns:
        Sticky right sidebar.
    """
    # Default must match HeadingLink.slugify (blocks/headings.py), which stamps
    # the heading element ids client-side, or in-page TOC anchors won't resolve.
    make_slug = slugger or (lambda text: text.lower().replace(" ", "-"))
    return rx.box(
        rx.el.nav(
            rx.box(
                rx.el.p(
                    rx.icon("align-left", size=14, class_name="text-foreground"),
                    "On This Page",
                    class_name="flex h-8 items-center justify-start gap-1.5 text-sm font-[475] text-foreground",
                ),
                rx.el.ul(
                    *(
                        rx.el.li(
                            rx.el.a(
                                text,
                                class_name=ui.cn(
                                    "line-clamp-2 py-1 text-sm font-[475] text-muted-foreground transition-colors hover:text-foreground",
                                    "pl-4" if level <= 2 else "pl-8",
                                ),
                                href=f"{path}#{make_slug(text)}",
                            )
                        )
                        for level, text in toc
                    ),
                    id="toc-navigation",
                    class_name="flex max-h-[60vh] list-none flex-col gap-y-1 overflow-y-auto scroll-mask-y-10 shadow-[1.5px_0_0_0_var(--border-subtle)_inset] [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden",
                ),
                rx.el.div(
                    feedback or docs_feedback_button_toc(),
                    class_name="mt-1.5 flex flex-col justify-start",
                ),
                class_name="flex max-h-full flex-col justify-start gap-y-4 overflow-y-auto",
            ),
            # Keep the header offset inside the viewport. An outer margin adds
            # phantom scroll space and pushes both sticky rails under the header.
            class_name="box-border h-full w-full pt-[calc(var(--docs-header-height)+2rem)]",
        ),
        class_name="docs-toc sticky top-0 hidden h-screen w-[240px] shrink-0 2xl:block",
        style={} if show_banner else {"--docs-header-height": "4rem"},
    )


def docs_footer_shell(
    feedback: rx.Component,
    actions: rx.Component,
    link_columns: rx.Component,
    controls: rx.Component,
    copyright_status: rx.Component,
) -> rx.Component:
    """Render the footer structure shared by documentation sites.

    Args:
        feedback: Feedback prompt and control.
        actions: Page-level issue and edit actions.
        link_columns: Site footer navigation groups.
        controls: Theme and social controls.
        copyright_status: Copyright and optional service status.

    Returns:
        Documentation footer.
    """
    return rx.el.footer(
        rx.box(
            feedback,
            actions,
            class_name="flex w-full flex-row items-center justify-center border-y-0 border-border-subtle pb-4 pt-0 lg:justify-between lg:border-y lg:py-4",
        ),
        rx.box(
            link_columns,
            controls,
            copyright_status,
            class_name="flex w-full flex-col justify-between gap-6 py-6",
        ),
        class_name="docs-page-footer flex w-full max-w-full flex-col lg:max-w-none",
    )


def _docs_footer_link(
    text: str,
    href: str,
    *,
    root_site: bool = False,
) -> rx.Component:
    """Render an official documentation footer link.

    Args:
        text: Visible link label.
        href: Link destination.
        root_site: Whether the destination bypasses the docs router basename.

    Returns:
        Styled footer link.
    """
    class_name = (
        "text-sm font-book leading-6 text-foreground hover:!text-muted-foreground "
        "transition-colors no-underline"
    )
    if root_site:
        return rx.el.elements.a(text, href=href, class_name=class_name)
    return rx.link(text, href=href, class_name=class_name, underline="none")


def _docs_footer_link_column(
    heading: str,
    *links: rx.Component,
) -> rx.Component:
    """Render an official documentation footer link group as one wrapping row.

    Args:
        heading: Group heading.
        *links: Links displayed after the heading.

    Returns:
        Footer link group.
    """
    return rx.box(
        rx.el.h4(
            heading,
            class_name="w-full text-xs font-book leading-6 text-muted-foreground sm:w-28",
        ),
        *links,
        class_name="flex flex-wrap items-baseline gap-x-6 gap-y-1",
    )


def _docs_social_menu_item(icon: str, url: str, name: str) -> rx.Component:
    """Render one official documentation social link.

    Args:
        icon: Shared icon identifier.
        url: Social destination.
        name: Accessible social name.

    Returns:
        Social icon link.
    """
    return rx.el.elements.a(
        button(
            get_icon(icon, class_name="shrink-0"),
            variant="ghost",
            size="icon-sm",
            class_name="text-muted-foreground",
            native_button=False,
        ),
        href=url,
        custom_attrs={"aria-label": f"Social link for {name}"},
        target="_blank",
    )


def _docs_social_menu() -> rx.Component:
    """Render the official documentation social menu.

    Returns:
        Row of social links.
    """
    return rx.box(
        _docs_social_menu_item("twitter_footer", TWITTER_URL, "Twitter"),
        _docs_social_menu_item("github_navbar", GITHUB_URL, "Github"),
        _docs_social_menu_item("discord_navbar", DISCORD_URL, "Discord"),
        _docs_social_menu_item("linkedin_footer", LINKEDIN_URL, "LinkedIn"),
        _docs_social_menu_item("forum_footer", FORUM_URL, "Forum"),
        class_name="flex flex-row items-center gap-2",
    )


def _docs_footer_action(
    text: str,
    href: str | rx.vars.StringVar[str],
) -> rx.Component:
    """Render an official documentation page action.

    Args:
        text: Visible action label.
        href: Action destination.

    Returns:
        Responsive action pill.
    """
    return rx.link(
        text,
        href=href,
        underline="none",
        class_name="lg:flex hidden flex-row justify-center items-center gap-2 lg:border-border bg-accent lg:bg-background hover:bg-accent shadow-none lg:shadow-small px-3 py-0.5 lg:border lg:border-solid border-none rounded-lg lg:rounded-full w-auto font-small font-small text-subtle-foreground !hover:text-muted-foreground hover:!text-subtle-foreground truncate whitespace-nowrap transition-bg transition-color cursor-pointer",
    )


def _docs_page_footer_content(
    issue_href: str | rx.vars.StringVar[str],
    edit_href: str | rx.vars.StringVar[str],
    *,
    external_docs_links: bool,
    preferences: rx.Component | None = None,
) -> rx.Component:
    """Render the complete official documentation footer content.

    Args:
        issue_href: Repository issue URL for the current page.
        edit_href: Repository edit URL for the current Markdown source.
        preferences: Optional site-specific preferences control.
        external_docs_links: Whether Reflex links leave the current docs app.

    Returns:
        Official documentation feedback, links, controls, and status footer.
    """
    feedback = rx.box(
        rx.text(
            "Did you find this useful?",
            class_name="whitespace-nowrap font-small text-muted-foreground lg:text-subtle-foreground",
        ),
        docs_feedback_button(),
        class_name="flex w-full flex-wrap items-center justify-center gap-x-4 gap-y-2 rounded-lg bg-accent px-4 py-3 lg:w-auto lg:flex-nowrap lg:bg-transparent lg:p-0",
    )
    actions = rx.box(
        _docs_footer_action("Raise an issue", issue_href),
        rx.cond(edit_href, _docs_footer_action("Edit this page", edit_href)),
        class_name="hidden w-auto flex-row items-center gap-2 lg:flex",
    )
    docs_prefix = "https://reflex.dev/docs" if external_docs_links else ""
    link_columns = rx.box(
        *(
            _docs_footer_link_column(
                heading,
                *(
                    _docs_footer_link(
                        label,
                        f"{docs_prefix}{path}",
                        root_site=external_docs_links,
                    )
                    for label, path in links
                ),
            )
            for heading, links in (
                # Inside the docs app the navbar tabs already lead to these.
                *(
                    (
                        (
                            "Get started",
                            (
                                ("Docs overview", "/"),
                                ("Build with AI", "/ai/"),
                                ("Explore framework", "/getting-started/introduction/"),
                                ("Deploy your app", "/hosting/deploy-quick-start/"),
                            ),
                        ),
                    )
                    if external_docs_links
                    else ()
                ),
                (
                    "Documentation",
                    (
                        ("Components", "/library/"),
                        ("API reference", "/api-reference/app/"),
                        ("Agent Toolkit", "/ai/integrations/agent-toolkit/"),
                        ("Enterprise", "/enterprise/overview/"),
                    ),
                ),
            )
        ),
        _docs_footer_link_column(
            "Resources",
            _docs_footer_link("Home", "https://reflex.dev/", root_site=True),
            _docs_footer_link("Blog", "https://reflex.dev/blog/", root_site=True),
            _docs_footer_link(
                "Changelog",
                f"{docs_prefix}/changelog/",
                root_site=external_docs_links,
            ),
            _docs_footer_link("FAQ", "https://reflex.dev/faq/", root_site=True),
        ),
        class_name="flex w-full flex-col gap-2",
    )
    controls = rx.box(
        rx.box(dark_mode_toggle(), class_name="[&>div]:!ml-0"),
        *([preferences] if preferences is not None else []),
        _docs_social_menu(),
        class_name="flex w-full flex-row flex-wrap items-end justify-between gap-6",
    )
    copyright_status = rx.el.div(
        rx.text(
            f"Copyright © {datetime.now().year} Pynecone, Inc.",
            class_name="font-small text-subtle-foreground",
        ),
        server_status(StatusState.status),
        class_name="flex w-full flex-row items-center justify-between gap-4",
    )
    return docs_footer_shell(
        feedback,
        actions,
        link_columns,
        controls,
        copyright_status,
    )


def docs_page_footer(
    issue_href: str | rx.vars.StringVar[str],
    edit_href: str | rx.vars.StringVar[str],
    *,
    preferences: rx.Component | None = None,
) -> rx.Component:
    """Render the official footer inside the Reflex documentation router.

    Args:
        preferences: Optional site-specific preferences control.
        issue_href: Repository issue URL for the current page.
        edit_href: Repository edit URL for the current Markdown source.

    Returns:
        Official documentation footer using internal Reflex docs links.
    """
    return _docs_page_footer_content(
        issue_href,
        edit_href,
        external_docs_links=False,
        preferences=preferences,
    )


@rx.memo
def _docs_external_page_footer_memo(
    issue_href: rx.Var[str],
    edit_href: rx.Var[str],
) -> rx.Component:
    """Memoize the official footer used by external documentation apps.

    Args:
        issue_href: Repository issue URL for the current page.
        edit_href: Repository edit URL for the current Markdown source.

    Returns:
        Official documentation footer with absolute reflex.dev links.
    """
    return _docs_page_footer_content(
        issue_href,
        edit_href,
        external_docs_links=True,
    )


def docs_external_page_footer(
    issue_href: str | rx.vars.StringVar[str],
    edit_href: str | rx.vars.StringVar[str],
) -> rx.Component:
    """Render the official footer from another documentation application.

    Args:
        issue_href: Repository issue URL for the current page.
        edit_href: Repository edit URL for the current Markdown source.

    Returns:
        Memoized official footer with absolute reflex.dev links.
    """
    return _docs_external_page_footer_memo(
        issue_href=rx.Var.create(issue_href),
        edit_href=rx.Var.create(edit_href),
    )


def docs_book_demo_action() -> rx.Component:
    """Render the official documentation Book a Demo action.

    Returns:
        Demo form dialog and trigger.
    """
    return demo_form_dialog(
        on_submit=DemoRequestState.post_demo_request,
        trigger=button(
            "Book a Demo",
            size="sm",
            variant="primary",
            class_name="whitespace-nowrap",
            native_button=False,
        ),
    )


__all__ = [
    "docs_book_demo_action",
    "docs_external_page_footer",
    "docs_feedback_button",
    "docs_feedback_button_toc",
    "docs_footer_shell",
    "docs_left_sidebar",
    "docs_navbar_frame",
    "docs_page_footer",
    "docs_right_sidebar",
    "docs_sidebar_category",
    "docs_sidebar_group",
    "docs_sidebar_leaf",
    "docs_sidebar_section",
]
