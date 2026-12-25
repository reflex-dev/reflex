"""Documentation homepage."""

import reflex as rx
from reflex_site_shared.constants import OG_IMAGE_URL
from reflex_site_shared.route import Route

from reflex_docs import sections
from reflex_docs.pages.docs_landing.views import (
    components_section,
    deploy_section,
    docs_cta,
    framework,
    hero,
    landing_footer,
    platform_section,
)
from reflex_docs.views.docs_navbar import docs_navbar


def _docs_landing() -> rx.Component:
    """Render the documentation homepage.

    Returns:
        The documentation landing page component.
    """
    return rx.el.div(
        docs_navbar(active_tab=sections.OVERVIEW),
        rx.el.main(
            hero(),
            platform_section(),
            framework(),
            components_section(),
            deploy_section(),
            docs_cta(),
            class_name="w-full",
        ),
        landing_footer(),
        class_name="docs-landing relative w-full bg-background font-sans text-foreground",
    )


docs_landing = Route(
    path="/",
    title="Reflex Documentation | Platform and Framework",
    description="Ask questions about company data and create apps and automations with Reflex Platform. Build full-stack Python apps with Reflex Framework.",
    image=OG_IMAGE_URL,
    component=_docs_landing,
)
