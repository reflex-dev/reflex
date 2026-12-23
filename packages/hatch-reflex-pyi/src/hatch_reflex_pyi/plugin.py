"""Hatch build hook that generates .pyi stub files for Reflex component packages."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class ReflexPyiBuildHook(BuildHookInterface):
    """Build hook that generates .pyi stubs for component packages."""

    PLUGIN_NAME = "reflex-pyi"

    def _src_dir(self) -> pathlib.Path | None:
        """Find the source directory under src/.

        Returns:
            The source directory path, or None if not found.
        """
        src = pathlib.Path(self.root) / "src"
        if not src.is_dir():
            return None
        children = [
            d for d in src.iterdir() if d.is_dir() and not d.name.startswith(".")
        ]
        return children[0] if len(children) == 1 else None

    def _marker(self) -> pathlib.Path:
        """Get the marker file path.

        Returns:
            The marker file path.
        """
        return (
            pathlib.Path(self.directory)
            / f".{self.metadata.name}-{self.metadata.version}.pyi_generated"
        )

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        """Generate .pyi stubs before the build.

        Args:
            version: The version being built.
            build_data: Additional build data.
        """
        if self._marker().exists():
            return

        src_dir = self._src_dir()
        if src_dir is None:
            return

        try:
            from reflex_base.utils.pyi_generator import PyiGenerator  # noqa: F401
        except ImportError:
            # reflex-base is not installed — skip pyi generation.
            # Pre-generated .pyi files in the sdist will be used.
            return

        # uv can build a wheel and an editable install from one checkout at once,
        # so the stubs are generated in a copy and moved into place one by one:
        # the other build never finds one missing or half written. The copy lives
        # in __pycache__, which builds and git skip, on the same file system.
        cache_dir = src_dir / "__pycache__"
        cache_dir.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache_dir) as staging_dir:
            staged_dir = pathlib.Path(staging_dir) / src_dir.name
            shutil.copytree(
                src_dir,
                staged_dir,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyi"),
            )
            # Run from the copy's parent so _path_to_module_name produces valid
            # import names (e.g. "reflex_components_core.core.banner" instead of
            # "packages.reflex-components-core.src.reflex_components_core.core.banner").
            subprocess.run(
                [sys.executable, "-m", "reflex_base.utils.pyi_generator", src_dir.name],
                cwd=staging_dir,
                check=True,
            )
            stubs = {stub.relative_to(staged_dir) for stub in staged_dir.rglob("*.pyi")}
            for stub in stubs:
                (staged_dir / stub).replace(src_dir / stub)

        for stub in src_dir.rglob("*.pyi"):
            relative = stub.relative_to(src_dir)
            if relative not in stubs and "__pycache__" not in relative.parts:
                stub.unlink(missing_ok=True)
        self._marker().touch()
