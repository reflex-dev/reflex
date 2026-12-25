"""Check the real app head, including any newly added trackers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Requires Node")
def test_cookie_consent(monkeypatch) -> None:
    """Every optional script must register a callback before it can run."""
    monkeypatch.chdir(Path(__file__).resolve().parents[1])

    from reflex_docs.reflex_docs import app

    scripts = [item for item in app.head_components if item.tag in {"script", "Helmet"}]
    assert all(item.tag == "script" and len(item.children) == 1 for item in scripts)
    code = [item.children[0].contents._var_value for item in scripts]
    bootstrap = Path(__file__).parents[1] / "assets" / "cookie-consent.js"
    assert code[0] == bootstrap.read_text(encoding="utf-8")
    deferred = code[1:]
    assert len(deferred) == 2
    subprocess.run(
        ["node", "--test", str(Path(__file__).with_name("cookie-consent.test.mjs"))],
        check=True,
    )
    subprocess.run(
        [
            "node",
            "-e",
            """
const assert = require("node:assert/strict");
const vm = require("node:vm");
const scripts = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const callbacks = [];
const window = { __reflexCookieConsent: { whenAccepted: fn => callbacks.push(fn) } };
for (const script of scripts) vm.runInNewContext(script, { window });
assert.equal(callbacks.length, scripts.length);
assert.deepEqual(Object.keys(window), ["__reflexCookieConsent"]);
""",
        ],
        input=json.dumps(deferred),
        text=True,
        check=True,
    )


@pytest.mark.parametrize(
    "props",
    [
        {"integrity": "sha384-test"},
        {"cross_origin": "anonymous"},
        {"referrer_policy": "no-referrer"},
        {"type": "module"},
        {"defer": True},
    ],
)
def test_deferred_tracker_cannot_drop_script_attributes(props: dict) -> None:
    """Reject unsupported script attributes before generating a download."""
    import reflex as rx

    from reflex_docs.cookie_consent import consent_head

    source = rx.el.script(src="https://example.com/script.js", **props)
    with pytest.raises(ValueError, match=r"^Unsupported external tracker attributes$"):
        consent_head(source)


@pytest.mark.skipif(shutil.which("node") is None, reason="Requires Node")
@pytest.mark.parametrize(
    ("mode", "mode_at_load", "ready_state", "expected"),
    [
        ("all", "all", "loading", [0, "https://example.com/script.js"]),
        ("all", "essential", "loading", [0, 0]),
        ("all", "all", "complete", ["https://example.com/script.js"] * 2),
        ("essential", "essential", "complete", [0, 0]),
    ],
)
def test_external_tracker_waits_for_the_page(
    mode: str, mode_at_load: str, ready_state: str, expected: list
) -> None:
    """Download after the page has loaded, unless consent was withdrawn by then."""
    import reflex as rx

    from reflex_docs.cookie_consent import consent_head

    tracker = consent_head(rx.el.script(src="https://example.com/script.js"))[1]
    output = subprocess.run(
        [
            "node",
            "-e",
            """
const [code, mode, modeAtLoad, readyState] = process.argv.slice(1);
let onLoad;
const added = [];
const window = {
  __reflexCookieConsent: { mode, whenAccepted: (callback) => callback() },
  addEventListener: (name, callback) => { onLoad = callback; },
};
const document = {
  readyState,
  createElement: () => ({ setAttribute() {} }),
  head: { appendChild: (script) => added.push(script) },
};
const setTimeout = (callback) => callback();
eval(code);
const states = [added[0]?.src ?? 0];
window.__reflexCookieConsent.mode = modeAtLoad;
onLoad?.();
states.push(added[0]?.src ?? 0);
console.log(JSON.stringify(states));
""",
            tracker.children[0].contents._var_value,
            mode,
            mode_at_load,
            ready_state,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert json.loads(output) == expected
