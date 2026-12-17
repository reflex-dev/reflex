"""Test plugins adding head components (#8296)."""

import reflex as rx
from reflex.plugins import Plugin


class HeadPluginA(Plugin):
    """Blocking external script + inline script + meta + link."""

    def get_head_components(self, **context):
        return [
            rx.el.script(src="/runtime-config.js"),
            rx.el.script(
                "window.__order = (window.__order || []).concat('pluginA-inline'); "
                "window.__pluginAModulesSeen = document.querySelectorAll('script[type=module]').length;"
            ),
            rx.el.meta(name="plugin-a", content="A"),
            rx.el.link(rel="preconnect", href="https://example.invalid"),
        ]


class HeadPluginB(Plugin):
    """Second plugin, ordering check."""

    def get_head_components(self, **context):
        return [
            rx.el.meta(name="plugin-b", content="B"),
            rx.el.script("window.__order = (window.__order || []).concat('pluginB-inline');"),
        ]


class StatefulHeadPlugin(Plugin):
    """Returns a state-dependent component (should error or work?)."""

    def get_head_components(self, **context):
        from bpc.bpc import State

        return [rx.el.meta(name="stateful", content=State.counter.to_string())]
