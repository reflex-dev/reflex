"""Tab through each page and check focus is visible; exercise the mobile drawer.

Usage: uv run python scripts/a11y.py [base_url] [out_dir]
"""

import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None

FOCUS_INFO = """() => {
  const e = document.activeElement;
  const s = getComputedStyle(e);
  const name = e.getAttribute('aria-label') || e.innerText || e.getAttribute('placeholder') || e.tagName;
  const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
  return {tag: e.tagName, role: e.getAttribute('role'), name: name.trim().slice(0, 40), ring};
}"""


def main():
    """Print each tab stop and whether it shows a focus indicator."""
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        for path, stops in (
            ("/", 16),
            ("/orders", 18),
            ("/customers", 12),
            ("/settings", 16),
        ):
            page.goto(BASE + path)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            missing = []
            names = []
            for _ in range(stops):
                page.keyboard.press("Tab")
                info = page.evaluate(FOCUS_INFO)
                names.append(info["name"])
                if not info["ring"]:
                    missing.append(info)
            print(path, "stops:", names)
            print(path, "without focus indicator:", missing)
            if OUT and path == "/orders":
                page.screenshot(path=OUT / "focus-orders.png")
        # Mobile drawer with the keyboard.
        page.set_viewport_size({"width": 375, "height": 812})
        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        page.get_by_role("button", name="Open navigation").focus()
        page.keyboard.press("Enter")
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        page.keyboard.press("Tab")
        print("drawer focus:", page.evaluate(FOCUS_INFO))
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        print("drawer closes on Escape; focus back on:", page.evaluate(FOCUS_INFO))
        page.get_by_role("button", name="Open navigation").click()
        page.get_by_role("dialog").get_by_role("link", name="Orders").click()
        expect(page).to_have_url(BASE + "/orders")
        expect(page.get_by_role("dialog")).to_be_hidden()
        print("drawer link navigates and closes")
        width = page.evaluate("() => document.documentElement.scrollWidth")
        print("375px page scroll width:", width)
        browser.close()


if __name__ == "__main__":
    main()
