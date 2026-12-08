"""Verifier driver: reporter's get_state_flow step + verify_hint. Usage: verify_drive.py BASE OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
res = {"console": [], "pageerrors": [], "failed": []}


def txt(page, id_):
    loc = page.locator(f"#{id_}")
    return loc.inner_text() if loc.count() else None


def log_lines(page):
    return page.locator("#log > *").all_inner_texts()


def wait_for(pred, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.1)
    return False


def open_page(b, tag):
    ctx = b.new_context()
    page = ctx.new_page()
    page.on("console", lambda m: res["console"].append(f"{tag} [{m.type}] {m.text[:300]}"))
    page.on("pageerror", lambda e: res["pageerrors"].append(f"{tag} {str(e)[:300]}"))
    page.on("response", lambda r: res["failed"].append(f"{tag} HTTP {r.status} {r.url}") if r.status >= 400 else None)
    page.goto(BASE + "/")
    page.wait_for_selector("#counter", timeout=90000)
    wait_for(lambda: txt(page, "counter") == "0" and (txt(page, "mytok") or "") != "", 60)
    return page


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    peer = open_page(b, "B")
    res["peer_token"] = txt(peer, "mytok")
    page = open_page(b, "A")
    res["own_token"] = txt(page, "mytok")
    page.locator("#btn-get_state_flow").dispatch_event("click")
    wait_for(lambda: any(l.startswith("Other.value") for l in log_lines(page)), 30)
    res["get_state_flow"] = log_lines(page)
    page.locator("#btn-clear_log").dispatch_event("click")
    wait_for(lambda: log_lines(page) == [], 10)
    page.fill("#peer", res["peer_token"])
    page.locator("#peer").blur()
    time.sleep(1)
    page.locator("#btn-verify_hint").dispatch_event("click")
    wait_for(lambda: any(l.startswith("VD") for l in log_lines(page)), 30)
    res["verify_hint"] = log_lines(page)
    res["peer_other_after"] = txt(peer, "other")
    page.screenshot(path=str(OUT.with_suffix(".png")), full_page=False)
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps({k: res[k] for k in ("get_state_flow", "verify_hint", "peer_other_after")}, indent=1))
print("pageerrors", res["pageerrors"], "failed", res["failed"])
