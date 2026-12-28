"""Keep optional scripts inert until the visitor's preference is resolved."""

import json
from pathlib import Path

import reflex as rx


class CookieBanner(rx.Component):
    """Client-side preferences panel shared by all routes."""

    library = "$/public/cookie-banner"
    tag = "CookieBanner"


def cookie_preferences() -> rx.Component:
    """Render the footer control.

    Returns:
        A keyboard-accessible button that reopens the panel.
    """
    return rx.el.button(
        "Cookie Preferences",
        type="button",
        custom_attrs={"data-cookie-settings": ""},
        class_name="cursor-pointer text-sm text-muted-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
    )


def consent_head(*trackers: rx.Component) -> list[rx.Component]:
    """Gate inline code and external downloads, including wrapped scripts.

    Args:
        trackers: Optional trackers in registration order. External downloads run asynchronously.

    Returns:
        The first-party bootstrap followed by deferred modules.

    Raises:
        ValueError: If a tracker cannot safely be deferred.
    """
    bootstrap = Path(__file__).resolve().parents[1] / "assets" / "cookie-consent.js"
    head = [rx.el.script(bootstrap.read_text(encoding="utf-8"))]
    for tracker in trackers:
        source = tracker
        if source.tag == "Helmet" and len(source.children) == 1:
            source = source.children[0]
        src = getattr(getattr(source, "src", None), "_var_value", None)
        if source.tag == "script" and isinstance(src, str) and src:
            # These native props are separate from custom_attrs. Never silently
            # discard a security policy or change the execution mode.
            if any(
                getattr(source, prop, None) is not None
                for prop in (
                    "integrity",
                    "cross_origin",
                    "referrer_policy",
                    "type",
                    "defer",
                )
            ):
                msg = "Unsupported external tracker attributes"
                raise ValueError(msg)
            # Even an inert script with a src risks a speculative download.
            # The download is large, so it waits until the page has its own files.
            code = (
                "const load = () => {\n"
                "if (window.__reflexCookieConsent.mode !== 'all') return;\n"
                "const script = document.createElement('script');\n"
                "script.async = true;\n"
                f"script.src = {json.dumps(src)};\n"
                f"for (const [k,v] of Object.entries({json.dumps(source.custom_attrs)})) "
                "script.setAttribute(k,v);\n"
                "document.head.appendChild(script);\n"
                "};\n"
                "const later = () => setTimeout(() => window.requestIdleCallback "
                "? requestIdleCallback(load, { timeout: 2000 }) : load(), 1000);\n"
                "if (document.readyState === 'complete') later();\n"
                "else window.addEventListener('load', later, { once: true });"
            )
        elif source.tag == "script" and len(source.children) == 1:
            code = getattr(
                getattr(source.children[0], "contents", None), "_var_value", None
            )
        else:
            code = None
        if not isinstance(code, str):
            msg = "Unsupported optional tracker"
            raise ValueError(msg)
        head.append(
            rx.el.script(
                "window.__reflexCookieConsent?.whenAccepted(() => {\n" + code + "\n});",
                type="module",
            )
        )
    return head
