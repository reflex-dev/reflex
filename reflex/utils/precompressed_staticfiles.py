"""Serve precompressed static assets when the client supports them."""

from __future__ import annotations

import os
import stat
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from mimetypes import guess_type
from os import PathLike
from pathlib import Path
from urllib.parse import urlsplit

import anyio
from starlette.datastructures import Headers
from starlette.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.staticfiles import NotModifiedResponse, StaticFiles
from starlette.types import Scope


@dataclass(frozen=True, slots=True)
class _EncodingFormat:
    content_encoding: str
    suffix: str


_SUPPORTED_ENCODINGS: dict[str, _EncodingFormat] = {
    "gzip": _EncodingFormat(content_encoding="gzip", suffix=".gz"),
    "brotli": _EncodingFormat(content_encoding="br", suffix=".br"),
    "zstd": _EncodingFormat(content_encoding="zstd", suffix=".zst"),
}


@dataclass(slots=True)
class _RequestLookup:
    """The request a path lookup runs for and the sidecars found for it."""

    scope: Scope
    sidecars: dict[str, tuple[str, str, os.stat_result] | None] = field(
        default_factory=dict
    )


# Set by get_response for the path lookups Starlette runs in worker threads,
# which anyio starts in a copy of the calling task's context.
_request_lookup: ContextVar[_RequestLookup | None] = ContextVar(
    "_request_lookup", default=None
)


@lru_cache(maxsize=64)
def _parse_accept_encoding(header_value: str | None) -> dict[str, float]:
    """Parse an ``Accept-Encoding`` header into a token-to-quality mapping.

    Args:
        header_value: The raw header value.

    Returns:
        A mapping of tokens to their quality values.
    """
    if not header_value:
        return {}

    parsed: dict[str, float] = {}
    for entry in header_value.split(","):
        token, *params = entry.split(";")
        token = token.strip().lower()
        if not token:
            continue

        quality = 1.0
        for param in params:
            key, _, value = param.strip().partition("=")
            if key.lower() != "q" or not value:
                continue
            try:
                quality = float(value)
            except ValueError:
                quality = 0.0
            break

        parsed[token] = max(parsed.get(token, 0.0), quality)
    return parsed


class PrecompressedStaticFiles(StaticFiles):
    """StaticFiles that prefers matching precompressed sidecar files."""

    def __init__(
        self,
        *args,
        encodings: Sequence[str] = (),
        router: Callable[[str], str | None] | None = None,
        html_transformer: (
            Callable[[str, str, str, Scope, bool], Awaitable[str | None]] | None
        ) = None,
        should_transform_html: Callable[[str, bool], bool] | None = None,
        **kwargs,
    ):
        """Initialize the static file server.

        Args:
            *args: Passed through to ``StaticFiles``.
            encodings: Ordered list of supported precompressed formats.
            router: Optional route matcher taking the request path (with leading
                slash) and returning the matching app route, or ``None``. Paths
                with no on-disk file that match a route are served the SPA
                fallback with status 200 instead of 404.
            html_transformer: Optional async callback receiving
                ``(request_path, matched_route, html_text, scope, is_fallback)``
                and returning updated HTML or ``None``.
            should_transform_html: Optional predicate receiving
                ``(matched_route, is_fallback)`` to skip reading static HTML
                files when no transformation is needed.
            **kwargs: Passed through to ``StaticFiles``.
        """
        super().__init__(*args, **kwargs)
        self._encodings = tuple(_SUPPORTED_ENCODINGS[name] for name in encodings)
        self._router = router
        self._html_transformer = html_transformer
        self._should_transform_html = should_transform_html

    def _select_sidecar(
        self, full_path: str | PathLike[str], scope: Scope
    ) -> tuple[str, str, os.stat_result] | None:
        """Pick the best Accept-Encoding sidecar that exists alongside ``full_path``.

        Args:
            full_path: The resolved on-disk path to the uncompressed file.
            scope: The ASGI request scope.

        Returns:
            ``(content_encoding, sidecar_path, sidecar_stat)`` or ``None``.
        """
        path_str = os.fspath(full_path)
        if any(path_str.endswith(fmt.suffix) for fmt in self._encodings):
            return None
        accepted = _parse_accept_encoding(Headers(scope=scope).get("accept-encoding"))
        if not accepted:
            return None

        best: tuple[str, str, os.stat_result] | None = None
        best_quality = 0.0
        for encoding in self._encodings:
            quality = accepted.get(encoding.content_encoding, accepted.get("*", 0.0))
            if quality <= best_quality:
                continue
            candidate = path_str + encoding.suffix
            try:
                sidecar_stat = Path(candidate).stat()
            except OSError:
                continue
            if not stat.S_ISREG(sidecar_stat.st_mode):
                continue
            best = (encoding.content_encoding, candidate, sidecar_stat)
            best_quality = quality
            if best_quality >= 1.0:
                break
        return best

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        """Resolve ``path`` and pick its sidecar in the same worker thread call.

        Starlette runs this in a worker thread, so the sidecar stats stay off
        the event loop without a thread hop of their own.

        Args:
            path: The requested relative file path.

        Returns:
            The resolved path and its stat result, None when it does not exist.
        """
        full_path, stat_result = super().lookup_path(path)
        lookup = _request_lookup.get()
        if (
            lookup is not None
            and stat_result is not None
            and stat.S_ISREG(stat_result.st_mode)
        ):
            lookup.sidecars[full_path] = self._select_sidecar(full_path, lookup.scope)
        return full_path, stat_result

    def file_response(
        self,
        full_path: str | PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        """Build a FileResponse, swapping in a precompressed sidecar when possible.

        Args:
            full_path: The resolved on-disk path to the uncompressed file.
            stat_result: The stat result for the uncompressed file.
            scope: The ASGI request scope.
            status_code: The response status code to use.

        Returns:
            A file response that serves the best matching asset variant.
        """
        response_path: str | PathLike[str] = full_path
        response_stat = stat_result
        response_headers: dict[str, str] = {}
        media_type = (
            "text/javascript"
            if Path(full_path).suffix.lower() in {".js", ".mjs"}
            else guess_type(os.fspath(full_path))[0]
        )

        if self._encodings:
            response_headers["Vary"] = "Accept-Encoding"
            lookup = _request_lookup.get()
            path_str = os.fspath(full_path)
            if lookup is not None and path_str in lookup.sidecars:
                sidecar = lookup.sidecars[path_str]
            else:
                # Called outside get_response: no lookup ran for this request.
                sidecar = self._select_sidecar(full_path, scope)
            if sidecar is not None:
                content_encoding, response_path, response_stat = sidecar
                response_headers["Content-Encoding"] = content_encoding

        response = FileResponse(
            response_path,
            status_code=status_code,
            headers=response_headers or None,
            media_type=media_type,
            stat_result=response_stat,
        )
        if self.is_not_modified(response.headers, Headers(scope=scope)):
            return NotModifiedResponse(response.headers)
        return response

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Serve ``path``, re-routing the 404.html fallback through ``file_response``.

        The trailing-slash redirect for a directory is made relative, so it
        does not depend on the Host header.

        The sidecar for each file Starlette looks up is picked by
        ``lookup_path``, in the worker thread that already stats the file.

        Args:
            path: The requested relative file path.
            scope: The ASGI request scope.

        Returns:
            The resolved static response for the request.
        """
        if not self._encodings:
            return await self._get_response(path, scope)
        token = _request_lookup.set(_RequestLookup(scope))
        try:
            return await self._get_response(path, scope)
        finally:
            _request_lookup.reset(token)

    async def _get_response(self, path: str, scope: Scope) -> Response:
        """Serve ``path`` with the redirect and 404.html fallback handling.

        Args:
            path: The requested relative file path.
            scope: The ASGI request scope.

        Returns:
            The resolved static response for the request.
        """
        method = scope.get("method", "GET")
        request_path = "/" + path.replace(os.sep, "/")
        matched_route = self._router(request_path) if self._router is not None else None
        needs_live_html = (
            self.html
            and self._html_transformer is not None
            and method in ("GET", "HEAD")
            and matched_route is not None
            and (
                self._should_transform_html is None
                or self._should_transform_html(matched_route, False)
            )
        )
        effective_scope = scope
        if needs_live_html:
            effective_scope = {
                **scope,
                "headers": [
                    (k, v)
                    for k, v in scope.get("headers", ())
                    if k.lower() not in (b"if-none-match", b"if-modified-since")
                ],
            }

        response = await super().get_response(path, effective_scope)
        if isinstance(response, RedirectResponse):
            # Starlette builds the trailing-slash redirect from the Host header,
            # which a proxy may have rewritten. A relative Location keeps the
            # browser on the origin it requested; collapsing leading slashes
            # keeps it from reading as a protocol-relative URL.
            location = urlsplit(response.headers["location"])
            response.headers["location"] = (
                "/"
                + location.path.lstrip("/")
                + (f"?{location.query}" if location.query else "")
            )
            return response
        if (
            self.html
            and isinstance(response, FileResponse)
            and response.status_code == 404
            and response.stat_result is not None
        ):
            # SPA fallback: a path with no prerendered file that still matches
            # the app's route table is a valid page, so serve it with 200 and
            # reserve 404 for genuinely unknown paths.
            # ``path`` was normalized with OS separators, so restore the URL
            # form before matching (Windows serves ``articles\\7`` here).
            if matched_route is not None:
                if (
                    self._html_transformer is not None
                    and method in ("GET", "HEAD")
                    and (
                        self._should_transform_html is None
                        or self._should_transform_html(matched_route, True)
                    )
                ):
                    html_text = await anyio.Path(response.path).read_text(
                        encoding="utf-8"
                    )
                    updated = await self._html_transformer(
                        request_path, matched_route, html_text, scope, True
                    )
                    if updated is not None:
                        return HTMLResponse(
                            content=updated,
                            status_code=200,
                            headers={"Cache-Control": "no-store"},
                        )
                return self.file_response(
                    response.path, response.stat_result, scope, status_code=200
                )
            # Starlette's get_response builds the 404.html fallback with bare
            # FileResponse, bypassing file_response. Re-route it so the
            # sidecar/Vary handling applies.
            if self._encodings:
                return self.file_response(
                    response.path, response.stat_result, scope, status_code=404
                )
        if (
            needs_live_html
            and matched_route is not None
            and self._html_transformer is not None
            and isinstance(response, FileResponse)
            and response.status_code == 200
        ):
            uncompressed_path = os.fspath(response.path)
            if response.headers.get("content-encoding"):
                for fmt in self._encodings:
                    if uncompressed_path.endswith(fmt.suffix):
                        uncompressed_path = uncompressed_path[: -len(fmt.suffix)]
                        break
            if uncompressed_path.endswith(".html"):
                html_text = await anyio.Path(uncompressed_path).read_text(
                    encoding="utf-8"
                )
                updated = await self._html_transformer(
                    request_path, matched_route, html_text, scope, False
                )
                if updated is not None:
                    return HTMLResponse(
                        content=updated,
                        status_code=200,
                        headers={"Cache-Control": "no-store"},
                    )
            if self.is_not_modified(response.headers, Headers(scope=scope)):
                return NotModifiedResponse(response.headers)
        return response
