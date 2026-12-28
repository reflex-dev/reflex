"""Miscellaneous functions for the experimental package."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from reflex_base.vars import Var


def is_page_meta_set(value: str | Var | None) -> bool:
    """Whether a page title, description or image was explicitly provided.

    Empty strings mean "unset" and fall back to the default; Vars always
    count as provided.

    Args:
        value: The metadata value to check.

    Returns:
        Whether the value should be used instead of the default.
    """
    return value is not None and (not isinstance(value, str) or bool(value))


def get_module_path(module_name: str) -> Path | None:
    """Check if a module exists and return its path.

    This function searches for a module by navigating through the module hierarchy
    in each path of sys.path, checking for both .py files and packages with __init__.py.

    Args:
        module_name: The name of the module to search for (e.g., "package.submodule").

    Returns:
        The path to the module file if found, None otherwise.
    """
    parts = module_name.split(".")

    # Check each path in sys.path
    for path in sys.path:
        current_path = Path(path)

        # Navigate through the module hierarchy
        for i, part in enumerate(parts):
            potential_file = current_path / (part + ".py")
            potential_dir = current_path / part

            if (potential_dir / "__init__.py").is_file():
                current_path = potential_dir
            elif potential_file.is_file():
                # We encountered a file, but we can't continue deeper
                if i == len(parts) - 1:
                    return potential_file
                return None  # Can't continue deeper
            elif potential_dir.is_dir():
                # It's a package, so we can continue deeper
                current_path = potential_dir
            else:
                break  # Path doesn't exist, break out of the loop
        else:
            return current_path / "__init__.py"  # Made it through all parts

    return None


async def run_in_thread(func: Callable) -> Any:
    """Run a function in a separate thread.

    Use it in a background event to keep the event queue free.
    The function runs in a copy of the caller's context, so it can write the
    state that the calling event holds the lock on, as the event itself can.

    Args:
        func: The non-async function to run.

    Returns:
        Any: The return value of the function.

    Raises:
        ValueError: If the function is an async function.
    """
    if inspect.iscoroutinefunction(func):
        msg = "func must be a non-async function"
        raise ValueError(msg)
    return await asyncio.get_running_loop().run_in_executor(
        None, contextvars.copy_context().run, func
    )


# Global lock for thread-safe sys.path manipulation
_sys_path_lock = threading.RLock()


@contextlib.contextmanager
def with_cwd_in_syspath():
    """Temporarily add current working directory to sys.path in a thread-safe manner.

    This context manager temporarily prepends the current working directory to sys.path,
    ensuring that modules in the current directory can be imported. The original sys.path
    is restored when exiting the context.

    Yields:
        None
    """
    with _sys_path_lock:
        orig_sys_path = sys.path.copy()
        sys.path.insert(0, str(Path.cwd()))
        try:
            yield
        finally:
            sys.path[:] = orig_sys_path


def preload_color_theme(default_color_mode: str = "system"):
    """Create a script component that preloads the color theme to prevent FOUC.

    This script runs immediately in the document head before React hydration,
    reading the saved theme from localStorage and applying the correct CSS classes
    to prevent flash of unstyled content.

    Args:
        default_color_mode: The color mode to apply when the browser has no saved
            theme. Must match the compiled context default so the pre-hydration
            paint agrees with React.

    Returns:
        Script: A script component to add to App.head_components
    """
    from reflex_components_core.el.elements.scripts import Script

    # Create direct inline script content (like next-themes dangerouslySetInnerHTML)
    script_content = f"""
// Only run in browser environment, not during SSR
if (typeof document !== 'undefined') {{
    try {{
        const theme = localStorage.getItem("theme") || {default_color_mode!r};
        const systemPreference = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        const resolvedTheme = theme === "system" ? systemPreference : theme;

        // Apply theme immediately - blocks until complete
        // Use classList to avoid overwriting other classes
        document.documentElement.classList.remove("light", "dark");
        document.documentElement.classList.add(resolvedTheme);
        document.documentElement.style.colorScheme = resolvedTheme;

    }} catch (e) {{
        // Fallback to system preference on any error (resolve "system" to actual theme)
        const fallbackTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        document.documentElement.classList.remove("light", "dark");
        document.documentElement.classList.add(fallbackTheme);
        document.documentElement.style.colorScheme = fallbackTheme;
    }}
}}
"""

    return Script.create(script_content)
