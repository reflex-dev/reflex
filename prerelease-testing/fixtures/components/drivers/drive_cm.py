"""Toggle color mode across pages; record html class, mode text and computed text color of probe elements."""
import json, sys, time
from playwright.sync_api import sync_playwright

base, label, out = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
shots = sys.argv[4] if len(sys.argv) > 4 else None
SNAP = """() => {
  const col = (sel) => { const e = document.querySelector(sel); if (!e) return null;
     const t = e.closest('.radix-themes'); return [getComputedStyle(e).color, t ? t.className.replace(/\\s+/g,' ') : null]; };
  return {path: location.pathname, html: document.documentElement.className, style: document.documentElement.style.colorScheme,
    mode: document.querySelector('#mode-text')?.innerText,
    body_bg: getComputedStyle(document.body).backgroundColor,
    probe_home: col('#probe-home'), memo: col('#memo-card'), fe: col('.fe-card'), forced_light: col('#forced-light'),
    forced_dark: col('#forced-dark'), big: col('.big-card'), n_big: document.querySelectorAll('.big-card').length,
    n_root_theme: document.querySelectorAll('[data-is-root-theme="true"]').length};
}"""
console, steps = [], []
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(color_scheme="light"); page = ctx.new_page()
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: console.append(f"PAGEERROR: {e}"))
    page.on("response", lambda r: r.status >= 400 and console.append(f"HTTP {r.status} {r.url}"))
    def snap(name):
        time.sleep(0.8); s = page.evaluate(SNAP); s["step"] = name; steps.append(s); print(json.dumps(s))
        if shots: page.screenshot(path=f"{shots}/{label}-{name}.png")
    page.goto(base + "/"); page.wait_for_selector("#toggle"); time.sleep(2); snap("home-initial")
    page.click("#toggle"); snap("home-after-toggle")
    page.click("#nav-memo"); page.wait_for_selector("#memo-card"); snap("memo-after-nav")
    page.click("#toggle"); snap("memo-after-toggle2")
    page.click("#nav-big"); page.wait_for_selector(".big-card"); snap("big-after-nav")
    page.click("#cm-btn"); snap("big-after-cmbtn")
    page.reload(); page.wait_for_selector(".big-card"); time.sleep(1.5); snap("big-after-reload")
    page.go_back(); page.wait_for_selector("#memo-card"); snap("memo-after-back")
    page.click("#nav-home"); page.wait_for_selector("#probe-home"); page.click("#toggle"); snap("home-toggle3")
    b.close()
json.dump({"label": label, "steps": steps, "console": console}, open(out, "w"), indent=1)
print("CONSOLE:", *console, sep="\n  ")
