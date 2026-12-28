"""Javascript functions for working with the browser."""

from reflex.vars import Var
from reflex.vars.function import ArgsFunctionOperation, FunctionStringVar

WINDOW_OPEN = FunctionStringVar.create("window.open")

# Reading ``origin`` off a cross-origin opener throws rather than returning a
# mismatch, so an unreachable opener has to be caught as well as tested for.
_RESOLVE_OPENER = """
        let opener = null;
        try {
            opener =
                window.opener && window.opener.origin === origin
                    ? window.opener
                    : null;
        } catch (_error) {
            opener = null;
        }
"""

# ``fallback_url`` is where a window with no reachable opener goes, so that one
# is not left parked with nothing to close it. Omitted, it stays put as before.
CLOSE_POPUP = ArgsFunctionOperation.create(
    ("origin", "close_timeout", "fallback_url"),
    return_expr=Var(
        """{"""
        + _RESOLVE_OPENER
        + """
        if (opener) {
            setTimeout(() => window.close(), close_timeout);
        } else if (fallback_url) {
            window.location.assign(fallback_url);
        }
    }"""
    ),
)
POST_MESSAGE_AND_CLOSE_POPUP = ArgsFunctionOperation.create(
    ("payload", "origin", "close_timeout", "fallback_url"),
    return_expr=Var(
        """{"""
        + _RESOLVE_OPENER
        + """
        if (opener) {
            opener.postMessage(payload, origin);
            setTimeout(() => window.close(), close_timeout);
        } else if (fallback_url) {
            window.location.assign(fallback_url);
        }
    }"""
    ),
)
