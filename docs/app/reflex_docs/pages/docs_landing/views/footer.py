"""Footer of the documentation homepage."""

from datetime import datetime

import reflex as rx
from reflex_site_shared.backend.signup import IndexState
from reflex_site_shared.backend.status import StatusState
from reflex_site_shared.constants import (
    CHANGELOG_URL,
    DISCORD_URL,
    GITHUB_ORG_URL,
    JOBS_BOARD_URL,
    LINKEDIN_URL,
    REFLEX_ASSETS_CDN,
    REFLEX_URL,
    STATUS_WEB_URL,
    XY_GITHUB_URL,
)
from reflex_site_shared.views.footer import dark_mode_toggle

from reflex_docs.cookie_consent import cookie_preferences
from reflex_docs.pages.docs_landing.views.parts import ARROW, line_icon
from reflex_docs.views.docs_navbar import WORDMARK_SIZE

FooterLinks = tuple[tuple[str, str], ...]

_LEGAL = "Terms & policies"
_COLUMNS: tuple[tuple[str, FooterLinks], ...] = (
    (
        "Platform",
        (
            ("Overview", "/platform/"),
            ("AI Builder", "/ai-builder/"),
            ("Integrations", "/integrations/"),
            ("App Management", "/hosting/"),
            ("Workflows", "/workflows/"),
            ("Enterprise", "/enterprise/"),
        ),
    ),
    (
        "Open source",
        (
            ("Framework", "/open-source/"),
            ("XY charts", XY_GITHUB_URL),
            ("GitHub", GITHUB_ORG_URL),
        ),
    ),
    (
        "Solutions",
        (
            ("Overview", "/use-cases/"),
            ("Internal tools", "/use-cases/internal-tools/"),
            ("Analytics", "/use-cases/analytics/"),
            ("Knowledge applications", "/use-cases/knowledge-apps/"),
        ),
    ),
    (
        "Industries",
        (
            ("Financial services", "/use-cases/finance/"),
            ("Government", "/use-cases/government/"),
            ("Healthcare", "/use-cases/healthcare/"),
            ("Technology", "/use-cases/technology/"),
            ("Manufacturing", "/use-cases/manufacturing/"),
            ("Food & beverage", "/use-cases/food-and-beverage/"),
            ("Consulting", "/use-cases/consulting/"),
            ("Retail & Ecommerce", "/use-cases/retail/"),
            ("Energy & Utilities", "/use-cases/energy-and-utilities/"),
            ("Construction", "/use-cases/construction/"),
            (
                "Transportation & Logistics",
                "/use-cases/transportation-and-logistics/",
            ),
        ),
    ),
    (
        "Developers",
        (
            ("Documentation", "/docs/"),
            ("Agent Toolkit", "/docs/ai/integrations/agent-toolkit/"),
            ("Templates", "/templates/"),
            ("Changelog", CHANGELOG_URL),
        ),
    ),
    (
        "Compare",
        (
            ("From no-code tools", "/compare/no-code/"),
            ("From other frameworks", "/compare/frameworks/"),
            ("From other AI tools", "/compare/other-ai-tools/"),
        ),
    ),
    (
        _LEGAL,
        (
            ("Privacy policy", "https://build.reflex.dev/privacy-policy"),
            ("Terms of service", "https://build.reflex.dev/terms-of-use"),
        ),
    ),
    (
        "Resources",
        (
            ("Blog", "/blog/"),
            ("Plan your first workflow", "/resources/first-workflow/"),
            ("FAQ", "/faq/"),
        ),
    ),
    (
        "Company",
        (
            ("About", "/about/"),
            ("Customer stories", "/customers/"),
            ("Partners", "/partners/"),
            ("Press", "/press/"),
            ("Brand kit", "/brand/"),
            ("Careers", JOBS_BOARD_URL),
        ),
    ),
    (
        "Trust",
        (("Security", "/security/"), ("System status", STATUS_WEB_URL)),
    ),
)
_SOCIAL: FooterLinks = (
    ("X", "https://x.com/getreflex"),
    ("LinkedIn", LINKEDIN_URL),
    ("Discord", DISCORD_URL),
    ("GitHub", GITHUB_ORG_URL),
)


def _footer_link(text: str, href: str) -> rx.Component:
    """Render a footer link, opening other sites in a new tab.

    Args:
        text: Visible link text.
        href: Marketing path or absolute URL.

    Returns:
        A native link outside the docs router.
    """
    if href.startswith("/"):
        href = f"{REFLEX_URL.rstrip('/')}{href}"
    if href.startswith(REFLEX_URL):
        return rx.el.elements.a(text, href=href)
    return rx.el.elements.a(
        text,
        href=href,
        aria_label=f"{text} (opens in a new tab)",
        target="_blank",
        rel="noopener noreferrer",
    )


def _copyright(class_name: str) -> rx.Component:
    """Render the copyright line.

    Args:
        class_name: Class that places the line at one page width.

    Returns:
        The copyright line.
    """
    return rx.el.p(
        f"Reflex © {datetime.now().year} Pynecone, Inc.",
        class_name=f"dl-copyright {class_name}",
    )


def _column(heading: str, links: FooterLinks) -> rx.Component:
    """Render a labelled group of footer links.

    Args:
        heading: Group name.
        links: Link text and destinations.

    Returns:
        A navigation landmark.
    """
    legal = heading == _LEGAL
    return rx.el.nav(
        rx.el.h2(heading),
        *[_footer_link(text, href) for text, href in links],
        *([cookie_preferences(), _copyright("dl-copyright-column")] if legal else []),
        aria_label=f"{heading} footer links",
    )


def _newsletter() -> rx.Component:
    """Render the newsletter signup using the existing signup state.

    Returns:
        The signup form, or its confirmation.
    """
    return rx.el.div(
        rx.el.h2("Get updates"),
        rx.cond(
            IndexState.signed_up,
            rx.el.div(
                rx.el.p("Thanks for subscribing!", role="status"),
                rx.el.button(
                    "Use another email address",
                    type="button",
                    on_click=IndexState.signup_for_another_user,
                ),
                class_name="dl-signed-up",
            ),
            rx.el.form(
                rx.el.label(
                    "Email address",
                    html_for="footer-newsletter-email",
                    class_name="sr-only",
                ),
                rx.el.div(
                    rx.el.input(
                        id="footer-newsletter-email",
                        name="input_email",
                        type="email",
                        required=True,
                        auto_complete="email",
                        placeholder="Email",
                    ),
                    rx.el.button(
                        line_icon(ARROW, 16),
                        type="submit",
                        aria_label="Subscribe to updates",
                        title="Subscribe to updates",
                    ),
                    class_name="dl-newsletter-field",
                ),
                on_submit=IndexState.signup,
            ),
        ),
        class_name="dl-newsletter",
    )


def _status() -> rx.Component:
    """Render the live service status.

    Returns:
        A link to the status page.
    """

    def label(text: str, tone: str) -> rx.Component:
        """Render one service state.

        Args:
            text: Visible status.
            tone: Status color name.

        Returns:
            A colored dot and its text.
        """
        return rx.el.span(rx.el.i(aria_hidden=True), text, data_tone=tone)

    return rx.el.elements.a(
        rx.match(
            StatusState.status,
            ("Warning", label("Some servers are unavailable.", "warning")),
            ("Critical", label("All servers are down.", "error")),
            label("All systems normal.", "success"),
        ),
        rx.el.span(" (opens in a new tab)", class_name="sr-only"),
        href=STATUS_WEB_URL,
        target="_blank",
        rel="noopener noreferrer",
        class_name="dl-status",
    )


def _home_link() -> rx.Component:
    """Render the Reflex wordmark for the current theme.

    Returns:
        A link to the marketing homepage.
    """
    return rx.el.elements.a(
        *[
            rx.image(
                src=f"{REFLEX_ASSETS_CDN}logos/{mode}/reflex.svg",
                alt="Reflex home",
                custom_attrs=WORDMARK_SIZE,
                class_name=visibility,
            )
            for mode, visibility in (
                ("light", "block dark:hidden"),
                ("dark", "hidden dark:block"),
            )
        ],
        href=REFLEX_URL,
        class_name="dl-footer-home",
    )


def landing_footer() -> rx.Component:
    """Render the footer directory, signup, status, and theme control.

    Returns:
        The homepage footer.
    """
    return rx.el.footer(
        rx.el.div(
            rx.el.div(
                *[_column(heading, links) for heading, links in _COLUMNS],
                rx.el.div(
                    _column("Social", _SOCIAL),
                    _newsletter(),
                    class_name="dl-footer-last",
                ),
                class_name="dl-footer-columns",
            ),
            _home_link(),
            rx.el.div(
                _status(),
                dark_mode_toggle(),
                class_name="dl-footer-controls",
            ),
            _copyright("dl-copyright-end"),
            class_name="dl-text",
        ),
        class_name="dl-footer dl-divider",
    )
