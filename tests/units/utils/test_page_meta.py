"""Unit tests for server-side page metadata resolution and HTML injection."""

from __future__ import annotations

import functools
import gzip

from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

import reflex as rx
from reflex.app import UnevaluatedPage
from reflex.utils.page_meta import (
    inject_html_meta,
    page_has_dynamic_meta,
    resolve_page_html_meta,
)
from reflex.utils.precompressed_staticfiles import PrecompressedStaticFiles


def test_page_has_dynamic_meta():
    """Detect static vs Var-backed metadata on UnevaluatedPage."""

    class MetaState(rx.State):
        title: str = "Dynamic"
        image: str = "/img.png"

    static_page = UnevaluatedPage(
        component=rx.text("hi"),
        route="/static",
        title="Static",
        description="Static desc",
        image="/static.png",
        meta=[{"name": "author", "content": "Reflex"}],
    )
    assert page_has_dynamic_meta(static_page) is False

    assert (
        page_has_dynamic_meta(
            UnevaluatedPage(
                component=rx.text("hi"),
                route="/dyn-title",
                title=MetaState.title,
            )
        )
        is True
    )
    assert (
        page_has_dynamic_meta(
            UnevaluatedPage(
                component=rx.text("hi"),
                route="/dyn-image",
                image=MetaState.image,
            )
        )
        is True
    )
    assert (
        page_has_dynamic_meta(
            UnevaluatedPage(
                component=rx.text("hi"),
                route="/dyn-meta",
                meta=[{"name": "og:image", "content": MetaState.image}],
            )
        )
        is True
    )
    assert (
        page_has_dynamic_meta(
            UnevaluatedPage(
                component=rx.text("hi"),
                route="/dyn-fstr",
                title=f"Post: {MetaState.title}",
            )
        )
        is True
    )


def test_inject_html_meta_replaces_404_fallback_and_escapes():
    """Fallback 404 title and description are replaced and values are HTML-escaped."""
    fallback_html = (
        "<!doctype html><html><head>"
        '<meta charSet="utf-8"/>'
        "<title>404: Page not found</title>"
        '<meta content="The page was not found" name="description"/>'
        "</head><body><div id='root'></div></body></html>"
    )
    updated = inject_html_meta(
        fallback_html,
        title='Article "Hello" & <World>',
        description=None,
        image="https://example.com/og.png?a=1&b=2",
        meta_tags=[
            {"name": "og:image", "content": "https://example.com/og.png?a=1&b=2"},
            {"name": "title", "content": "Article Title"},
        ],
        is_fallback=True,
    )
    assert updated == (
        "<!doctype html><html><head>"
        '<meta charSet="utf-8"/>'
        "<title>Article &quot;Hello&quot; &amp; &lt;World&gt;</title>"
        '<meta property="og:image" content="https://example.com/og.png?a=1&amp;b=2"/>'
        '<meta name="og:image" content="https://example.com/og.png?a=1&amp;b=2"/>'
        '<meta name="title" content="Article Title"/></head>'
        "<body><div id='root'></div></body></html>"
    )


def test_dynamic_route_initial_html_has_on_load_metadata(tmp_path):
    """Dynamic route HTTP GET resolves on_load state metadata into initial HTML."""

    class ArticleState(rx.State):
        name: str = ""
        image: str = ""
        summary: str = ""

        @rx.event
        async def load_page(self):
            slug = self.router.page.params.get("slug", "")
            self.name = f"Article: {slug}"
            self.image = f"https://cdn.example.com/{slug}.png"
            self.summary = f"Summary for {slug}"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Article"),
        route="/page/[slug]/",
        title=ArticleState.name,
        description=ArticleState.summary,
        image=ArticleState.image,
        on_load=ArticleState.load_page,
        meta=[
            {"name": "og:image", "content": ArticleState.image},
            {"name": "title", "content": ArticleState.name},
        ],
    )
    app.add_page(
        lambda: rx.text("Static"),
        route="/about",
        title="About Us",
        description="About description",
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head>"
        "<title>404: Page not found</title>"
        '<meta name="description" content="The page was not found"/>'
        "</head><body>404</body></html>",
        encoding="utf-8",
    )
    about_dir = tmp_path / "about"
    about_dir.mkdir()
    about_html = (
        "<!doctype html><html><head>"
        "<title>About Us</title>"
        '<meta name="description" content="About description"/>'
        "</head><body>About</body></html>"
    )
    (about_dir / "index.html").write_text(about_html, encoding="utf-8")

    dynamic_meta_routes = frozenset(
        route
        for route, page in app._unevaluated_pages.items()
        if page_has_dynamic_meta(page)
    )
    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: (
            is_fallback or route in dynamic_meta_routes
        ),
    )
    asgi = Starlette(routes=[Mount("/", app=static_app)])
    client = TestClient(asgi)

    resp = client.get("/page/hello-reflex/")
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Article: hello-reflex</title>"
        '<meta name="description" content="Summary for hello-reflex"/>'
        '<meta property="og:image" content="https://cdn.example.com/hello-reflex.png"/>'
        '<meta name="og:image" content="https://cdn.example.com/hello-reflex.png"/>'
        '<meta name="title" content="Article: hello-reflex"/>'
        "</head><body>404</body></html>"
    )

    static_resp = client.get("/about/")
    assert static_resp.status_code == 200
    assert static_resp.text == about_html

    missing_resp = client.get("/does-not-exist")
    assert missing_resp.status_code == 404
    assert "<title>404: Page not found</title>" in missing_resp.text


def test_static_route_with_dynamic_meta_and_gzip_sidecar(tmp_path):
    """Static route with Var metadata updates prerendered HTML even with .gz sidecar."""

    class BlogState(rx.State):
        headline: str = "Default Headline"

        @rx.event
        def load_blog(self):
            self.headline = "Live Headline"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Blog"),
        route="/blog",
        title=f"Blog - {BlogState.headline}",
        on_load=BlogState.load_blog,
    )

    blog_dir = tmp_path / "blog"
    blog_dir.mkdir()
    prerendered = (
        "<!doctype html><html><head>"
        "<title>Blog - Default Headline</title>"
        "</head><body>Blog</body></html>"
    )
    (blog_dir / "index.html").write_text(prerendered, encoding="utf-8")
    (blog_dir / "index.html.gz").write_bytes(gzip.compress(prerendered.encode("utf-8")))

    dynamic_meta_routes = frozenset(
        route
        for route, page in app._unevaluated_pages.items()
        if page_has_dynamic_meta(page)
    )
    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=["gzip"],
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: (
            is_fallback or route in dynamic_meta_routes
        ),
    )
    asgi = Starlette(routes=[Mount("/", app=static_app)])
    client = TestClient(asgi)

    resp = client.get("/blog/", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Blog - Live Headline</title>"
        "</head><body>Blog</body></html>"
    )


def test_failing_on_load_falls_back_gracefully(tmp_path):
    """A failing on_load handler logs and falls back to default/static metadata."""

    class BrokenState(rx.State):
        title: str = "Fallback Title"

        @rx.event
        def load_broken(self):
            msg = "DB unavailable"
            raise RuntimeError(msg)

    app = rx.App()
    app.add_page(
        lambda: rx.text("Broken"),
        route="/item/[id]",
        title=BrokenState.title,
        on_load=BrokenState.load_broken,
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head><title>404: Page not found</title></head><body>404</body></html>",
        encoding="utf-8",
    )

    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: is_fallback,
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))
    resp = client.get("/item/42")
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Fallback Title</title>"
        "</head><body>404</body></html>"
    )


def test_head_requests_for_dynamic_and_var_static_routes(tmp_path):
    """HEAD requests resolve metadata and return accurate Content-Length with empty body."""

    class HeadState(rx.State):
        title: str = "Default"

        @rx.event
        def load_item(self):
            slug = self.router.page.params.get("slug", "")
            self.title = f"Dynamic Head: {slug}"

        @rx.event
        def load_blog(self):
            self.title = "Static Route Live Head"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Item"),
        route="/items/[slug]",
        title=HeadState.title,
        on_load=HeadState.load_item,
    )
    app.add_page(
        lambda: rx.text("Blog"),
        route="/blog",
        title=HeadState.title,
        on_load=HeadState.load_blog,
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head><title>404: Page not found</title></head><body>404</body></html>",
        encoding="utf-8",
    )
    blog_dir = tmp_path / "blog"
    blog_dir.mkdir()
    (blog_dir / "index.html").write_text(
        "<!doctype html><html><head><title>Default</title></head><body>Blog</body></html>",
        encoding="utf-8",
    )

    dynamic_meta_routes = frozenset(
        route
        for route, page in app._unevaluated_pages.items()
        if page_has_dynamic_meta(page)
    )
    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: (
            is_fallback or route in dynamic_meta_routes
        ),
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))

    get_dyn = client.get("/items/alpha")
    head_dyn = client.head("/items/alpha")
    assert head_dyn.status_code == 200
    assert head_dyn.content == b""
    assert head_dyn.headers["cache-control"] == "no-store"
    assert int(head_dyn.headers["content-length"]) == len(get_dyn.content)

    get_static = client.get("/blog/")
    head_static = client.head("/blog/")
    assert head_static.status_code == 200
    assert head_static.content == b""
    assert head_static.headers["cache-control"] == "no-store"
    assert int(head_static.headers["content-length"]) == len(get_static.content)


def test_conditional_get_bypasses_304_only_for_dynamic_meta_routes(tmp_path):
    """If-None-Match and If-Modified-Since cannot return 304 for transformed routes."""

    class ConditionalState(rx.State):
        title: str = "Initial"

        @rx.event
        def load_live(self):
            self.title = "Updated Live Title"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Live"),
        route="/live",
        title=ConditionalState.title,
        on_load=ConditionalState.load_live,
    )
    app.add_page(
        lambda: rx.text("Plain"),
        route="/plain",
        title="Plain Static Title",
    )

    for route_dir, html_body in (
        (
            tmp_path / "live",
            "<!doctype html><html><head><title>Initial</title></head><body>Live</body></html>",
        ),
        (
            tmp_path / "plain",
            "<!doctype html><html><head><title>Plain Static Title</title></head><body>Plain</body></html>",
        ),
    ):
        route_dir.mkdir()
        (route_dir / "index.html").write_text(html_body, encoding="utf-8")

    # Obtain ETag and Last-Modified from a bare StaticFiles instance for comparison.
    bare_client = TestClient(
        Starlette(
            routes=[
                Mount("/", app=PrecompressedStaticFiles(directory=tmp_path, html=True))
            ]
        )
    )
    live_stat_resp = bare_client.get("/live/")
    plain_stat_resp = bare_client.get("/plain/")

    dynamic_meta_routes = frozenset(
        route
        for route, page in app._unevaluated_pages.items()
        if page_has_dynamic_meta(page)
    )
    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: (
            is_fallback or route in dynamic_meta_routes
        ),
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))

    etag_resp = client.get(
        "/live/", headers={"If-None-Match": live_stat_resp.headers["etag"]}
    )
    assert etag_resp.status_code == 200
    assert etag_resp.headers["cache-control"] == "no-store"
    assert etag_resp.text == (
        "<!doctype html><html><head>"
        "<title>Updated Live Title</title>"
        "</head><body>Live</body></html>"
    )

    mod_resp = client.get(
        "/live/",
        headers={"If-Modified-Since": live_stat_resp.headers["last-modified"]},
    )
    assert mod_resp.status_code == 200
    assert mod_resp.text == etag_resp.text

    # Static-only route preserves normal 304 conditional caching.
    plain_304_etag = client.get(
        "/plain/", headers={"If-None-Match": plain_stat_resp.headers["etag"]}
    )
    assert plain_304_etag.status_code == 304

    plain_304_mod = client.get(
        "/plain/",
        headers={"If-Modified-Since": plain_stat_resp.headers["last-modified"]},
    )
    assert plain_304_mod.status_code == 304


def test_inject_html_meta_preserves_duplicate_property_and_name_entries():
    """Multiple meta entries with identical property or name are preserved."""
    fallback_html = (
        "<!doctype html><html><head>"
        "<title>404: Page not found</title>"
        '<meta property="article:tag" content="stale-tag"/>'
        '<meta name="citation_author" content="Stale Author"/>'
        "</head><body></body></html>"
    )
    updated = inject_html_meta(
        fallback_html,
        title="Post",
        meta_tags=[
            {"property": "article:tag", "content": "python"},
            {"property": "article:tag", "content": "reflex"},
            {"name": "citation_author", "content": "Alice"},
            {"name": "citation_author", "content": "Bob"},
        ],
        is_fallback=True,
    )
    assert updated == (
        "<!doctype html><html><head>"
        "<title>Post</title>"
        '<meta property="article:tag" content="python"/>'
        '<meta property="article:tag" content="reflex"/>'
        '<meta name="citation_author" content="Alice"/>'
        '<meta name="citation_author" content="Bob"/>'
        "</head><body></body></html>"
    )


def test_optional_catchall_computed_var_and_unsupported_var_fallback(tmp_path):
    """Optional/catch-all params, computed @rx.var, and unsupported Vars behave cleanly."""

    class DocsState(rx.State):
        flag: bool = True

        @rx.var
        def doc_title(self) -> str:
            section = self.router.page.params.get("section", "overview")
            return f"Docs: {section}"

        @rx.var
        def splat_title(self) -> str:
            splat = self.router.page.params.get("splat", [])
            return f"Files: {'/'.join(splat)}" if splat else "Files: root"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Docs"),
        route="/docs/[[section]]",
        title=DocsState.doc_title,
        description=rx.cond(DocsState.flag, "A", "B"),
    )
    app.add_page(
        lambda: rx.text("Files"),
        route="/files/[[...splat]]",
        title=DocsState.splat_title,
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head><title>404: Page not found</title></head><body>404</body></html>",
        encoding="utf-8",
    )

    dynamic_meta_routes = frozenset(
        route
        for route, page in app._unevaluated_pages.items()
        if page_has_dynamic_meta(page)
    )
    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: (
            is_fallback or route in dynamic_meta_routes
        ),
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))

    opt_present = client.get("/docs/getting-started")
    assert opt_present.status_code == 200
    assert opt_present.text == (
        "<!doctype html><html><head>"
        "<title>Docs: getting-started</title>"
        "</head><body>404</body></html>"
    )

    opt_absent = client.get("/docs")
    assert opt_absent.status_code == 200
    assert opt_absent.text == (
        "<!doctype html><html><head>"
        "<title>Docs: overview</title>"
        "</head><body>404</body></html>"
    )

    splat_resp = client.get("/files/a/b/c")
    assert splat_resp.status_code == 200
    assert splat_resp.text == (
        "<!doctype html><html><head>"
        "<title>Files: a/b/c</title>"
        "</head><body>404</body></html>"
    )


def test_meta_overrides_description_and_image_when_template_lacks_tags():
    """page.meta overrides page.description and page.image deterministically without duplicates."""
    minimal_html = (
        "<!doctype html><html><head><title>Old</title></head><body></body></html>"
    )
    updated = inject_html_meta(
        minimal_html,
        title="New",
        description="Base Desc",
        image="https://example.com/base.png",
        meta_tags=[
            {"name": "description", "content": "Override Desc"},
            {"property": "og:image", "content": "https://example.com/override.png"},
            {"property": "article:tag", "content": "one"},
            {"property": "article:tag", "content": "two"},
        ],
    )
    assert updated == (
        "<!doctype html><html><head>"
        "<title>New</title>"
        '<meta name="description" content="Override Desc"/>'
        '<meta property="og:image" content="https://example.com/override.png"/>'
        '<meta property="article:tag" content="one"/>'
        '<meta property="article:tag" content="two"/>'
        "</head><body></body></html>"
    )


def test_inject_html_meta_ignores_head_close_and_tags_inside_script_and_comments():
    """</head>, <title>, and <meta> inside inline scripts or comments are not corrupted."""
    script_html = (
        "<!doctype html><html><head>"
        "<!-- <title>Comment Title</title> </head> -->"
        '<script>const x = "<title>Fake</title><meta name=\\"description\\" content=\\"fake\\"/></head>";</script>'
        "<title>Real Old</title>"
        "</head><body></body></html>"
    )
    updated = inject_html_meta(
        script_html,
        title="Real New",
        description="Real Desc",
    )
    assert updated == (
        "<!doctype html><html><head>"
        "<!-- <title>Comment Title</title> </head> -->"
        '<script>const x = "<title>Fake</title><meta name=\\"description\\" content=\\"fake\\"/></head>";</script>'
        "<title>Real New</title>"
        '<meta name="description" content="Real Desc"/>'
        "</head><body></body></html>"
    )


def test_on_load_chained_yielded_callback_and_timeout(tmp_path, monkeypatch):
    """Chained/yielded EventSpecs, EventCallbacks, and timeouts are handled safely."""
    import asyncio

    from reflex.utils import page_meta

    class ChainState(rx.State):
        title: str = "Fallback"

        @rx.event
        def step_one(self):
            yield ChainState.step_two

        @rx.event
        def step_two(self):
            self.title = "Chained Title"

        @rx.event
        async def slow_load(self):
            await asyncio.sleep(1.0)
            self.title = "Should Not Complete"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Chain"),
        route="/chain",
        title=ChainState.title,
        on_load=ChainState.step_one,
    )
    app.add_page(
        lambda: rx.text("Slow"),
        route="/slow",
        title=ChainState.title,
        on_load=ChainState.slow_load,
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head><title>404: Page not found</title></head><body>404</body></html>",
        encoding="utf-8",
    )

    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: True,
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))

    chain_resp = client.get("/chain")
    assert chain_resp.status_code == 200
    assert chain_resp.text == (
        "<!doctype html><html><head>"
        "<title>Chained Title</title>"
        "</head><body>404</body></html>"
    )

    monkeypatch.setattr(page_meta, "_META_ON_LOAD_TIMEOUT_SECONDS", 0.05)
    slow_resp = client.get("/slow")
    assert slow_resp.status_code == 200
    assert slow_resp.text == (
        "<!doctype html><html><head>"
        "<title>Fallback</title>"
        "</head><body>404</body></html>"
    )
