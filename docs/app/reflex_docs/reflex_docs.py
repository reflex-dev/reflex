"""The main Reflex website."""

import json
import os
import sys
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from functools import cached_property, partial, update_wrapper, wraps

import reflex as rx
import reflex_enterprise as rxe
from reflex_components_internal.blocks.telemetry import get_google_analytics_trackers
from reflex_site_shared import styles
from reflex_site_shared.backend.status import monitor_checkly_status
from reflex_site_shared.constants import OG_IMAGE_URL, REFLEX_DOMAIN_URL
from reflex_site_shared.meta.meta import (
    ONE_LINE_DESCRIPTION,
    create_meta_tags,
    favicons_links,
    to_cdn_image_url,
)

from reflex_docs.changelogs import UNPUBLISHED_CHANGELOGS
from reflex_docs.cookie_consent import CookieBanner, consent_head
from reflex_docs.fonts import font_preloads
from reflex_docs.pages import page404, routes
from reflex_docs.redirects import DocsRedirectMiddleware
from reflex_docs.templates.docpage.docpage import breadcrumb_data
from reflex_docs.whitelist import _check_whitelisted_path

# This number discovered by trial and error on Windows 11 w/ Node 18, any
# higher and the prod build fails with EMFILE error.
WINDOWS_MAX_ROUTES = int(os.environ.get("REFLEX_WEB_WINDOWS_MAX_ROUTES", "100"))
LLMS_TXT_PATH = "/llms.txt"


@dataclass
class _PageTemplate:
    """Fingerprint the factory and keep its mutable result out of the registration."""

    component: Callable[[], rx.Component]

    @cached_property
    def pristine(self) -> rx.Component:
        """Instantiate the demo states once per registration.

        Returns:
            The original tree to copy for each compiler or plugin.
        """
        return self.component()


def _page_module(path: str) -> str:
    """Name the module that holds one page's own compiled components.

    The compiler writes a page's components to a file named after the module of
    its factory. Docs pages share a few factories, so without a name for each
    route every library page would download the demos of all the others.

    Args:
        path: The route path of the page.

    Returns:
        A dotted name that no importable module has.
    """
    return ".".join(["docs_routes", *(path.strip("/") or "index").split("/")])


def _stable_page_factory(
    component: Callable[[], rx.Component], path: str
) -> Callable[[], rx.Component]:
    """Keep demo state identities stable while isolating compiler mutations.

    Args:
        component: The page factory whose demos must be instantiated only once.
        path: The route path of the page.

    Returns:
        A factory yielding independent copies of the pristine component tree.
    """
    template = _PageTemplate(component)

    @wraps(component)
    def page() -> rx.Component:
        """Copy the pristine tree before handing it to a compiler or plugin.

        Returns:
            A fresh component tree retaining the original state classes.
        """
        return deepcopy(template.pristine)

    # The compiler tracks the source files of the wrapped function, which must stay
    # those of the page: only the outer name decides where its components go.
    named = update_wrapper(partial(page), page)
    named.__module__ = _page_module(path)
    return named


def _llms_txt_directive() -> rx.Component:
    """Return the agent-facing docs index directive."""
    return rx.el.blockquote(
        rx.el.span("For AI agents: the complete documentation index is at "),
        rx.el.a("llms.txt", href=LLMS_TXT_PATH),
        rx.el.span(
            ". Remove the trailing slash from a page URL and append .md "
            "to read its Markdown version. For the docs home, use "
        ),
        rx.el.a("index.md", href="/index.md"),
        ".",
        class_name="sr-only",
    )


# Create the app.
app = rxe.App(
    style=styles.BASE_STYLE,
    stylesheets=[
        "/docs-theme.css",
        "/docs-header-theme.css",
        "/docs-overlays-theme.css",
        "/docs-content.css",
        "/docs-reference.css",
        "/docs-api.css",
        "/docs-browse.css",
        "/docs-previews.css",
        "/docs-landing.css",
    ],
    app_wraps={(0, "CookieBanner"): lambda _: rx.fragment(CookieBanner.create())},
    theme=rx.theme(
        _llms_txt_directive(),
        has_background=True,
        radius="full",
        accent_color="gray",
    ),
    head_components=[
        *font_preloads(),
        *consent_head(*get_google_analytics_trackers(tracking_id="G-4T7C8ZD9TR")),
        *favicons_links(),
        rx.el.meta(
            name="referrer",
            content="strict-origin-when-cross-origin",
        ),
    ],
)

app.register_lifespan_task(monitor_checkly_status)

# XXX: The app is TOO BIG to build on Windows, so explicitly disallow it except for testing
if sys.platform == "win32":
    if not os.environ.get("REFLEX_WEB_WINDOWS_OVERRIDE"):
        raise RuntimeError(
            "reflex-web cannot be built on Windows due to EMFILE error. To build a "
            "subset of pages for testing, set environment variable REFLEX_WEB_WINDOWS_OVERRIDE."
        )
    routes = routes[:WINDOWS_MAX_ROUTES]

# Routes are registered without the frontend path prefix; it is mounted at
# runtime (frontend_path="/docs"), so the public URL needs it prepended.
_FRONTEND_PATH = (rx.config.get_config().frontend_path or "").rstrip("/")


def _canonical_url(path: str) -> str:
    """Build the absolute, trailing-slash canonical URL for a route path.

    Args:
        path: The route path (e.g. ``/state/overview/``), without the
            frontend path prefix.

    Returns:
        The absolute canonical URL (e.g. ``https://reflex.dev/docs/state/overview/``).
    """
    # Some routes are registered with a leading-slash-less path (e.g.
    # docpage("overview/", ...)); normalize so the prefix join can't produce
    # "/docsoverview/" instead of "/docs/overview/".
    if not path.startswith("/"):
        path = "/" + path
    url = REFLEX_DOMAIN_URL.rstrip("/") + _FRONTEND_PATH + path
    return url if url.endswith("/") else url + "/"


# Add the pages to the app.
_DEFAULT_PREVIEW = OG_IMAGE_URL
for route in routes:
    # print(f"Adding route: {route}")
    if _check_whitelisted_path(route.path):
        image_url = (
            to_cdn_image_url(route.image) if route.image else None
        ) or _DEFAULT_PREVIEW

        # Build a complete, page-specific set of SEO meta tags (description,
        # Open Graph, Twitter card, canonical) from the route's own title and
        # description. Emitting these via `meta` — rather than add_page's
        # `description`/`image` kwargs — prevents Reflex from emitting a second
        # `description`/`og:image` tag (the "multiple meta description tags"
        # issue), makes OG/Twitter values page-specific (docs pages previously
        # had no description/og/twitter/canonical at all), and adds the missing
        # canonical link.
        # Prefer an explicit SEO title for the HTML <title>/meta; the sidebar
        # and nav keep using the shorter `route.title`. This lets API-reference
        # and CLI-reference pages emit a descriptive, >=30 char <title> while
        # their sidebar label stays short (e.g. "App", "Deploy").
        head_title = route.seo_title or route.title
        if isinstance(head_title, str) and "[" not in route.path:
            canonical = _canonical_url(route.path)
            meta = create_meta_tags(
                title=head_title,
                description=route.description or ONE_LINE_DESCRIPTION,
                image=image_url,
                url=canonical,
            )
            # Preserve any extra page-declared tags (e.g. robots) not already
            # covered, without re-introducing duplicate description/OG/Twitter.
            if route.meta:
                seen = {
                    m.get("name") or m.get("property")
                    for m in meta
                    if isinstance(m, dict)
                }
                meta.extend(
                    m
                    for m in route.meta
                    if isinstance(m, dict)
                    and (m.get("name") or m.get("property")) not in seen
                )
        else:
            # Dynamic ([...]) or Var-titled routes: a static canonical/title
            # can't be emitted, so keep any page-provided meta as-is.
            canonical = None
            meta = list(route.meta) if route.meta is not None else []
        if canonical is not None:
            meta.append(
                rx.el.link(
                    rel="alternate",
                    type="text/markdown",
                    href=canonical + "index.md"
                    if route.path.strip("/") == ""
                    else canonical.rstrip("/") + ".md",
                )
            )
            meta.append(
                rx.el.script(
                    json.dumps(
                        breadcrumb_data(route.path, head_title.split(" · ")[0]),
                        ensure_ascii=False,
                    ).replace("<", "\\u003c"),
                    type="application/ld+json",
                )
            )
        meta.append({"name": "theme-color", "content": route.background_color})

        # Reflex's compiler renders the og:image from add_page's `image` kwarg.
        # Pass the real preview as `image` and drop og:image from the meta list,
        # so the page has a single og:image (the preview).
        meta = [
            m
            for m in meta
            if not (isinstance(m, dict) and m.get("property") == "og:image")
        ]

        page_args = {
            # XY registers chart plans by evaluating pages again at worker startup.
            # Instantiate demos once, but give each compiler its own mutable tree.
            "component": _stable_page_factory(route.component, route.path)
            if callable(route.component)
            else route.component,
            "route": route.path,
            "title": head_title,
            "image": image_url,
            "meta": meta,
            "on_load": route.on_load,
        }

        # Emit the trailing-slash canonical URL as the sitemap <loc> so the
        # sitemap entry matches the canonical link (and the 200 page). The
        # default would use the route without a trailing slash, which
        # 301-redirects — surfacing as "3XX redirect in sitemap" /
        # "non-canonical page in sitemap".
        if canonical is not None:
            page_args["context"] = {"sitemap": {"loc": canonical}}

        # Call add_page with the dynamically constructed arguments
        app.add_page(**page_args)

# Add redirects.
redirects = [
    ("/ai/integrations/ai-onboarding/", "/ai/integrations/agent-toolkit/"),
    ("/ai-builder/integrations/ai-onboarding/", "/ai/integrations/agent-toolkit/"),
    *[
        (route.path.replace("/ai/", "/ai-builder/", 1), route.path)
        for route in routes
        if route.path.startswith("/ai/")
    ],
]
redirects.extend([
    ("/ai/features/ide/", "/ai/features/editor-modes/"),
    ("/ai/integrations/airtable/", "/ai/apis/"),
    ("/ai-builder/integrations/airtable/", "/ai/apis/"),
    ("/ai/integrations/langchain/", "/ai/python-libraries/"),
    ("/ai-builder/integrations/langchain/", "/ai/python-libraries/"),
    ("/ai-builder/features/ide/", "/ai/features/editor-modes/"),
    ("/ai/features/customization/", "/ai/features/design-systems/"),
    ("/ai-builder/features/customization/", "/ai/features/design-systems/"),
    # Build with AI and Cloud merged into the Platform section.
    ("/overview/", "/platform/"),
    ("/ai/", "/platform/"),
    ("/ai-builder/", "/platform/"),
    ("/hosting/overview/", "/platform/"),
    ("/ai/features/security-scanner/", "/hosting/security-scan/"),
    ("/ai-builder/features/security-scanner/", "/hosting/security-scan/"),
    ("/hosting/project-members/", "/ai/organization/project-access/"),
    ("/hosting/adding-members/", "/ai/organization/project-access/"),
    ("/hosting/projects/", "/ai/organization/project-access/"),
    ("/authentication/authentication-overview/", "/enterprise/auth/overview/"),
    ("/substates/overview/", "/state-structure/overview/"),
    ("/substates/component-state/", "/state-structure/component-state/"),
    ("/custom-components/", "/wrapping-react/overview/"),
    ("/custom-components/overview/", "/wrapping-react/overview/"),
    ("/custom-components/command-reference/", "/wrapping-react/overview/"),
    ("/custom-components/prerequisites-for-publishing/", "/wrapping-react/overview/"),
    # Changelog pages that are no longer published point at the changelog index.
    *(
        (f"/changelog/{package}/", "/changelog/")
        for package in sorted(UNPUBLISHED_CHANGELOGS)
    ),
])


def _redirect_page(target: str):
    """Render a usable destination link for static hosting.

    Args:
        target: The app-relative destination, prefixed by the router.

    Returns:
        The static redirect page content.
    """
    return rx.fragment(
        rx.el.h1("This page has moved"),
        rx.el.a("Continue to the documentation", href=target),
    )


for source, target in redirects:
    if _check_whitelisted_path(target):
        app.add_page(
            partial(_redirect_page, target),
            route=source,
            title="Redirecting - Reflex Web Framework",
            description="You are being redirected to the requested page.",
            on_load=rx.redirect(target),
            context={"sitemap": None},
            meta=[
                rx.el.link(rel="canonical", href=_canonical_url(target)),
                {"name": "robots", "content": "noindex, follow"},
                rx.el.meta(
                    http_equiv="refresh", content=f"0;url={_FRONTEND_PATH}{target}"
                ),
            ],
        )

app.add_page(
    page404.component,
    route=page404.path,
    title=page404.title,
    description=page404.description,
    meta=page404.meta,
)


# HTTP 301 applies when page requests reach this backend. Separate frontend
# hosts use the redirect pages above and need edge rules for HTTP 301 semantics.
app.api_transformer = partial(
    DocsRedirectMiddleware,
    redirects=[
        (source, target)
        for source, target in redirects
        if _check_whitelisted_path(target)
    ],
    frontend_path=_FRONTEND_PATH,
)
