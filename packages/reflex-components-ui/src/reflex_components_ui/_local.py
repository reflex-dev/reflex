"""Link JavaScript of the app's own into the app, beside the python file that names it.

`rx.ui.SDKComponent.local` wraps a React component such a module exports, and
`rx.ui.js.module` reads functions from one into a primitive defined in Python:
both ship the module the same way.
"""

from __future__ import annotations

import sys
from pathlib import Path

# What a module of an app's own may import beside it.
MODULE_FILES = frozenset((
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".css",
    ".json",
))


def link(path: str, stack_level: int) -> str:
    """Link a module of the app's own, and every file it may import, into the app.

    The module, and every script, style and JSON file in its directory and
    the directories under it (but ``node_modules`` and hidden ones), are
    linked as shared assets, at the same places relative to each other: the
    module's relative imports resolve.

    Args:
        path: The module, relative to the python file that names it, such as
            ``js/knob.jsx``.
        stack_level: How many frames above this function's caller that file is:
            1 when the caller is the function the app calls.

    Returns:
        The path a page or a module imports the module by.
    """
    # Reflex runs every app that renders rx.ui, but is no dependency of
    # this package.
    from reflex.assets import asset

    caller = Path(sys._getframe(stack_level + 1).f_code.co_filename).parent
    module = caller / path
    for file in sorted(module.parent.rglob("*")):
        parts = file.relative_to(module.parent).parts
        if (
            file.suffix in MODULE_FILES
            and file != module
            and not any(p == "node_modules" or p.startswith(".") for p in parts)
        ):
            asset(
                file.relative_to(caller).as_posix(),
                shared=True,
                _stack_level=stack_level + 2,
            )
    return asset(path, shared=True, _stack_level=stack_level + 2).importable_path
