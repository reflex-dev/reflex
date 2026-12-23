"""Editorial introduction to the documentation."""

import reflex as rx
import reflex_components_internal as ui
from reflex_site_shared.components.marketing_button import button
from reflex_site_shared.views.hosting_banner import HostingBannerState

from reflex_docs.pages.docs import ai_builder, api_reference, getting_started, platform
from reflex_docs.pages.docs_landing.views.layout import CONTAINER, FOCUS


def _guide(title: str, description: str, href: str) -> rx.Component:
    """Render a compact navigation row in the hero's guide index.

    Args:
        title: Guide group name.
        description: Short description of its contents.
        href: Existing documentation destination.

    Returns:
        A native, keyboard-accessible navigation link.
    """
    return rx.el.a(
        rx.el.div(
            rx.el.span(title, class_name="text-base font-normal text-foreground"),
            rx.el.p(
                description,
                class_name="mt-1 block text-sm leading-6 text-muted-foreground",
            ),
            class_name="min-w-0",
        ),
        ui.icon("ArrowUpRight01Icon", size=18, aria_hidden=True),
        href=href,
        class_name=f"flex items-center justify-between gap-6 rounded-xl px-4 py-5 transition-colors hover:bg-muted motion-reduce:transition-none {FOCUS}",
    )


def hero() -> rx.Component:
    """Render the docs introduction using the marketing typography and actions."""
    return rx.el.section(
        rx.el.div(
            rx.el.h1(
                "Reflex Documentation",
                class_name="max-w-2xl font-heading text-4xl font-normal leading-[1.04] tracking-[-0.045em] text-foreground text-balance sm:text-5xl lg:text-[64px]",
            ),
            rx.el.p(
                "Use the Reflex Platform to ask questions about your company’s data "
                "and turn answers into apps and automations. With the Reflex Framework, "
                "you can build full-stack web apps entirely in Python.",
                class_name="docs-landing-copy max-w-xl text-base font-normal leading-7 text-muted-foreground sm:text-lg sm:leading-8",
            ),
            rx.el.div(
                rx.el.a(
                    button(
                        "Platform",
                        ui.icon("ArrowUpRight01Icon", size=16, aria_hidden=True),
                        variant="primary",
                        size="md",
                        native_button=False,
                    ),
                    href=platform.index.path,
                    class_name=f"docs-action rounded-[8px] {FOCUS}",
                ),
                rx.el.a(
                    button(
                        "Python Framework",
                        ui.icon("ArrowUpRight01Icon", size=16, aria_hidden=True),
                        variant="outline",
                        size="md",
                        native_button=False,
                    ),
                    href=getting_started.introduction.path,
                    class_name=f"docs-action-secondary docs-action rounded-[8px] {FOCUS}",
                ),
                class_name="mt-2 flex flex-wrap items-center gap-2",
            ),
            class_name="flex min-w-0 flex-col items-start gap-6",
        ),
        rx.el.nav(
            rx.el.h2(
                "Quick links",
                class_name="px-4 pb-2 text-sm text-muted-foreground",
            ),
            _guide(
                "Integrations",
                "Find a connector for your database or tools.",
                ai_builder.integrations.overview.path,
            ),
            _guide(
                "API reference",
                "Look up Python classes, methods, and parameters.",
                api_reference.app.path,
            ),
            _guide(
                "Changelog",
                "Check release notes and breaking changes.",
                "/changelog/",
            ),
            aria_label="Quick links",
            custom_attrs={"data-docs-export": "true"},
            class_name="min-w-0 border-t border-border-subtle pt-6 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0",
        ),
        style={
            "--docs-hero-header-height": rx.cond(
                HostingBannerState.is_banner_visible, "6.5rem", "4rem"
            )
        },
        class_name=f"docs-hero {CONTAINER} relative grid items-center gap-10 pb-12 sm:pb-16 lg:grid-cols-[1.45fr_1fr] lg:gap-16 lg:pb-20",
    )
