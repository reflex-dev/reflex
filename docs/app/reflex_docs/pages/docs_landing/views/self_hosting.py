import reflex as rx

from reflex_docs.pages.docs import hosting as hosting_page
from reflex_docs.pages.docs_landing.views.layout import SECTION, section_heading
from reflex_docs.pages.docs_landing.views.link_item import link_item


def self_hosting_section() -> rx.Component:
    return rx.el.section(
        section_heading(
            "Self-Hosting",
            "Run your app on your own infrastructure with Docker or Databricks Apps.",
        ),
        rx.el.div(
            link_item(
                "ServerStack01Icon",
                "Run a Reflex App in Docker",
                "Build and deploy Reflex apps in Docker containers.",
                hosting_page.self_hosting.path,
            ),
            link_item(
                "BrowserIcon",
                "Deploy to Databricks Apps",
                "Serve the frontend and backend on the port Databricks assigns.",
                hosting_page.databricks.path,
                has_padding_left=True,
            ),
            class_name="grid grid-cols-1 gap-4 lg:grid-cols-2",
        ),
        class_name=f"{SECTION} border-t border-border-subtle",
    )
