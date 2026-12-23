"""Shared Playwright helpers for driving the sample apps."""
import contextlib
import sys
from playwright.sync_api import sync_playwright, expect


@contextlib.contextmanager
def session(base, *, color_scheme="light", js=True, slow_net=False, browser_name="chromium"):
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        ctx = browser.new_context(color_scheme=color_scheme, java_script_enabled=js)
        page = ctx.new_page()
        logs = []
        page.on("console", lambda m: logs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        page.on("requestfailed", lambda r: logs.append(("requestfailed", r.url)))
        try:
            yield page, logs
        finally:
            browser.close()


def report(logs, label=""):
    print(f"--- console problems {label}: {len(logs)}")
    for t, m in logs:
        print(f"  [{t}] {m[:500]}")


def step(name, fn):
    try:
        fn()
        print(f"PASS {name}")
    except Exception as e:  # noqa: BLE001
        msg = str(e).splitlines()
        print(f"FAIL {name}: {' | '.join(msg[:6])[:700]}")
