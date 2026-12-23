import reflex as rx
from reflex_site_shared.constants import OG_IMAGE_URL
from reflex_site_shared.route import Route
from reflex_site_shared.views.marketing_footer import marketing_footer

from reflex_docs import sections
from reflex_docs.cookie_consent import cookie_preferences
from reflex_docs.pages.docs_landing.views import (
    ai_builder_section,
    divider,
    enterprise_section,
    framework,
    hero,
    hosting_section,
    other_section,
    self_hosting_section,
)
from reflex_docs.pages.docs_landing.views.cta import docs_cta
from reflex_docs.views.docs_navbar import docs_navbar


def _docs_landing() -> rx.Component:
    """Render the documentation homepage.

    Returns:
        The documentation landing page component.
    """
    return rx.el.div(
        docs_navbar(active_tab=sections.OVERVIEW),
        rx.el.main(
            rx.el.div(
                hero(),
                divider(),
                ai_builder_section(),
                framework(),
                enterprise_section(),
                hosting_section(),
                self_hosting_section(),
                other_section(),
                docs_cta(),
                marketing_footer(
                    show_color_mode_toggle=True, preferences=cookie_preferences()
                ),
                class_name="relative flex w-full flex-col items-center",
            ),
            class_name="flex flex-col w-full relative h-full justify-center items-center",
        ),
        class_name="docs-landing relative flex w-full flex-col items-center bg-background font-sans text-foreground",
    )


docs_landing = Route(
    path="/",
    title="Reflex Documentation | Platform and Framework",
    description="Ask questions about company data and create apps and automations with Reflex Platform. Build full-stack Python apps with Reflex Framework.",
    image=OG_IMAGE_URL,
    component=_docs_landing,
)
