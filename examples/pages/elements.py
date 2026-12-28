"""The page of the apps of plain elements: a product landing page in `rx.el`."""

import reflex as rx

FEATURES = (
    ("Fast", "Pages are prerendered and paint before any script runs."),
    ("Typed", "Props, styles and events are checked when the app compiles."),
    ("Small", "A page ships the code its components use, and nothing more."),
)
PLANS = (("Hobby", "$0", "One app, community support"), ("Team", "$20", "Ten apps"))


def landing(*actions: rx.Component) -> rx.Component:
    """A landing page: header, hero, features, pricing and footer.

    Args:
        *actions: What the hero holds under its text.

    Returns:
        The page.
    """
    return rx.el.div(
        rx.el.header(
            rx.el.nav(
                rx.el.a("Acme", href="/", style={"fontWeight": "700"}),
                rx.el.a("Docs", href="#docs"),
                rx.el.a("Pricing", href="#pricing"),
                style={"display": "flex", "gap": "24px", "padding": "16px 0"},
            ),
        ),
        rx.el.main(
            rx.el.section(
                rx.el.h1("Build web apps in pure Python", style={"fontSize": "48px"}),
                rx.el.p(
                    "Acme turns a Python module into a fast, accessible web app. "
                    "No JavaScript to write, no build to configure."
                ),
                *actions,
            ),
            rx.el.section(
                *(
                    rx.el.article(rx.el.h2(title), rx.el.p(text))
                    for title, text in FEATURES
                ),
                id="docs",
                style={"display": "grid", "gap": "16px"},
            ),
            rx.el.section(
                rx.el.table(
                    rx.el.thead(
                        rx.el.tr(rx.el.th("Plan"), rx.el.th("Price"), rx.el.th("Gets"))
                    ),
                    rx.el.tbody(
                        *(
                            rx.el.tr(rx.el.td(name), rx.el.td(price), rx.el.td(gets))
                            for name, price, gets in PLANS
                        )
                    ),
                ),
                id="pricing",
            ),
        ),
        rx.el.footer(rx.el.p("© Acme. Made with Reflex.")),
        style={"maxWidth": "960px", "margin": "0 auto", "fontFamily": "system-ui"},
    )
