"""Item 2: components that await their callback; raising triggers; throttle/debounce/temporal streams."""

import sys
import time

from qa_lib import Session, dump

url = sys.argv[1]
s = Session(url)
p = s.open("/")
out = {}
p.wait_for_function("!!(window.__trig && window.__trig.on_plain)")
out["trig_keys"] = p.evaluate("Object.keys(window.__trig)")
out["trig_src"] = p.evaluate("Object.fromEntries(Object.entries(window.__trig).map(([k, f]) => [k, f.toString().slice(0, 300)]))")

TRIG = """
async ([name, arg, timeoutMs]) => {
  const r = window.__trig[name](arg);
  const info = {type: typeof r, isThenable: !!r && typeof r.then === 'function', ctor: r && r.constructor && r.constructor.name};
  if (!info.isThenable) return info;
  const res = await Promise.race([
    Promise.resolve(r).then((v) => ({ok: true, v: JSON.stringify(v)}), (e) => ({ok: false, e: String(e && e.message || e)})),
    new Promise((res) => setTimeout(() => res({ok: false, e: 'DRIVER_TIMEOUT'}), timeoutMs)),
  ]);
  return {...info, ...res};
}
"""
for name, arg in [("on_plain", "fi"), ("on_gen", "x"), ("on_raise", "x"), ("on_throttle", "ja"), ("on_debounce", "ger"),
                  ("on_temporal", "fr"), ("on_multi", "fr"), ("on_lambda", "int"), ("on_script", "x")]:
    out[f"trig:{name}"] = p.evaluate(TRIG, [name, arg, 8000])

# throttle: fire 5 calls in a row, await all
out["throttle_burst"] = p.evaluate("""
async () => {
  const rs = [];
  for (let i = 0; i < 5; i++) rs.push(window.__trig.on_throttle(['fr','ger','ja','fi','x'][i]));
  const settled = await Promise.race([Promise.allSettled(rs.map((r) => Promise.resolve(r))), new Promise((r) => setTimeout(() => r('DRIVER_TIMEOUT'), 8000))]);
  return {same01: rs[0] === rs[1], settled: settled === 'DRIVER_TIMEOUT' ? settled : settled.map((x) => x.status + ':' + JSON.stringify(x.value))};
}
""")
time.sleep(0.6)
out["debounce_burst"] = p.evaluate("""
async () => {
  const rs = [];
  for (let i = 0; i < 5; i++) rs.push(window.__trig.on_debounce(['fr','ger','ja','fi','an'][i]));
  const settled = await Promise.race([Promise.allSettled(rs.map((r) => Promise.resolve(r))), new Promise((r) => setTimeout(() => r('DRIVER_TIMEOUT'), 8000))]);
  return {same01: rs[0] === rs[4], settled: settled === 'DRIVER_TIMEOUT' ? settled : settled.map((x) => x.status + ':' + JSON.stringify(x.value))};
}
""")

# AwaitBox: local component awaiting its callback
for bid in ["awaitbox", "awaitbox_raise", "awaitbox_gen"]:
    p.click(f"#{bid}")
    time.sleep(1.0)
    out[f"awaitbox:{bid}"] = p.locator(f"#{bid} .await-text").inner_text()

# react-select AsyncSelect: type and read the menu options
p.click("#qa-select-input")
p.keyboard.type("fin")
time.sleep(1.5)
out["asyncselect_menu_fin"] = p.locator("[id^='react-select-qa-select-option']").all_inner_texts()
p.screenshot(path=sys.argv[2] + "_asyncselect.png")
p.keyboard.press("Escape")
for _ in range(3):
    p.keyboard.press("Backspace")
p.keyboard.type("a")
time.sleep(1.5)
out["asyncselect_menu_a"] = p.locator("[id^='react-select-qa-select-option']").all_inner_texts()
p.keyboard.press("Enter")
time.sleep(0.5)
out["asyncselect_chosen"] = p.locator("#qa-select-input").evaluate("e => e.closest('div[class*=container]')?.innerText")
p.keyboard.press("Escape")

# raising triggers, count console errors per user action
n0 = len(s.console)
p.click("#btn_reset")
time.sleep(0.5)
for _ in range(3):
    p.click("#btn_raise")
    time.sleep(0.4)
p.fill("#inp_raise", "abc")
time.sleep(1.0)
p.click("#chk_raise")
time.sleep(0.5)
p.click("#form_submit")
time.sleep(1.0)
out["raise_clicks_text"] = p.locator("#raise_clicks").inner_text()
out["toasts"] = p.locator("[data-sonner-toast]").all_inner_texts()
out["console_after_raises"] = s.console[n0:]
p.screenshot(path=sys.argv[2] + "_raises.png")

# rapid clicks with throttle/debounce/temporal buttons
p.click("#btn_reset")
time.sleep(0.5)
for _ in range(30):
    p.click("#btn_throttle", delay=0)
time.sleep(0.8)
out["clicks_after_30_throttle"] = p.locator("#clicks").inner_text()
p.click("#btn_reset")
time.sleep(0.5)
for _ in range(30):
    p.click("#btn_debounce", delay=0)
time.sleep(1.0)
out["clicks_after_30_debounce"] = p.locator("#clicks").inner_text()
p.click("#btn_reset")
time.sleep(0.5)
for _ in range(30):
    p.click("#btn_temporal", delay=0)
time.sleep(1.0)
out["clicks_after_30_temporal"] = p.locator("#clicks").inner_text()
out["unhandled"] = s.unhandled()
dump(out)
print("CONSOLE (all):")
for c in s.console:
    print(" ", c)
print("FAILED:", s.failed)
s.close()
