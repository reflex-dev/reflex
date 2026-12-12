"""Plugin-presence guards for optional plugin integrations.

A plugin owns state and wiring that exist only when the app configured it:
``AuthPlugin`` owns ``AuthUserState`` and the enforcement registry, ``MCPPlugin``
owns the MCP endpoint and its token store. Library code that integrates with a
plugin therefore has to answer "did this app enable the plugin?" before it
touches any of that -- and in an app that did not, reaching for it is not a
harmless no-op. Loading a plugin-owned state, for one, grafts it onto a state
tree the frontend never compiled, so every update computed for it reaches the
client as a dispatch error for a state it does not know.

``requires_plugin`` is that question as a decorator, so a helper doing
plugin-dependent work declares the dependency where its signature is instead of
opening with a hand-written early return::

    @requires_plugin(AuthPlugin)
    async def _audit(self, action: AuditAction, outcome: AuditOutcome) -> None:
        # Only ever runs in an app that configured the AuthPlugin.
        from reflex_auth.enforcement import _auth_user_for_state
        ...

Reusing this for another plugin:

- Decorate the *whole* helper. When only part of a function is
  plugin-dependent, split that part into its own decorated helper rather than
  guarding inline -- the guard then stays visible at the definition instead of
  being buried mid-body (``OIDCAuthState._reset_session``, which always clears
  its own cookies and delegates the plugin-owned half, is the worked example).
- ``default`` is what every caller gets when the plugin is absent, so it has to
  be a value they already handle. It defaults to ``None``, which suits the
  ``-> None`` helpers and any "no result" return; a guarded helper returning
  ``bool`` wants an explicit ``default=False``.
- The question is *configuration*, not authorization: "is this plugin part of
  the app" and never "may this user do that". Auth decisions belong in
  ``reflex_auth.enforcement``.
- An unreadable config answers "absent" rather than raising: a plugin-presence
  check must not turn a config problem into a failure inside an unrelated flow.

Tests: the guard resolves ``has_plugin`` from this module at call time, so a
test can fake a configured plugin with
``monkeypatch.setattr(guards, "has_plugin", lambda plugin_type: True)`` --
see the ``stub_has_auth_plugin`` fixture in ``tests/units/reflex_auth/conftest.py``.
"""

from __future__ import annotations

import contextlib
import functools
import inspect
from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar, cast

from reflex.config import get_config
from reflex.plugins.base import Plugin

_P = ParamSpec("_P")
_R = TypeVar("_R")
_PluginT = TypeVar("_PluginT", bound=Plugin)


def configured_plugin(plugin_type: type[_PluginT]) -> _PluginT | None:
    """Return the app's configured instance of ``plugin_type``, if any.

    Reads ``rx.Config(plugins=[...])``, the one place a plugin is enabled, so
    the answer is the same in every process that loaded the config -- frontend
    compile, backend worker, or a bare import in a test.

    Args:
        plugin_type: The plugin class to look for.

    Returns:
        The configured plugin instance, or ``None`` when the app did not
        configure one (or the config cannot be read at all).
    """
    with contextlib.suppress(Exception):
        return next(
            (p for p in get_config().plugins if isinstance(p, plugin_type)), None
        )
    return None


def has_plugin(plugin_type: type[Plugin]) -> bool:
    """Check whether the app configured ``plugin_type``.

    Args:
        plugin_type: The plugin class to look for.

    Returns:
        Whether an instance of it is configured.
    """
    return configured_plugin(plugin_type) is not None


def requires_plugin(
    plugin_type: type[Plugin], *, default: Any = None
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """Skip the decorated helper unless ``plugin_type`` is configured.

    The presence check runs per call (the module docstring covers why, and what
    to weigh when reusing this): the decorated function's body never executes
    in an app without the plugin, and callers get ``default`` instead. Sync and
    async helpers are both supported -- an async one stays awaitable and
    resolves to ``default``.

    Args:
        plugin_type: The plugin the decorated helper depends on.
        default: The value returned when the plugin is absent.

    Returns:
        A decorator wrapping the helper in the presence check.
    """

    def _decorator(func: Callable[_P, _R]) -> Callable[_P, _R]:
        """Wrap ``func`` in the plugin-presence check.

        Args:
            func: The plugin-dependent helper.

        Returns:
            The guarded helper, with the signature of the original.
        """
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def _async_guarded(*args: _P.args, **kwargs: _P.kwargs) -> Any:
                """Await ``func`` when the plugin is configured.

                Args:
                    *args: The positional arguments of the call.
                    **kwargs: The keyword arguments of the call.

                Returns:
                    What ``func`` returns, or ``default`` without the plugin.
                """
                if not has_plugin(plugin_type):
                    return default
                return await func(*args, **kwargs)

            return cast("Callable[_P, _R]", _async_guarded)

        @functools.wraps(func)
        def _guarded(*args: _P.args, **kwargs: _P.kwargs) -> Any:
            """Call ``func`` when the plugin is configured.

            Args:
                *args: The positional arguments of the call.
                **kwargs: The keyword arguments of the call.

            Returns:
                What ``func`` returns, or ``default`` without the plugin.
            """
            if not has_plugin(plugin_type):
                return default
            return func(*args, **kwargs)

        return cast("Callable[_P, _R]", _guarded)

    return _decorator
