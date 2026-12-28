"""Unit tests for server-side page metadata resolution and HTML injection."""

from __future__ import annotations

import contextlib
import functools
import gzip
from collections.abc import Iterator

import pytest
from reflex_base.registry import RegistrationContext
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

import reflex as rx
import reflex.istate.dynamic as istate_dynamic
from reflex.app import UnevaluatedPage
from reflex.utils.page_meta import (
    inject_html_meta,
    page_has_dynamic_meta,
    resolve_page_html_meta,
)
from reflex.utils.precompressed_staticfiles import PrecompressedStaticFiles


@contextlib.contextmanager
def _snapshot_state_registries() -> Iterator[None]:
    """Snapshot and restore shared State, dynamic-arg, and RegistrationContext registries."""
    context = RegistrationContext.ensure_context()
    saved_app = context._app
    saved_base_states = dict(context.base_states)
    saved_substates = {
        name: set(substates) for name, substates in context.base_state_substates.items()
    }
    saved_event_handlers = dict(context.event_handlers)
    saved_decorated_pages = list(context.decorated_pages)

    saved_dynamic_keys = set(istate_dynamic.__dict__)

    saved_root_vars = dict(rx.State.vars)
    saved_root_computed_vars = dict(rx.State.computed_vars)
    saved_root_dynamic_args = set(rx.State._dynamic_route_arg_types())
    saved_root_attrs = {
        name: getattr(rx.State, name)
        for name in saved_root_dynamic_args
        if hasattr(rx.State, name)
    }

    tracking = [
        (
            state,
            dict(state.vars),
            {var: set(deps) for var, deps in state._var_dependencies.items()},
            set(state._potentially_dirty_states),
            set(state._always_dirty_substates),
        )
        for state in context.base_states.values()
    ]

    try:
        yield
    finally:
        context.base_states.clear()
        context.base_states.update(saved_base_states)

        for key in list(context.base_state_substates):
            if key not in saved_substates:
                del context.base_state_substates[key]
        for key, substates in saved_substates.items():
            target_set = context.base_state_substates.setdefault(key, set())
            target_set.clear()
            target_set.update(substates)

        context.event_handlers.clear()
        context.event_handlers.update(saved_event_handlers)

        context.decorated_pages[:] = saved_decorated_pages
        object.__setattr__(context, "_app", saved_app)

        added_dynamic_args = (
            set(rx.State._dynamic_route_arg_types()) - saved_root_dynamic_args
        )
        rx.State.vars.clear()
        rx.State.vars.update(saved_root_vars)
        rx.State.computed_vars.clear()
        rx.State.computed_vars.update(saved_root_computed_vars)
        for arg_name in added_dynamic_args:
            if hasattr(rx.State, arg_name):
                delattr(rx.State, arg_name)
        for arg_name, attr_val in saved_root_attrs.items():
            setattr(rx.State, arg_name, attr_val)

        for (
            state,
            state_vars,
            var_dependencies,
            potentially_dirty,
            always_dirty,
        ) in tracking:
            state.vars.clear()
            state.vars.update(state_vars)
            state._var_dependencies.clear()
            state._var_dependencies.update(var_dependencies)
            state._potentially_dirty_states.clear()
            state._potentially_dirty_states.update(potentially_dirty)
            state._always_dirty_substates.clear()
            state._always_dirty_substates.update(always_dirty)

        for key in list(istate_dynamic.__dict__):
            if key not in saved_dynamic_keys:
                delattr(istate_dynamic, key)


@pytest.fixture(autouse=True)
def isolate_state_registries() -> Iterator[None]:
    """Isolate process-wide State and dynamic-route registries around each test."""
    with _snapshot_state_registries():
        yield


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


def test_sync_handler_and_sync_generator_timeout_and_success(tmp_path, monkeypatch):
    """Sync handlers and sync generators run off-loop, honor timeouts, and resolve metadata."""
    import threading
    import time

    from reflex.utils import page_meta

    release_slow = threading.Event()

    class SyncState(rx.State):
        title: str = "Fallback"

        @rx.event
        def fast_sync(self):
            self.title = "Fast Sync Title"

        @rx.event
        def slow_sync(self):
            release_slow.wait(timeout=2.0)
            self.title = "Should Timeout Sync"

        @rx.event
        def fast_sync_gen(self):
            yield
            self.title = "Fast Sync Gen Title"

        @rx.event
        def slow_sync_gen(self):
            yield
            release_slow.wait(timeout=2.0)
            self.title = "Should Timeout Gen"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Fast"),
        route="/fast-sync",
        title=SyncState.title,
        on_load=SyncState.fast_sync,
    )
    app.add_page(
        lambda: rx.text("Slow"),
        route="/slow-sync",
        title=SyncState.title,
        on_load=SyncState.slow_sync,
    )
    app.add_page(
        lambda: rx.text("FastGen"),
        route="/fast-gen",
        title=SyncState.title,
        on_load=SyncState.fast_sync_gen,
    )
    app.add_page(
        lambda: rx.text("SlowGen"),
        route="/slow-gen",
        title=SyncState.title,
        on_load=SyncState.slow_sync_gen,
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

    try:
        fast_resp = client.get("/fast-sync")
        assert fast_resp.status_code == 200
        assert "<title>Fast Sync Title</title>" in fast_resp.text

        fast_gen_resp = client.get("/fast-gen")
        assert fast_gen_resp.status_code == 200
        assert "<title>Fast Sync Gen Title</title>" in fast_gen_resp.text

        monkeypatch.setattr(page_meta, "_META_ON_LOAD_TIMEOUT_SECONDS", 0.05)

        t0 = time.monotonic()
        slow_sync_resp = client.get("/slow-sync")
        elapsed_sync = time.monotonic() - t0
        assert slow_sync_resp.status_code == 200
        assert "<title>Fallback</title>" in slow_sync_resp.text
        assert elapsed_sync < 0.5

        t1 = time.monotonic()
        slow_gen_resp = client.get("/slow-gen")
        elapsed_gen = time.monotonic() - t1
        assert slow_gen_resp.status_code == 200
        assert "<title>Fallback</title>" in slow_gen_resp.text
        assert elapsed_gen < 0.5
    finally:
        release_slow.set()


def test_sync_meta_pool_propagates_and_isolates_contextvars(monkeypatch):
    """Sync metadata workers inherit their caller's ContextVar context."""
    import asyncio
    import contextvars

    from reflex.utils import page_meta

    request_id = contextvars.ContextVar("request_id", default="missing")

    async def run_with_context(value: str) -> str:
        token = request_id.set(value)
        try:
            acquired, result = await page_meta._run_in_meta_sync_pool(
                request_id.get,
                route="/context",
                label="contextvar-test",
            )
            assert acquired is True
            assert request_id.get() == value
            assert result == value
            assert result is not None
            return result
        finally:
            request_id.reset(token)

    async def run_concurrently():
        return await asyncio.gather(
            run_with_context("request-1"),
            run_with_context("request-2"),
        )

    results = asyncio.run(run_concurrently())

    assert results == ["request-1", "request-2"]
    assert request_id.get() == "missing"


def test_concurrent_blocking_sync_requests_and_capacity_exhaustion(
    tmp_path, monkeypatch
):
    """Concurrent sync handlers do not block the loop and fall back when capacity is full."""
    import asyncio
    import threading

    import httpx2

    from reflex.utils import page_meta

    started_count = 0
    started_lock = threading.Lock()
    all_started = threading.Event()
    release_workers = threading.Event()

    class PoolState(rx.State):
        title: str = "Pool Fallback"

        @rx.event
        def blocking_load(self):
            nonlocal started_count
            with started_lock:
                started_count += 1
                if started_count >= 2:
                    all_started.set()
            release_workers.wait(timeout=2.0)
            self.title = "Pool Completed"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Pool"),
        route="/pool/[id]",
        title=PoolState.title,
        on_load=PoolState.blocking_load,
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
    asgi = Starlette(routes=[Mount("/", app=static_app)])

    # Bound pool to 2 workers for deterministic capacity exhaustion testing.
    test_sem = threading.Semaphore(2)
    monkeypatch.setattr(page_meta, "_meta_sync_semaphore", test_sem)
    monkeypatch.setattr(page_meta, "_META_SYNC_MAX_WORKERS", 2)
    monkeypatch.setattr(page_meta, "_META_ON_LOAD_TIMEOUT_SECONDS", 1.0)

    async def _run_concurrent():
        transport = httpx2.ASGITransport(app=asgi)
        async with httpx2.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            # Launch 2 blocking requests that occupy both worker slots.
            t1 = asyncio.create_task(async_client.get("/pool/1"))
            t2 = asyncio.create_task(async_client.get("/pool/2"))
            await asyncio.to_thread(all_started.wait, 2.0)

            # A 3rd concurrent request hits exhausted capacity and falls back immediately.
            r3 = await async_client.get("/pool/3")
            assert r3.status_code == 200
            assert "<title>Pool Fallback</title>" in r3.text

            release_workers.set()
            r1, r2 = await asyncio.gather(t1, t2)
            assert r1.status_code == 200
            assert "<title>Pool Completed</title>" in r1.text
            assert r2.status_code == 200
            assert "<title>Pool Completed</title>" in r2.text

    try:
        asyncio.run(_run_concurrent())
    finally:
        release_workers.set()


def test_timeout_abandons_mutated_state_and_does_not_leak_permits(
    tmp_path, monkeypatch
):
    """Timed-out sync handler cannot expose partial state or leak semaphore permits."""
    import threading

    from reflex.utils import page_meta

    worker_started = threading.Event()
    release_worker = threading.Event()
    worker_finished = threading.Event()

    class TornState(rx.State):
        title: str = "Default Title"
        image: str = ""

        @rx.event
        def partial_then_block(self):
            self.title = "Partial Mutated Title"
            worker_started.set()
            release_worker.wait(timeout=2.0)
            self.image = "https://example.com/late.png"
            worker_finished.set()

    app = rx.App()
    app.add_page(
        lambda: rx.text("Torn"),
        route="/torn",
        title=TornState.title,
        image=TornState.image,
        on_load=TornState.partial_then_block,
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

    test_sem = threading.Semaphore(1)
    monkeypatch.setattr(page_meta, "_meta_sync_semaphore", test_sem)
    monkeypatch.setattr(page_meta, "_META_SYNC_MAX_WORKERS", 1)
    monkeypatch.setattr(page_meta, "_META_ON_LOAD_TIMEOUT_SECONDS", 0.05)

    try:
        resp1 = client.get("/torn")
        assert resp1.status_code == 200
        # Must not read "Partial Mutated Title" from the abandoned worker state.
        assert resp1.text == (
            "<!doctype html><html><head>"
            "<title>Default Title</title>"
            '<meta property="og:image" content=""/>'
            "</head><body>404</body></html>"
        )
        assert worker_started.is_set()

        # While the worker is still blocked, the permit is NOT released prematurely.
        assert test_sem.acquire(blocking=False) is False

        release_worker.set()
        assert worker_finished.wait(timeout=2.0)
        assert test_sem.acquire(timeout=2.0) is True
        test_sem.release()

        # Once the worker exits, the permit is released and a subsequent request succeeds.
        monkeypatch.setattr(page_meta, "_META_ON_LOAD_TIMEOUT_SECONDS", 1.0)
        resp2 = client.get("/torn")
        assert resp2.status_code == 200
        assert "<title>Partial Mutated Title</title>" in resp2.text
        assert (
            '<meta property="og:image" content="https://example.com/late.png"/>'
            in resp2.text
        )
    finally:
        release_worker.set()


def test_submit_failure_releases_semaphore_permit(tmp_path, monkeypatch):
    """Executor submission failure immediately releases the acquired semaphore permit."""
    import threading

    from reflex.utils import page_meta

    class SubmitState(rx.State):
        title: str = "Fallback"

        @rx.event
        def load_item(self):
            self.title = "Should Not Run"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Submit"),
        route="/submit-fail",
        title=SubmitState.title,
        on_load=SubmitState.load_item,
    )
    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head><title>404: Page not found</title></head><body>404</body></html>",
        encoding="utf-8",
    )

    class FailingExecutor:
        def submit(self, *_args, **_kwargs):
            msg = "executor shutdown"
            raise RuntimeError(msg)

    test_sem = threading.Semaphore(1)
    monkeypatch.setattr(page_meta, "_meta_sync_semaphore", test_sem)
    monkeypatch.setattr(page_meta, "_get_meta_sync_executor", FailingExecutor)

    static_app = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        router=app.router,
        html_transformer=functools.partial(resolve_page_html_meta, app, "TestApp"),
        should_transform_html=lambda route, is_fallback: True,
    )
    client = TestClient(Starlette(routes=[Mount("/", app=static_app)]))
    resp = client.get("/submit-fail")
    assert resp.status_code == 200
    assert "<title>Fallback</title>" in resp.text
    assert test_sem.acquire(blocking=False) is True
    test_sem.release()


def test_state_registries_and_dynamic_args_isolated_preserving_existing():
    """Temporary states and dynamic route args are cleaned up while pre-existing entries survive."""
    context = RegistrationContext.ensure_context()

    class PreExistingState(rx.State):
        keep_me: str = "persisted"

    pre_existing_app = rx.App()
    pre_existing_app.add_page(lambda: rx.text("Pre"), route="/pre/[keep_arg]")

    pre_base_states = dict(context.base_states)
    pre_substates = set(context.base_state_substates.get(rx.State.get_full_name(), ()))
    pre_event_handlers = dict(context.event_handlers)
    pre_dynamic_args = dict(rx.State._dynamic_route_arg_types())
    pre_dynamic_name = PreExistingState.__name__
    assert pre_existing_app is context._app
    assert PreExistingState.get_full_name() in pre_base_states
    assert "keep_arg" in pre_dynamic_args
    assert hasattr(istate_dynamic, pre_dynamic_name)

    with _snapshot_state_registries(), context.fork() as forked_ctx:

        class TempIsolatedState(rx.State):
            temp_val: str = "temp"

            @rx.event
            def temp_load(self):
                self.temp_val = "loaded"

        temp_app = rx.App()
        temp_app.add_page(
            lambda: rx.text("Temp"),
            route="/temp/[slug]/[[section]]/[[...splat]]",
            on_load=TempIsolatedState.temp_load,
        )
        assert TempIsolatedState.get_full_name() in forked_ctx.base_states
        assert "slug" in rx.State._dynamic_route_arg_types()
        assert "section" in rx.State._dynamic_route_arg_types()
        assert "splat" in rx.State._dynamic_route_arg_types()
        assert hasattr(istate_dynamic, TempIsolatedState.__name__)

    # Temporary entries and dynamic route args are completely removed.
    assert dict(context.base_states) == pre_base_states
    assert (
        set(context.base_state_substates.get(rx.State.get_full_name(), ()))
        == pre_substates
    )
    assert dict(context.event_handlers) == pre_event_handlers
    assert context._app is pre_existing_app
    assert dict(rx.State._dynamic_route_arg_types()) == pre_dynamic_args
    for removed_arg in ("slug", "section", "splat"):
        assert removed_arg not in rx.State.computed_vars
        assert removed_arg not in rx.State.vars
        assert not hasattr(rx.State, removed_arg)
    assert not hasattr(istate_dynamic, TempIsolatedState.__name__)

    # Pre-existing entries and dynamic route args remain intact.
    assert PreExistingState.get_full_name() in context.base_states
    assert "keep_arg" in rx.State._dynamic_route_arg_types()
    assert hasattr(rx.State, "keep_arg")
    assert hasattr(istate_dynamic, pre_dynamic_name)


def test_inject_html_meta_handles_whitespace_in_raw_block_closing_tags():
    """Whitespace and newlines in script/style closing tags do not break head scanning."""
    html_text = (
        "<!doctype html><html><head>"
        '<script>const x = "</head>";</script \n>'
        '<style>.example::after { content: "</head>"; }</style \n>'
        "<title>Old Title</title>"
        "</head><body></body></html>"
    )

    updated = inject_html_meta(
        html_text,
        title="New Title",
        description="New Description",
    )

    assert updated == (
        "<!doctype html><html><head>"
        '<script>const x = "</head>";</script \n>'
        '<style>.example::after { content: "</head>"; }</style \n>'
        "<title>New Title</title>"
        '<meta name="description" content="New Description"/>'
        "</head><body></body></html>"
    )


def test_empty_page_title_uses_default_title(tmp_path):
    """An empty page title is treated as unset and uses the default title."""
    app = rx.App()
    app.add_page(
        lambda: rx.text("Empty Title"),
        route="/empty-title",
        title="",
    )

    (tmp_path / "404.html").write_text(
        "<!doctype html><html><head>"
        "<title>404: Page not found</title>"
        "</head><body>404</body></html>",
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

    response = client.get("/empty-title")

    assert response.status_code == 200
    assert response.text == (
        "<!doctype html><html><head>"
        "<title>Testapp | Empty-Title</title>"
        "</head><body>404</body></html>"
    )


def test_chained_on_load_events_preserve_python_argument_types(tmp_path):
    """Chained EventSpec arguments preserve int, bool, None, and state-backed types."""

    class TypedArgState(rx.State):
        count: int = 1
        state_step: int = 3
        state_flag: bool = True
        state_none: str | None = None
        summary: str = ""
        title: str = "Initial"

        @rx.event
        def start(self):
            yield TypedArgState.increment(2)
            yield TypedArgState.apply_typed(
                TypedArgState.state_step,
                False,
                None,
                TypedArgState.state_flag,
                TypedArgState.state_none,
                f"step-{TypedArgState.state_step}",
            )

        @rx.event
        def increment(self, delta: int):
            assert type(delta) is int
            self.count += delta

        @rx.event
        def apply_typed(
            self,
            step: int,
            lit_flag: bool,
            lit_none: str | None,
            st_flag: bool,
            st_none: str | None,
            label: str,
        ):
            assert type(step) is int
            assert lit_flag is False
            assert lit_none is None
            assert st_flag is True
            assert st_none is None
            assert label == "step-3"
            self.title = f"Count={self.count + step}"
            self.summary = label

    app = rx.App()
    app.add_page(
        lambda: rx.text("Typed"),
        route="/typed",
        title=TypedArgState.title,
        description=TypedArgState.summary,
        on_load=TypedArgState.start,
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

    resp = client.get("/typed")
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Count=6</title>"
        '<meta name="description" content="step-3"/>'
        "</head><body>404</body></html>"
    )


def test_chained_event_with_unresolved_arg_is_skipped(tmp_path, caplog):
    """Chained EventSpec with an unresolvable argument logs and is skipped."""

    class UnresolvedArgState(rx.State):
        flag: bool = True
        called: bool = False
        title: str = "Safe Fallback"

        @rx.event
        def start(self):
            yield UnresolvedArgState.consume(rx.cond(UnresolvedArgState.flag, "a", "b"))

        @rx.event
        def consume(self, val: str):
            self.called = True
            self.title = f"Should Not Run: {val}"

    app = rx.App()
    app.add_page(
        lambda: rx.text("Unresolved"),
        route="/unresolved",
        title=UnresolvedArgState.title,
        on_load=UnresolvedArgState.start,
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

    resp = client.get("/unresolved")
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Safe Fallback</title>"
        "</head><body>404</body></html>"
    )
    assert "cannot resolve argument" in caplog.text


def test_inject_html_meta_handles_end_tags_with_attributes_and_slashes():
    """Browser-recognized script/style end tags with attributes or slashes are respected."""
    html_text = (
        "<!doctype html><html><head>"
        "<!-- </head> -->"
        '<script>const a = "</scriptx></head>";</SCRIPT data-end="1"\n>'
        '<style>.x::after { content: "</head>"; }</style/attr>'
        "<title>Old</title>"
        "</HEAD ><body></body></html>"
    )
    updated = inject_html_meta(
        html_text,
        title="New Title",
        description="New Desc",
    )
    assert updated == (
        "<!doctype html><html><head>"
        "<!-- </head> -->"
        '<script>const a = "</scriptx></head>";</SCRIPT data-end="1"\n>'
        '<style>.x::after { content: "</head>"; }</style/attr>'
        "<title>New Title</title>"
        '<meta name="description" content="New Desc"/>'
        "</HEAD ><body></body></html>"
    )


def test_partial_sync_on_load_handler_updates_title(tmp_path, caplog):
    """Synchronous on_load EventHandler wrapping functools.partial runs without AttributeError."""
    from reflex_base.event import EventHandler

    class PartialState(rx.State):
        title: str = "Initial Title"

    def _set_title(state: PartialState, new_title: str) -> None:
        state.title = new_title

    partial_handler = EventHandler(
        fn=functools.partial(_set_title, new_title="Partial Updated Title"),
        state=PartialState,
    )

    app = rx.App()
    app.add_page(
        lambda: rx.text("Partial"),
        route="/partial",
        title=PartialState.title,
        on_load=partial_handler,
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

    resp = client.get("/partial")
    assert resp.status_code == 200
    assert resp.text == (
        "<!doctype html><html><head>"
        "<title>Partial Updated Title</title>"
        "</head><body>404</body></html>"
    )
    assert "__qualname__" not in caplog.text
