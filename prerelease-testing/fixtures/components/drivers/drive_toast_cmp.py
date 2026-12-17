"""Drive toastapp: same-id updates, Var messages, z-order over dialogs, inline-provider styling, fallback alerts."""
import json, sys, time
from playwright.sync_api import sync_playwright

base, label, out, shots = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3], sys.argv[4]
TOASTS = """() => [...document.querySelectorAll('[data-sonner-toast]')].map(t => {
  const r = t.getBoundingClientRect(); const top = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
  const cs = getComputedStyle(t); const sec = t.closest('section');
  return {title: t.querySelector('[data-title]')?.innerText ?? null, desc: t.querySelector('[data-description]')?.innerText ?? null,
    type: t.getAttribute('data-type'), bg: cs.backgroundColor, color: cs.color, border: cs.borderTopColor,
    on_top: !!(top && t.contains(top)), top_el: top ? top.tagName + '.' + (top.className && top.className.baseVal === undefined ? top.className : '') : null,
    in_container: !!t.closest('#themed-container'), in_radix_root: !!t.closest('.radix-themes'),
    section_parent: sec ? (sec.parentElement === document.body ? 'BODY' : sec.parentElement.tagName + '#' + sec.parentElement.id + '.' + sec.parentElement.className) : null,
    theme: t.closest('[data-sonner-theme]')?.getAttribute('data-sonner-theme') ?? t.closest('ol')?.getAttribute('data-sonner-theme')};
})"""
console, steps, alerts = [], [], []
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(color_scheme="light"); page = ctx.new_page()
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: console.append(f"PAGEERROR: {e}"))
    page.on("response", lambda r: r.status >= 400 and console.append(f"HTTP {r.status} {r.url}"))
    def on_dialog(d):
        alerts.append(d.message); d.accept()
    page.on("dialog", on_dialog)
    def fresh(path="/"):
        page.goto(base + path); page.wait_for_selector("#t-plain"); time.sleep(1.5)
    def snap(name, shot=False):
        time.sleep(0.9); s = {"step": name, "toasts": page.evaluate(TOASTS)}; steps.append(s); print(json.dumps(s))
        if shot: page.screenshot(path=f"{shots}/{label}-{name}.png")
    for bid, twice in [("t-plain", False), ("t-same", True), ("t-be-same", True), ("t-be-plain", True), ("t-var", True), ("t-var-none", True),
                       ("t-var-desc", True), ("t-var-desc-none", True), ("t-str-title", True), ("t-desc-only", True)]:
        fresh(); page.click(f"#{bid}"); snap(f"{bid}-1")
        if twice:
            page.click(f"#{bid}"); snap(f"{bid}-2")
    fresh(); page.click("#open-dlg"); page.wait_for_selector("#dlg-content"); time.sleep(0.5); page.click("#t-in-dlg"); snap("dialog", shot=True)
    fresh(); page.click("#open-alert"); page.wait_for_selector("#alert-content"); time.sleep(0.5); page.click("#t-in-alert"); snap("alert", shot=True)
    page.click("#act-alert"); snap("alert-action")
    fresh(); page.click("#t-plain"); snap("light-mode", shot=True); page.click("#toggle"); page.click("#t-same"); snap("dark-mode", shot=True)
    fresh("/noprovider"); page.click("#t-fallback"); time.sleep(1); page.click("#t-fallback-title"); snap("noprovider")
    b.close()
json.dump({"label": label, "steps": steps, "alerts": alerts, "console": console}, open(out, "w"), indent=1)
print("ALERTS:", alerts)
print("CONSOLE:", *console, sep="\n  ")
