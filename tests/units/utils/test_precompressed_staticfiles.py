"""Unit tests for precompressed static file serving."""

from __future__ import annotations

import asyncio
import ntpath
import os
import threading
from pathlib import Path

import anyio.to_thread
import pytest
from starlette.applications import Starlette
from starlette.responses import FileResponse, Response
from starlette.routing import Mount
from starlette.testclient import TestClient
from starlette.types import Message

from reflex.utils import precompressed_staticfiles
from reflex.utils.precompressed_staticfiles import PrecompressedStaticFiles


def _scope(path: str, accept_encoding: str | None = None) -> dict:
    headers = []
    if accept_encoding is not None:
        headers.append((b"accept-encoding", accept_encoding.encode()))
    return {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "root_path": "",
    }


async def _collect_body(response: Response, scope: dict) -> bytes:
    body = bytearray()
    unreachable = "receive should not return"

    async def receive() -> dict:
        # Block until the response cancels us; never signal a disconnect.
        await asyncio.Event().wait()
        raise AssertionError(unreachable)

    async def send(message: Message) -> None:
        await asyncio.sleep(0)
        if message["type"] == "http.response.body":
            body.extend(message.get("body", b""))

    await response(scope, receive, send)
    return bytes(body)


@pytest.mark.asyncio
async def test_precompressed_static_files_supports_html_mode(tmp_path: Path):
    """Serve a precompressed index.html sidecar for directory requests."""
    (tmp_path / "index.html").write_text("<html>hello</html>")
    (tmp_path / "index.html.gz").write_bytes(b"compressed-index")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=["gzip"],
    )

    scope = _scope("/", "gzip")
    response = await static_files.get_response("", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 200
    assert str(response.path).endswith("index.html.gz")
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["vary"] == "Accept-Encoding"
    assert response.media_type == "text/html"
    assert await _collect_body(response, scope) == b"compressed-index"


@pytest.mark.asyncio
async def test_precompressed_static_files_supports_html_404_fallback(tmp_path: Path):
    """Serve a precompressed 404.html sidecar for HTML fallback responses."""
    (tmp_path / "404.html").write_text("<html>missing</html>")
    (tmp_path / "404.html.gz").write_bytes(b"compressed-404")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=["gzip"],
    )

    scope = _scope("/missing", "gzip")
    response = await static_files.get_response("missing", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 404
    assert str(response.path).endswith("404.html.gz")
    assert response.headers["content-encoding"] == "gzip"
    assert response.media_type == "text/html"
    assert await _collect_body(response, scope) == b"compressed-404"


def _articles_router(path: str) -> str | None:
    """Match paths belonging to the dynamic articles route.

    Args:
        path: The request path with leading slash.

    Returns:
        The articles route for paths under ``/articles/``, otherwise None.
    """
    return "articles/[id]" if path.startswith("/articles/") else None


@pytest.mark.asyncio
@pytest.mark.parametrize("encodings", [[], ["gzip"]], ids=["identity", "gzip"])
async def test_routable_spa_fallback_served_with_200(
    tmp_path: Path, encodings: list[str]
):
    """Serve the SPA fallback with 200 for paths that match the route table."""
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=encodings,
        router=_articles_router,
    )

    scope = _scope("/articles/7")
    response = await static_files.get_response("articles/7", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 200
    assert str(response.path).endswith("404.html")
    assert response.media_type == "text/html"
    if encodings:
        assert response.headers["vary"] == "Accept-Encoding"
    else:
        assert "vary" not in response.headers
    assert await _collect_body(response, scope) == b"<html>spa-fallback</html>"


@pytest.mark.asyncio
async def test_routable_spa_fallback_serves_precompressed_sidecar(tmp_path: Path):
    """Serve the precompressed fallback sidecar with 200 for routable paths."""
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")
    (tmp_path / "404.html.gz").write_bytes(b"compressed-fallback")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=["gzip"],
        router=_articles_router,
    )

    scope = _scope("/articles/7", "gzip")
    response = await static_files.get_response("articles/7", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 200
    assert str(response.path).endswith("404.html.gz")
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["vary"] == "Accept-Encoding"
    assert await _collect_body(response, scope) == b"compressed-fallback"


@pytest.mark.asyncio
@pytest.mark.parametrize("encodings", [[], ["gzip"]], ids=["identity", "gzip"])
async def test_unroutable_spa_fallback_kept_as_404(
    tmp_path: Path, encodings: list[str]
):
    """Keep serving 404 for fallback paths that match no route."""
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=encodings,
        router=_articles_router,
    )

    scope = _scope("/definitely-not-a-page")
    response = await static_files.get_response("definitely-not-a-page", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 404
    assert await _collect_body(response, scope) == b"<html>spa-fallback</html>"


@pytest.mark.asyncio
async def test_missing_file_with_extension_matching_route_serves_fallback_200(
    tmp_path: Path,
):
    """A routable path is routable even when it looks like a file name."""
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=[],
        router=_articles_router,
    )

    response = await static_files.get_response(
        "articles/report.pdf", _scope("/articles/report.pdf")
    )

    assert isinstance(response, FileResponse)
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_routable_spa_fallback_served_with_200_via_asgi(tmp_path: Path):
    """The route check survives ``StaticFiles.get_path`` normalization.

    Driving the ASGI callable (rather than ``get_response`` directly) exercises
    the OS-specific separator handling of ``get_path``, so this fails on
    Windows if the request path is matched with backslashes.
    """
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=[],
        router=_articles_router,
    )

    messages: list[Message] = []

    async def receive() -> dict:
        await asyncio.sleep(0)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        await asyncio.sleep(0)
        messages.append(message)

    await static_files(_scope("/articles/7"), receive, send)

    assert messages[0]["type"] == "http.response.start"
    assert messages[0]["status"] == 200
    assert (
        b"".join(
            m.get("body", b"") for m in messages if m["type"] == "http.response.body"
        )
        == b"<html>spa-fallback</html>"
    )


@pytest.mark.asyncio
async def test_routable_spa_fallback_matches_os_separator_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Paths normalized with the Windows separator still match the route table."""
    (tmp_path / "404.html").write_text("<html>spa-fallback</html>")
    monkeypatch.setattr(os, "sep", ntpath.sep)

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=[],
        router=_articles_router,
    )

    # What ``StaticFiles.get_path`` produces on Windows for ``/articles/7``.
    path = ntpath.normpath(ntpath.join("articles", "7"))
    assert path == "articles\\7"
    response = await static_files.get_response(path, _scope("/articles/7"))

    assert isinstance(response, FileResponse)
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_existing_file_not_rerouted_by_router(tmp_path: Path):
    """Real files are served directly even when their path matches a route."""
    (tmp_path / "articles").mkdir()
    (tmp_path / "articles" / "7").write_text("real-file")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        html=True,
        encodings=[],
        router=_articles_router,
    )

    scope = _scope("/articles/7")
    response = await static_files.get_response("articles/7", scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == 200
    assert str(response.path).endswith("7")
    assert await _collect_body(response, scope) == b"real-file"


@pytest.mark.asyncio
async def test_precompressed_static_files_prefers_best_accept_encoding(
    tmp_path: Path,
):
    """Prefer the highest-quality configured encoding that exists on disk."""
    (tmp_path / "app.js").write_text("console.log('hello');")
    (tmp_path / "app.js.gz").write_bytes(b"compressed-gzip")
    (tmp_path / "app.js.br").write_bytes(b"compressed-brotli")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        encodings=["gzip", "brotli"],
    )

    scope = _scope("/app.js", "gzip;q=0.5, br;q=1")
    response = await static_files.get_response("app.js", scope)

    assert isinstance(response, FileResponse)
    assert str(response.path).endswith("app.js.br")
    assert response.headers["content-encoding"] == "br"
    assert response.media_type is not None
    assert "javascript" in response.media_type
    assert await _collect_body(response, scope) == b"compressed-brotli"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("accept_encoding", "response_name"),
    [("identity", "app.js"), ("gzip", "app.js.gz")],
)
async def test_precompressed_static_files_use_javascript_mime_independent_of_system_mapping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    accept_encoding: str,
    response_name: str,
):
    """Serve JavaScript with its standard MIME type despite a host override."""
    (tmp_path / "app.js").write_text("console.log('hello');")
    (tmp_path / "app.js.gz").write_bytes(b"compressed-gzip")
    monkeypatch.setattr(
        "reflex.utils.precompressed_staticfiles.guess_type",
        lambda _path: ("text/plain", None),
    )

    static_files = PrecompressedStaticFiles(directory=tmp_path, encodings=["gzip"])
    response = await static_files.get_response(
        "app.js", _scope("/app.js", accept_encoding)
    )

    assert isinstance(response, FileResponse)
    assert str(response.path).endswith(response_name)
    assert response.media_type == "text/javascript"


@pytest.mark.asyncio
async def test_precompressed_static_files_fall_back_to_identity(tmp_path: Path):
    """Keep serving the original file when no accepted sidecar is available."""
    (tmp_path / "app.js").write_text("console.log('hello');")
    (tmp_path / "app.js.gz").write_bytes(b"compressed-gzip")

    static_files = PrecompressedStaticFiles(
        directory=tmp_path,
        encodings=["gzip"],
    )

    scope = _scope("/app.js", "identity")
    response = await static_files.get_response("app.js", scope)

    assert isinstance(response, FileResponse)
    assert str(response.path).endswith("app.js")
    assert "content-encoding" not in response.headers
    assert response.headers["vary"] == "Accept-Encoding"
    assert await _collect_body(response, scope) == b"console.log('hello');"


@pytest.mark.parametrize(
    ("mount_path", "request_path", "expected_location"),
    [
        ("/", "/counter?x=1", "/counter/?x=1"),
        ("/app", "/app/counter", "/app/counter/"),
    ],
)
def test_directory_redirect_is_relative_to_the_page_origin(
    tmp_path: Path, mount_path: str, request_path: str, expected_location: str
):
    """The trailing-slash redirect keeps the browser on the origin it requested.

    A reverse proxy may rewrite the Host header (GitHub Codespaces sends
    ``localhost:<port>``), so an absolute redirect built from it would send the
    browser to the wrong host.
    """
    (tmp_path / "counter").mkdir()
    (tmp_path / "counter" / "index.html").write_text("<html>counter</html>")
    app = Starlette(
        routes=[
            Mount(
                mount_path,
                app=PrecompressedStaticFiles(directory=tmp_path, html=True),
            )
        ]
    )
    client = TestClient(app, base_url="https://qa-3000.app.github.dev")

    response = client.get(
        request_path, headers={"host": "localhost:3000"}, follow_redirects=False
    )

    assert (response.status_code, response.headers["location"]) == (
        307,
        expected_location,
    )


@pytest.mark.asyncio
async def test_directory_redirect_is_never_protocol_relative(tmp_path: Path):
    """A request path with leading slashes cannot redirect to another host."""
    (tmp_path / "counter").mkdir()
    (tmp_path / "counter" / "index.html").write_text("<html>counter</html>")
    static_files = PrecompressedStaticFiles(directory=tmp_path, html=True)

    response = await static_files.get_response("counter", _scope("//counter"))

    assert (response.status_code, response.headers["location"]) == (
        307,
        "/counter/",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("asset", "request_path", "status_code"),
    [
        ("app.js", "app.js", 200),
        ("docs/index.html", "docs/", 200),
        ("404.html", "missing", 404),
        ("404.html", "articles/7", 200),
    ],
    ids=["file", "directory_index", "missing_page", "spa_route"],
)
async def test_precompressed_static_files_stat_sidecars_off_the_event_loop(
    tmp_path: Path, monkeypatch, asset: str, request_path: str, status_code: int
):
    """No file is stat'd on the event loop thread, whichever file is served.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        asset: The file that ends up being served, with a gzip sidecar.
        request_path: The requested path.
        status_code: The expected response status.
    """
    (tmp_path / asset).parent.mkdir(exist_ok=True)
    (tmp_path / asset).write_text("plain")
    (tmp_path / f"{asset}.gz").write_bytes(b"compressed-gzip")
    static_files = PrecompressedStaticFiles(
        directory=tmp_path, html=True, encodings=["gzip"], router=_articles_router
    )

    loop_thread = threading.get_ident()
    on_loop: list[str] = []
    original_stat = os.stat

    def stat(path, *args, **kwargs):
        if threading.get_ident() == loop_thread and str(path).startswith(str(tmp_path)):
            on_loop.append(str(path))
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat)

    scope = _scope(f"/{request_path}", "gzip")
    response = await static_files.get_response(request_path.rstrip("/"), scope)

    assert isinstance(response, FileResponse)
    assert response.status_code == status_code
    assert response.path == str(tmp_path / f"{asset}.gz")
    assert response.headers["content-encoding"] == "gzip"
    assert await _collect_body(response, scope) == b"compressed-gzip"
    assert on_loop == []


@pytest.mark.asyncio
async def test_precompressed_static_files_pick_the_sidecar_in_the_path_lookup(
    tmp_path: Path, monkeypatch
):
    """The sidecar is picked once, in the worker thread call that resolves the path.

    A thread hop of its own would cost each request more than the stats it
    keeps off the event loop. The request's lookup does not outlive it.
    """
    (tmp_path / "app.js").write_text("console.log('hello');")
    (tmp_path / "app.js.gz").write_bytes(b"compressed-gzip")
    static_files = PrecompressedStaticFiles(directory=tmp_path, encodings=["gzip"])

    run_sync = anyio.to_thread.run_sync
    worker_calls: list[str] = []

    async def counting_run_sync(func, *args, **kwargs):
        worker_calls.append(func.__name__)
        return await run_sync(func, *args, **kwargs)

    monkeypatch.setattr(anyio.to_thread, "run_sync", counting_run_sync)
    loop_thread = threading.get_ident()
    select_sidecar = static_files._select_sidecar
    selected_on_loop: list[bool] = []

    def recording_select_sidecar(full_path, scope):
        selected_on_loop.append(threading.get_ident() == loop_thread)
        return select_sidecar(full_path, scope)

    monkeypatch.setattr(static_files, "_select_sidecar", recording_select_sidecar)

    response = await static_files.get_response("app.js", _scope("/app.js", "gzip"))

    assert worker_calls == ["lookup_path"]
    assert selected_on_loop == [False]
    assert response.headers["content-encoding"] == "gzip"
    assert precompressed_staticfiles._request_lookup.get() is None


def test_file_response_picks_the_sidecar_outside_get_response(tmp_path: Path):
    """file_response called on its own still serves the matching sidecar."""
    asset = tmp_path / "app.js"
    asset.write_text("console.log('hello');")
    (tmp_path / "app.js.gz").write_bytes(b"compressed-gzip")
    static_files = PrecompressedStaticFiles(directory=tmp_path, encodings=["gzip"])

    response = static_files.file_response(
        str(asset), asset.stat(), _scope("/app.js", "gzip")
    )

    assert isinstance(response, FileResponse)
    assert response.path == str(tmp_path / "app.js.gz")
    assert response.headers["content-encoding"] == "gzip"


def _create_symlink(link: Path, target: Path) -> None:
    """Create a symlink or skip when the environment disallows symlinks."""
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are not supported in this environment")


@pytest.mark.asyncio
async def test_precompressed_sidecar_symlink_outside_directory_is_rejected(
    tmp_path: Path,
):
    """Sidecars symlinking outside the static root are ignored when follow_symlink=False."""
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_bytes(b"outside-secret")
    sibling_dir = tmp_path / "static_secret"
    sibling_dir.mkdir()
    sibling_secret = sibling_dir / "leak.br"
    sibling_secret.write_bytes(b"sibling-secret")

    (static_dir / "app.js").write_bytes(b"plain-js")
    _create_symlink(static_dir / "app.js.gz", outside_secret)
    _create_symlink(static_dir / "app.js.br", sibling_secret)

    static_files = PrecompressedStaticFiles(
        directory=static_dir, encodings=["brotli", "gzip"]
    )

    scope_gz = _scope("/app.js", "gzip")
    resp_gz = await static_files.get_response("app.js", scope_gz)
    assert "content-encoding" not in resp_gz.headers
    assert await _collect_body(resp_gz, scope_gz) == b"plain-js"

    scope_br = _scope("/app.js", "br")
    resp_br = await static_files.get_response("app.js", scope_br)
    assert "content-encoding" not in resp_br.headers
    assert await _collect_body(resp_br, scope_br) == b"plain-js"


@pytest.mark.asyncio
async def test_precompressed_sidecar_falls_back_to_safe_lower_priority_sidecar(
    tmp_path: Path,
):
    """When the preferred sidecar escapes via symlink, a safe lower-priority sidecar is used."""
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_bytes(b"outside-secret")

    (static_dir / "app.js").write_bytes(b"plain-js")
    _create_symlink(static_dir / "app.js.br", outside_secret)
    (static_dir / "app.js.gz").write_bytes(b"safe-gzip")

    static_files = PrecompressedStaticFiles(
        directory=static_dir, encodings=["brotli", "gzip"]
    )

    scope = _scope("/app.js", "br, gzip")
    response = await static_files.get_response("app.js", scope)
    assert response.headers["content-encoding"] == "gzip"
    assert await _collect_body(response, scope) == b"safe-gzip"


@pytest.mark.asyncio
async def test_precompressed_sidecar_symlink_within_directory_or_with_follow_symlink(
    tmp_path: Path,
):
    """In-tree symlinks are allowed by default; out-of-tree symlinks require follow_symlink=True."""
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    target_inside = static_dir / "shared.gz"
    target_inside.write_bytes(b"inside-gzip")
    outside_target = tmp_path / "outside.br"
    outside_target.write_bytes(b"outside-br")

    (static_dir / "app.js").write_bytes(b"plain-js")
    _create_symlink(static_dir / "app.js.gz", target_inside)
    _create_symlink(static_dir / "app.js.br", outside_target)

    restricted = PrecompressedStaticFiles(
        directory=static_dir, encodings=["gzip"], follow_symlink=False
    )
    scope_gz = _scope("/app.js", "gzip")
    resp_inside = await restricted.get_response("app.js", scope_gz)
    assert resp_inside.headers["content-encoding"] == "gzip"
    assert await _collect_body(resp_inside, scope_gz) == b"inside-gzip"

    permissive = PrecompressedStaticFiles(
        directory=static_dir, encodings=["brotli"], follow_symlink=True
    )
    scope_br = _scope("/app.js", "br")
    resp_outside = await permissive.get_response("app.js", scope_br)
    assert resp_outside.headers["content-encoding"] == "br"
    assert await _collect_body(resp_outside, scope_br) == b"outside-br"
