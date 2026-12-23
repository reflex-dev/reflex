import reflex as rx

from reflex_docs.pages.docs import hosting as hosting_page
from reflex_docs.pages.docs_landing.views.layout import SECTION, section_heading
from reflex_docs.pages.docs_landing.views.link_item import link_item


def hosting_section() -> rx.Component:
    return rx.el.section(
        section_heading(
            "Deploy",
            "Publish your app on Reflex, configure its environment, and monitor it after launch.",
        ),
        rx.el.div(
            link_item(
                "CloudServerIcon",
                "Deployment",
                "Deploy a Python app from the command line and get its public URL.",
                hosting_page.deploy_quick_start.path,
            ),
            link_item(
                "LockKeyIcon",
                "Secret Management",
                "Set environment variables and store API keys outside your code.",
                hosting_page.secrets_environment_vars.path,
                has_padding_left=True,
            ),
            link_item(
                "EyeIcon",
                "Observability",
                "Inspect runtime logs to diagnose errors in a deployed app.",
                hosting_page.logs.path,
            ),
            link_item(
                "CodeIcon",
                "Custom Domains",
                "Point a domain you own at your app and verify its DNS records.",
                hosting_page.custom_domains.path,
                has_padding_left=True,
            ),
            class_name="grid grid-cols-1 gap-4 lg:grid-cols-2",
        ),
        class_name=f"{SECTION} border-t border-border-subtle",
    )
