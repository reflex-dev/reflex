"""Tests for the popup scripts in ``reflex_auth.message_listener.funcs``."""

from reflex_auth.message_listener.funcs import (
    CLOSE_POPUP,
    POST_MESSAGE_AND_CLOSE_POPUP,
    WINDOW_OPEN,
)

# Reading ``origin`` off a cross-origin opener throws, so both scripts resolve
# the opener inside a try block before using it.
RESOLVE_OPENER = (
    "        let opener = null;\n"
    "        try {\n"
    "            opener =\n"
    "                window.opener && window.opener.origin === origin\n"
    "                    ? window.opener\n"
    "                    : null;\n"
    "        } catch (_error) {\n"
    "            opener = null;\n"
    "        }\n"
    "\n"
)


def test_window_open_script():
    """The popup opener passes its three arguments straight to ``window.open``."""
    assert (
        str(WINDOW_OPEN("https://idp.example/login", "login", "width=600"))
        == '(window.open("https://idp.example/login", "login", "width=600"))'
    )


def test_post_message_and_close_popup_script():
    """The popup posts to a same-origin opener, or leaves for the fallback URL."""
    script = POST_MESSAGE_AND_CLOSE_POPUP(
        {"type": "post_auth"}, "https://app.example", 500, "/home"
    )
    assert str(script) == (
        "(((payload, origin, close_timeout, fallback_url) => {\n"
        + RESOLVE_OPENER
        + "        if (opener) {\n"
        "            opener.postMessage(payload, origin);\n"
        "            setTimeout(() => window.close(), close_timeout);\n"
        "        } else if (fallback_url) {\n"
        "            window.location.assign(fallback_url);\n"
        "        }\n"
        '    })(({ ["type"] : "post_auth" }), "https://app.example", 500, "/home"))'
    )


def test_close_popup_script():
    """The logout popup closes under a same-origin opener, else stays put."""
    assert str(CLOSE_POPUP("https://app.example", 500)) == (
        "(((origin, close_timeout, fallback_url) => {\n"
        + RESOLVE_OPENER
        + "        if (opener) {\n"
        "            setTimeout(() => window.close(), close_timeout);\n"
        "        } else if (fallback_url) {\n"
        "            window.location.assign(fallback_url);\n"
        "        }\n"
        '    })("https://app.example", 500))'
    )
