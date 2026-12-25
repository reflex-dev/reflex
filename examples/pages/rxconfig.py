"""Reflex configuration of the page-weight apps: PAGES_APP picks one."""

import os

import reflex as rx

APP = os.environ.get("PAGES_APP", "blank")
# The accent of every themed app: one, so a kitchen sink's CSS holds one scale.
ACCENT = "violet"


def _plugins(app: str) -> list[rx.plugins.Plugin]:
    """The plugins of an app.

    Args:
        app: The app's name.

    Returns:
        What `reflex init` writes for the blank app. The others keep the
        sitemap, which is on by default and ships no script, and add Radix
        Themes for the Radix kitchen sink, `UIPlugin` for the rx.ui apps, with
        UI SDK's look for `kitchen_sink_ui_sdk`, and nothing for the apps of
        plain elements.

    Raises:
        ValueError: When no app has that name.
    """
    if app == "blank":
        return [
            rx.plugins.SitemapPlugin(),
            rx.plugins.TailwindV4Plugin(),
            rx.plugins.RadixThemesPlugin(),
        ]
    sitemap = rx.plugins.SitemapPlugin()
    if app == "kitchen_sink_rx":
        return [
            sitemap,
            rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color=ACCENT)),
        ]
    if app in {"ui_button", "kitchen_sink_ui"}:
        return [sitemap, rx.plugins.UIPlugin(theme=rx.ui.Theme(accent_color=ACCENT))]
    if app == "kitchen_sink_ui_sdk":
        return [
            sitemap,
            rx.plugins.UIPlugin(
                theme=rx.ui.Theme(accent_color=ACCENT, look="ui-sdk"),
            ),
        ]
    if app in {"el_stateless", "el_stateful"}:
        return [sitemap]
    msg = f"PAGES_APP={app!r} names no app of examples/pages"
    raise ValueError(msg)


config = rx.Config(app_name=APP, plugins=_plugins(APP))
