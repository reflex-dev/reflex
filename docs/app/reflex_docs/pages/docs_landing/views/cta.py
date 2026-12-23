"""A quiet closing invitation using the editorial theme."""

import reflex as rx
from reflex_site_shared.components.marketing_button import button
from reflex_site_shared.constants import REFLEX_BUILD_URL

from reflex_docs.pages.docs_landing.views.layout import CONTAINER, FOCUS


def docs_cta() -> rx.Component:
    """Render an open closing invitation with the existing product and demo links.

    Returns:
        The closing call-to-action section of the documentation overview.
    """
    return rx.el.section(
        rx.el.div(
            rx.el.div(
                rx.el.h2(
                    "What would you ask about your data?",
                    id="docs-cta-title",
                    class_name="max-w-3xl font-heading text-3xl font-normal leading-[1.08] tracking-[-0.04em] text-foreground text-balance sm:text-4xl lg:text-5xl",
                ),
                rx.el.p(
                    "Start a thread with a question your team asks every week. "
                    "Check the answer against your records. To repeat the check, schedule an agent from an app you can edit.",
                    class_name="docs-landing-copy max-w-xl text-base font-normal leading-7 text-muted-foreground",
                ),
                rx.el.div(
                    rx.el.elements.a(
                        button(
                            "Try for free",
                            variant="primary",
                            size="md",
                            native_button=False,
                        ),
                        href=REFLEX_BUILD_URL,
                        target="_blank",
                        rel="noopener noreferrer",
                        class_name=f"docs-action rounded-[8px] {FOCUS}",
                    ),
                    rx.el.elements.a(
                        button(
                            "Book a Demo",
                            variant="outline",
                            size="md",
                            native_button=False,
                        ),
                        href="https://reflex.dev/demo/",
                        class_name=f"docs-action-secondary docs-action rounded-[8px] {FOCUS}",
                    ),
                    class_name="mt-2 flex flex-wrap items-center justify-center gap-2",
                ),
                class_name="flex flex-col items-center gap-6 text-center",
            ),
            class_name="border-t border-border-subtle pt-12 sm:pt-16",
        ),
        aria_labelledby="docs-cta-title",
        class_name=f"docs-cta {CONTAINER} pb-16 sm:pb-20",
    )
