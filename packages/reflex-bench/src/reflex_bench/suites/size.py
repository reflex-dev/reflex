"""Size benchmarks: what a production export of an example app ships and occupies.

One ``reflex export`` gives every size, so ``size.export`` is one benchmark with
a metric per size rather than one benchmark, and one export, per size. ``setup``
exports into the instance's work directory; ``sample`` measures the files on
disk.

- ``initial_*``: the JavaScript and CSS the first page loads, the files that the
  prerendered ``index.html`` references with ``<link rel="modulepreload">``,
  ``<link rel="stylesheet">`` or ``<script src>``.
- ``first_page_js_gzip``: the JavaScript a browser loads for ``/``, which Reflex
  loads from inline code after the first paint, so the page names none of it in
  a tag: the React Router manifest, and the modules it lists for the entry, the
  root route and the index route of the root, with their imports, each gzipped
  as below.
- ``total_*``: every file of the client build (``.web/build/client``) except
  compression sidecars.
- ``*_gzip`` and ``*_brotli``: each file compressed on its own by the harness,
  gzip at level 9 and brotli at quality 11. Reflex 0.9 writes ``.gz`` sidecars
  next to the build's files and 0.8.23 writes none, so sidecars (``.gz``,
  ``.br``, ``.zst``) are never measured, only summed into ``sidecar_bytes``.
- ``chunks``: the JavaScript files in the build's ``assets`` directory.
- ``js_gzip``, ``css_gzip`` and ``js_files``: every ``.js`` and every ``.css``
  file of the client build, gzipped as above, and the number of ``.js`` files:
  the page weight every step of the ``rx.ui`` plan measured.
- ``emotion_files``: the ``.js`` files whose name or code mentions Emotion
  (case-insensitive), the CSS-in-JS runtime a page of ``rx.ui`` never needs.
- ``build_time``: the wall time of the export, the one metric that is not exact.
- ``web_dir`` and ``node_modules``: the regular files under ``.web`` outside and
  inside ``.web/node_modules``; symlinks are neither followed nor counted.

The ``app`` parameter names the playground or one of the apps of
``examples/pages``, which share one directory and pick their app with
``PAGES_APP`` (:data:`APPS`).
"""

from __future__ import annotations

import gzip
import hashlib
import itertools
import json
import os
import re
import shutil
import stat
import urllib.parse
import zlib
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any

import brotli

from reflex_bench.context import Context, git, git_root
from reflex_bench.drivers.app_process import cache_env, run_cli
from reflex_bench.fixtures import HASH_FILE
from reflex_bench.registry import Metric, SampleResult, benchmark

# The page-weight apps: their example directory and the app it selects.
PAGES = "pages"
PAGE_APPS = (
    "blank",
    "el_stateless",
    "el_stateful",
    "ui_button",
    "kitchen_sink_rx",
    "kitchen_sink_ui",
    "kitchen_sink_ui_sdk",
)

EXPORT_ARGS = ("export", "--frontend-only", "--no-zip", "--env", "prod")
# 10 minutes: a cold export also installs the frontend packages.
EXPORT_TIMEOUT_S = 600.0
FIRST_PAGE = "index.html"
ASSETS = "assets"
SIDECARS = frozenset({".gz", ".br", ".zst"})
_LOADED = frozenset({"modulepreload", "stylesheet"})
# Vite's `<name>-<hash><ext>`: the greedy stem leaves the last `-<hash>` only.
_HASHED = re.compile(r"(?P<stem>.+)-[A-Za-z0-9_-]{8}(?P<ext>(?:\.[A-Za-z0-9]+)+)")
# What test_ui_components.py looks for in a script that ships Emotion.
_EMOTION = re.compile(rb"emotion", re.IGNORECASE)


def _exact(description: str, unit: str = "B") -> Metric:
    """Declare a deterministic size metric.

    Args:
        description: What it measures.
        unit: ``B`` for bytes, ``1`` for counts.

    Returns:
        The metric; lower is better.
    """
    return Metric(unit=unit, direction="lower", assume="exact", description=description)


METRICS = {
    "initial_raw": _exact("Bytes of the JS and CSS that the first page loads"),
    "initial_gzip": _exact("initial_raw, each file gzipped at level 9"),
    "initial_brotli": _exact("initial_raw, each file brotli-compressed at quality 11"),
    "total_raw": _exact("Bytes of the client build, compression sidecars excluded"),
    "total_gzip": _exact("total_raw, each file gzipped at level 9"),
    "total_brotli": _exact("total_raw, each file brotli-compressed at quality 11"),
    "chunks": _exact("JavaScript files in the client build's assets", unit="1"),
    "js_gzip": _exact("Every .js file of the client build, each gzipped at level 9"),
    "first_page_js_gzip": _exact(
        "The .js files the browser loads for /, each gzipped at level 9"
    ),
    "css_gzip": _exact("Every .css file of the client build, each gzipped at level 9"),
    "js_files": _exact(".js files in the client build", unit="1"),
    "emotion_files": _exact(".js files that mention Emotion", unit="1"),
    "build_time": Metric(
        unit="s", direction="lower", description="Wall time of the production export"
    ),
    "web_dir": _exact("Bytes under .web, node_modules excluded"),
    "node_modules": _exact("Bytes under .web/node_modules"),
}


class _PageAssets(HTMLParser):
    """Collects the scripts and stylesheets a page loads, in document order."""

    def __init__(self) -> None:
        """Start with no references."""
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record the URL of a script, a stylesheet or a module preload.

        Args:
            tag: The tag name, lowercased.
            attrs: The attributes, names lowercased.
        """
        values = dict(attrs)
        if tag == "script":
            ref = values.get("src")
        elif tag == "link" and _LOADED & set((values.get("rel") or "").lower().split()):
            ref = values.get("href")
        else:
            return
        if ref:
            self.refs.append(ref)


def initial_assets(html: str) -> list[str]:
    """List the JavaScript and CSS a page loads.

    Args:
        html: The page.

    Returns:
        The ``href`` of every ``<link rel="modulepreload">`` and ``<link
        rel="stylesheet">`` and the ``src`` of every ``<script>`` (inline scripts
        have none), in document order.
    """
    parser = _PageAssets()
    parser.feed(html)
    parser.close()
    return parser.refs


def strip_hash(path: str) -> str:
    """Replace the content hash in the name of a hashed build file with ``HASH``.

    Vite names the files of the ``assets`` directory ``<name>-<hash><ext>``, the
    hash being 8 characters of ``[A-Za-z0-9_-]`` (8 hex digits for the
    react-router manifest). Only the last ``-<hash>`` goes, so
    ``chunk-5KNZJZUH-q9CrfzJj.js`` becomes ``chunk-5KNZJZUH-HASH.js``. Files
    outside ``assets`` (the pages, the app's public files) keep their names.

    Args:
        path: A POSIX path relative to the client build.

    Returns:
        The path with a name that stays the same from build to build.
    """
    parent, _, name = path.rpartition("/")
    if parent == ASSETS and (match := _HASHED.fullmatch(name)):
        return f"{ASSETS}/{match['stem']}-HASH{match['ext']}"
    return path


def first_page_scripts(client: Path) -> list[str]:
    """List the scripts a browser loads for ``/`` of a client build.

    They are the React Router manifest and, from it, the modules of the entry,
    of the root route and of the index route of the root, each followed by its
    imports.

    Args:
        client: The client build.

    Returns:
        Their paths relative to the build, each once, in that order.

    Raises:
        FileNotFoundError: When the build has no manifest, or its manifest no
            index route.
    """
    found = sorted((client / ASSETS).glob("manifest-*.js"))
    if len(found) != 1:
        msg = f"{client / ASSETS} holds {len(found)} React Router manifests, not one"
        raise FileNotFoundError(msg)
    manifest = json.loads(
        found[0].read_text(encoding="utf-8").partition("=")[2].strip().rstrip(";")
    )
    routes = manifest["routes"]
    index = next(
        (
            route
            for route in routes.values()
            if route.get("parentId") == "root" and route.get("index")
        ),
        None,
    )
    if index is None:
        msg = f"{found[0]} lists no index route of the root"
        raise FileNotFoundError(msg)
    scripts = {found[0].relative_to(client).as_posix(): None}
    for part in (manifest["entry"], routes["root"], index):
        for url in (part["module"], *part["imports"]):
            scripts[url.lstrip("/")] = None
    return list(scripts)


def tree_bytes(root: Path, exclude: Path | None = None) -> int:
    """Add up the sizes of the regular files under a directory.

    Symlinks are neither followed nor counted, so the result does not depend on
    how a package manager links its files.

    Args:
        root: The directory; a missing one holds no bytes.
        exclude: A directory under ``root`` to leave out.

    Returns:
        The bytes of the files' contents.
    """
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if exclude is not None:
            dirnames[:] = [name for name in dirnames if Path(dirpath, name) != exclude]
        for name in filenames:
            info = Path(dirpath, name).lstat()
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def measure_export(app: Path, *, reflex_version: str | None) -> SampleResult:
    """Measure the client build, ``.web`` and ``node_modules`` of an exported app.

    The first page is ``index.html``; an app with a ``frontend_path`` (its pages
    under a prefix) is not supported.

    Args:
        app: The app directory after ``reflex export --frontend-only --no-zip``.
        reflex_version: The version of the reflex that exported it.

    Returns:
        Every metric of ``size.export`` but ``build_time``. The extra data holds ``files``, the size
        of each file of the client build keyed by its path with the content hash
        replaced (``#2``, ``#3``, ... tell apart names that differ only in their
        hash), ``initial_files`` (the first page's files in page order),
        ``first_page_files`` (the scripts the browser loads for ``/``), ``html``
        (the page parsed), ``sidecar_bytes``, ``reflex_version``,
        ``fixture_hash`` (the app's committed ``.content-hash``, the hash the
        result series are keyed on; a work-tree edit shows in the subject's
        ``dirty`` flag), ``bun_lock`` (the hash of the frontend packages'
        lockfile, which moves when a dependency's release is installed) and the
        ``compressors``' versions.

    Raises:
        FileNotFoundError: When the build has no first page, lacks a file the
            page references, or has no manifest of the scripts of ``/``.
    """
    web = app / ".web"
    # reflex's static output (constants.Dirs.STATIC) in 0.8.23 and 0.9.
    client = web / "build" / "client"
    page = client / FIRST_PAGE
    if not page.is_file():
        msg = f"{page} is missing: size.export measures the prerendered first page of a `reflex export`"
        raise FileNotFoundError(msg)
    files: dict[str, dict[str, Any]] = {}
    keys: dict[str, str] = {}
    sidecar_bytes = chunks = js_gzip = css_gzip = js_files = emotion_files = 0
    for rel in sorted(
        path.relative_to(client).as_posix()
        for path in client.rglob("*")
        if path.is_file()
    ):
        path = client / rel
        if path.suffix in SIDECARS:
            sidecar_bytes += path.stat().st_size
            continue
        key = strip_hash(rel)
        if key in files:
            key = next(
                f"{key}#{n}" for n in itertools.count(2) if f"{key}#{n}" not in files
            )
        data = path.read_bytes()
        keys[rel] = key
        files[key] = {
            "raw": len(data),
            "gzip": len(gzip.compress(data, compresslevel=9, mtime=0)),
            "brotli": len(brotli.compress(data, quality=11)),
            "initial": False,
        }
        if path.suffix == ".js":
            js_files += 1
            js_gzip += files[key]["gzip"]
            emotion_files += bool(_EMOTION.search(rel.encode() + data))
            chunks += rel.rpartition("/")[0] == ASSETS
        elif path.suffix == ".css":
            css_gzip += files[key]["gzip"]
    initial: dict[str, None] = {}
    for ref in initial_assets(page.read_text(encoding="utf-8")):
        url = urllib.parse.urlsplit(ref)
        if url.scheme or url.netloc:
            # Served by another host, so not part of the build.
            continue
        rel = PurePosixPath(urllib.parse.unquote(url.path).lstrip("/")).as_posix()
        if rel not in keys:
            msg = f"{FIRST_PAGE} references {ref}, which is not a file of {client}"
            raise FileNotFoundError(msg)
        initial[keys[rel]] = None
    for key in initial:
        files[key]["initial"] = True
    first_page = []
    for rel in first_page_scripts(client):
        if rel not in keys:
            msg = f"The React Router manifest lists {rel}, which is not a file of {client}"
            raise FileNotFoundError(msg)
        first_page.append(keys[rel])
    values: dict[str, float] = {
        "chunks": chunks,
        "js_gzip": js_gzip,
        "first_page_js_gzip": sum(files[key]["gzip"] for key in first_page),
        "css_gzip": css_gzip,
        "js_files": js_files,
        "emotion_files": emotion_files,
        "web_dir": tree_bytes(web, exclude=web / "node_modules"),
        "node_modules": tree_bytes(web / "node_modules"),
    }
    for field in ("raw", "gzip", "brotli"):
        values[f"initial_{field}"] = sum(files[key][field] for key in initial)
        values[f"total_{field}"] = sum(entry[field] for entry in files.values())
    content_hash = app / ".content-hash"
    lock = web / "bun.lock"
    return SampleResult(
        values,
        extra={
            "files": files,
            "initial_files": list(initial),
            "first_page_files": first_page,
            "html": FIRST_PAGE,
            "sidecar_bytes": sidecar_bytes,
            "reflex_version": reflex_version,
            "fixture_hash": content_hash.read_text().strip()
            if content_hash.is_file()
            else None,
            "bun_lock": f"sha256:{hashlib.sha256(lock.read_bytes()).hexdigest()}"
            if lock.is_file()
            else None,
            "compressors": {
                "zlib": zlib.ZLIB_RUNTIME_VERSION,
                "brotli": brotli.__version__,
            },
        },
    )


def copy_example(name: str, dest: Path) -> None:
    """Copy the files git tracks of ``examples/<name>`` to a new directory.

    The example comes from the git checkout of the working directory, whatever
    reflex is measured, so every subject builds the same app.

    Args:
        name: The example app, e.g. ``playground``.
        dest: Where to copy it.

    Raises:
        FileNotFoundError: When the working directory is not in a checkout that
            has the example.
    """
    example = f"examples/{name}"
    root = git_root(Path.cwd())
    listing = git(root, "ls-files", "-z", "--", example) if root is not None else None
    if root is None or not listing:
        msg = f"{example} is not tracked in a git checkout around {Path.cwd()}; run reflex-bench from the reflex repository"
        raise FileNotFoundError(msg)
    for tracked in filter(None, listing.split("\0")):
        source = root / tracked
        # A tracked file deleted in the work tree is left out.
        if source.is_file():
            target = dest / PurePosixPath(tracked).relative_to(example)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def stage_app(app: str, dest: Path) -> tuple[str, dict[str, str]]:
    """Copy the example an app lives in, and say how to select the app.

    Args:
        app: ``playground`` or one of :data:`PAGE_APPS`.
        dest: Where to copy the example.

    Returns:
        The example's committed content hash and the environment that selects
        the app: ``PAGES_APP`` for the apps of ``examples/pages``.
    """
    if app in PAGE_APPS:
        copy_example(PAGES, dest)
        env = {"PAGES_APP": app}
    else:
        copy_example(app, dest)
        env = {}
    return (dest / HASH_FILE).read_text().strip(), env


@benchmark(
    id="size.export",
    suites=("pr", "daily", "pages"),
    kind="track",
    params={"app": ["playground", *PAGE_APPS]},
    # The page apps need rx.ui, which the releases `daily` backfills lack; the
    # macro runner measures the playground alone.
    suite_params={"pr": {"app": ["playground"]}, "daily": {"app": ["playground"]}},
    metrics=METRICS,
    # One run: the sizes are exact and the build time is reported, not compared.
    runs=1,
    # The export's 10 minutes plus 1 minute to copy the app.
    setup_timeout=EXPORT_TIMEOUT_S + 60,
    # One sample; the export in setup takes most of the time.
    estimate=20,
)
class ExportSize:
    """Export an example app for production and measure its bundle and footprint."""

    build_time: float = 0.0

    def setup(self, ctx: Context) -> None:
        """Record the fixture, copy the app into the work directory and export it.

        Each session (instance and arm) gets its own export, kept with the work
        directory; only reflex's data directory (bun) lives in the cache
        directory.

        Args:
            ctx: The benchmark context; ``app`` names the app.
        """
        name, app = ctx.params["app"], ctx.workdir / "app"
        content_hash, env = stage_app(name, app)
        ctx.fixture = {"name": name, "content_hash": content_hash, "params": {}}
        self.build_time = (
            run_cli(
                ctx.subject.python,
                EXPORT_ARGS,
                cwd=app,
                env={
                    **ctx.env,
                    **env,
                    **cache_env(reflex_dir=ctx.cache_dir / "reflex"),
                },
                timeout=EXPORT_TIMEOUT_S,
            )
            .check()
            .wall_s
        )

    def sample(self, ctx: Context) -> SampleResult:
        """Measure the export on disk.

        Args:
            ctx: The benchmark context.

        Returns:
            Every metric, with the per-file breakdown as extra data.
        """
        result = measure_export(
            ctx.workdir / "app", reflex_version=ctx.subject.reflex_version
        )
        return SampleResult(
            {**result.values, "build_time": self.build_time}, result.extra
        )
