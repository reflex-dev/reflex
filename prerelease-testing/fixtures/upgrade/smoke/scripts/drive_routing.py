"""Drive the routing probe app; print one JSON record per step (comparable across versions).

Usage: drive_routing.py <base_url> <out.json>
"""

import json
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
OUT = sys.argv[2]
BENIGN = ("HydrateFallback", "[vite]", "React DevTools", "Disconnect websocket on page navigation", "reactrouter.com/start")


def text(page, sel):
    loc = page.locator(sel)
    return loc.first.inner_text().strip() if loc.count() else None


def main():
    steps, console, errors, bad = [], [], [], []
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.on("console", lambda m: console.append(f"{m.type}:{m.text[:200]}") if m.type in ("error", "warning") or not any(x in m.text for x in BENIGN) else None)
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        def snap(name, settle=1200):
            page.wait_for_timeout(settle)
            body = page.locator("body").inner_text()
            rec = {
                "step": name,
                "path": page.url.removeprefix(BASE),
                "title": text(page, "#title"),
                "pid": text(page, "#pid"),
                "loads": text(page, "#loads"),
                "params": text(page, "#params"),
                "is_404": "404" in body,
                "body_head": body[:80].replace("\n", " | "),
            }
            steps.append(rec)
            print(json.dumps(rec))

        def goto(path):
            return page.goto(BASE + path, wait_until="load")

        def click(sel):
            page.click(sel)

        r = goto("/"); page.wait_for_selector("#loads"); snap("load /")
        click("#clear"); snap("clear")
        click("#nav-p1"); snap("client -> /post/1")
        click("#nav-pabc"); snap("client -> /post/abc (same route, new arg)")
        click("#nav-about"); snap("client -> /about")
        page.go_back(); snap("back -> /post/abc")
        page.go_forward(); snap("forward -> /about")
        click("#nav-files"); snap("client -> /files/a/b/c")
        click("#nav-missing"); snap("client -> /missing/page (404)")
        page.go_back(); snap("back -> /files/a/b/c")
        r = goto("/post/42"); steps.append({"step": "http /post/42", "status": r.status}); snap("reload /post/42")
        page.reload(); snap("F5 /post/42")
        r = goto("/post/hello%20world"); snap("reload /post/hello%20world")
        r = goto("/files/x/y"); steps.append({"step": "http /files/x/y", "status": r.status}); snap("reload /files/x/y")
        r = goto("/about"); steps.append({"step": "http /about", "status": r.status}); snap("reload /about")
        r = goto("/missing/page"); steps.append({"step": "http /missing/page", "status": r.status}); snap("reload /missing/page")
        click("#nav-p1") if page.locator("#nav-p1").count() else None; snap("from 404 -> /post/1 (if nav present)")
        r = goto("/post/"); steps.append({"step": "http /post/", "status": r.status}); snap("reload /post/ (no arg)")
        r = goto("/?q=1"); snap("reload /?q=1")
        b.close()
    json.dump({"steps": steps, "console": console, "page_errors": errors, "http_errors": bad}, open(OUT, "w"), indent=1)
    print("CONSOLE", json.dumps(console, indent=0)); print("PAGE_ERRORS", errors); print("HTTP>=400", bad)


main()
