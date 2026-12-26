"""Reuse of a real production frontend build across `reflex export` runs.

The unit tests drive the cache against a synthetic `.web`, which cannot see a
file or variable that the real compile or the CLI adds later. This runs the CLI
twice, as a deployment does, and asserts that the second run reuses the build.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from reflex_base import constants

import reflex.utils.prerequisites as prerequisites
from reflex.testing import AppHarnessProd
from reflex.utils import build_cache

_HIT_LINE = "Reusing cached production frontend build."
_COMPRESSED_SUFFIXES = {".gz", ".br", ".zst"}


def FrontendBuildCacheApp():
    """A page with state, an event, and styling, so a hit restores a real bundle."""
    import reflex as rx

    class State(rx.State):
        clicks: int = 0

        @rx.event
        def click(self):
            self.clicks += 1

    def index():
        return rx.el.main(
            rx.heading("Frontend build cache"),
            rx.button("Click", on_click=State.click, class_name="font-bold"),
            rx.text(State.clicks),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(scope="module")
def cached_app(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarnessProd, None, None]:
    """Initialize the app's directory without starting its servers.

    Yields:
        The harness whose app directory the exports run in.
    """
    harness = AppHarnessProd.create(
        root=tmp_path_factory.mktemp("frontend_build_cache"),
        app_source=FrontendBuildCacheApp,
    )
    harness._initialize_app()
    try:
        yield harness
    finally:
        harness.stop()


def _export(app_path: Path) -> list[str]:
    """Export the frontend with the cache enabled, as a deployment would.

    Args:
        app_path: The app directory.

    Returns:
        The lines the export printed.
    """
    result = subprocess.run(
        [sys.executable, "-m", "reflex", "export", "--frontend-only", "--no-zip"],
        cwd=app_path,
        env={
            **os.environ,
            "REFLEX_FRONTEND_BUILD_CACHE": "true",
            "REFLEX_TELEMETRY_ENABLED": "false",
        },
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.splitlines()


def _bundle_digests(static_dir: Path) -> dict[str, str]:
    """Digest the served files, leaving out the compressed sidecars.

    Compression stamps the time into its sidecars, so only the files they
    compress compare across builds.

    Args:
        static_dir: The static output directory.

    Returns:
        A content digest per served file, by relative path.
    """
    return {
        path.relative_to(static_dir).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(static_dir.rglob("*"))
        if path.is_file() and path.suffix not in _COMPRESSED_SUFFIXES
    }


@pytest.mark.skipif(
    constants.IS_WINDOWS, reason="Frontend build cache is disabled on Windows"
)
def test_repeat_export_reuses_the_build(cached_app: AppHarnessProd):
    """The second of two identical exports restores the first one's bundle."""
    web_dir = cached_app.app_path / prerequisites.get_web_dir()
    static_dir = web_dir / constants.Dirs.STATIC

    first = _export(cached_app.app_path)
    assert _HIT_LINE not in first
    assert (web_dir / build_cache._CACHE_DIR / "current").is_dir()
    bundles = _bundle_digests(static_dir)
    assert bundles

    second = _export(cached_app.app_path)
    assert _HIT_LINE in second
    assert _bundle_digests(static_dir) == bundles
