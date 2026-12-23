import reflex as rx
import reflex_components_internal as ui

from reflex_docs.pages.docs import platform
from reflex_docs.pages.docs_landing.views.artwork import artwork
from reflex_docs.pages.docs_landing.views.layout import SECTION, section_heading


def card(
    title: str,
    description: str,
    content: rx.Component,
    href: str,
    tone: str,
) -> rx.Component:
    """Render a linked guide with a matching editorial illustration panel."""
    return rx.el.a(
        rx.el.div(
            rx.el.div(content, class_name="flex w-full max-w-[18rem] justify-center"),
            class_name="docs-platform-art hidden h-44 items-center justify-center overflow-hidden border-b border-border-subtle bg-muted px-6 sm:flex",
            aria_hidden=True,
        ),
        rx.el.div(
            rx.el.h3(
                title,
                class_name="font-heading text-2xl font-normal leading-8 tracking-[-0.025em] text-foreground",
            ),
            rx.el.p(
                description,
                class_name="text-sm font-normal leading-6 text-muted-foreground",
            ),
            rx.el.span(
                "Read the guide",
                ui.icon("ArrowRight01Icon", size=16, aria_hidden=True),
                class_name="mt-auto inline-flex items-center gap-2 pt-4 text-sm font-normal text-foreground",
            ),
            class_name="flex flex-1 flex-col items-start gap-3 p-6 sm:p-7",
        ),
        href=href,
        aria_label=title,
        data_tone=tone,
        class_name="docs-platform-card group flex min-w-0 flex-col overflow-hidden rounded-[20px] border border-border-subtle bg-background text-left transition-colors hover:bg-muted hover:border-border motion-reduce:transition-none focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-ring",
    )


def ai_builder_section() -> rx.Component:
    return rx.el.section(
        rx.el.div(
            section_heading(
                "Platform",
                "Reflex connects your business systems with the knowledge your team uses to make decisions. See how a purchasing team uses one delivery rule to answer a question and monitor suppliers.",
            ),
            rx.el.div(
                card(
                    title="Connect data and context",
                    description="Connect your order system and save your team’s rule. A delivery is late only if it arrives more than a day after the promised date.",
                    content=artwork("delivery_context", "w-full"),
                    href=platform.connect_data.path,
                    tone="peach",
                ),
                card(
                    title="Ask in a thread",
                    description="Which suppliers missed the target? Check the orders the agent cites to see why Alder was late and Birch was on time.",
                    content=artwork("ai_getting_started", "w-full"),
                    href=platform.first_thread.path,
                    tone="blue",
                ),
                card(
                    title="Put the answer to work",
                    description="Build a dashboard for buyers, automate a Monday report, or schedule an agent to investigate changes. Use the same delivery rule each time.",
                    content=artwork("delivery_monitoring", "w-full"),
                    href=f"{platform.first_thread.path}#choose-what-happens-next",
                    tone="mint",
                ),
                class_name="grid grid-cols-1 gap-4 md:grid-cols-3",
            ),
            class_name=SECTION,
        ),
        class_name="w-full border-b border-border-subtle bg-background",
    )
