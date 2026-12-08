"""Drive the gc app in Chromium; compare rendered var ops with Python; dump everything as JSON.

usage: drive_gc.py <base_url> <out.json> [pages,comma,separated]
"""

import json
import runpy
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
OUT = Path(sys.argv[2])
PAGES = sys.argv[3].split(",") if len(sys.argv) > 3 else ["varops", "opt", "opt-len", "opt-rev", "opt-idx", "backend-fixes", "events", "bg", "table", "og"]
C = runpy.run_path(str(Path(__file__).parent / "guideapp" / "guideapp" / "cases.py"))
NOISE = ("HydrateFallback", "[vite]", "React DevTools", "Download the React DevTools")

res: dict = {"base": BASE, "pages": {}}


def txt(page, sel):
    el = page.query_selector(sel)
    return None if el is None else el.text_content()


def wait_applied(page, want, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if txt(page, "#applied") == want:
            return True
        time.sleep(0.1)
    return False


def pyb(v):
    return "true" if v else "false"


def num_eq(rendered, expected):
    try:
        return float(rendered) == float(expected)
    except (TypeError, ValueError):
        return False


def goto(page, path, sel):
    page.goto(BASE + path)
    page.wait_for_selector(sel, timeout=180000)
    time.sleep(1.0)


def run_varops(page, r):
    goto(page, "/varops", "#applied")
    mism = []
    lit = {}
    for i, (x, y) in enumerate(C["MOD_INT"]):
        got = txt(page, f"#lit-mi-{i}")
        lit[f"mi{i}"] = [x, y, got, x % y]
        if not num_eq(got, x % y):
            mism.append(f"lit mod {x} % {y}: browser {got!r} python {x % y!r}")
    for i, (x, y) in enumerate(C["MOD_FLOAT"]):
        got = txt(page, f"#lit-mf-{i}")
        lit[f"mf{i}"] = [x, y, got, x % y]
        if not num_eq(got, x % y):
            mism.append(f"lit mod {x} % {y}: browser {got!r} python {x % y!r}")
    for kind in ("li", "ln", "ls"):
        table = C[{"li": "LIST_INT", "ln": "LIST_NESTED", "ls": "LIST_STR"}[kind]]
        for i, (a, b) in enumerate(table):
            for op, fn in (("lt", a < b), ("le", a <= b), ("gt", a > b), ("ge", a >= b)):
                got = txt(page, f"#lit-{kind}-{i}-{op}")
                lit[f"{kind}{i}{op}"] = [a, b, got, pyb(fn)]
                if got != pyb(fn):
                    mism.append(f"lit {a!r} {op} {b!r}: browser {got} python {pyb(fn)}")
    for i, s in enumerate(C["STRS"]):
        for k, fn in (("title", s.title()), ("cap", s.capitalize())):
            got = txt(page, f"#lit-{k}-{i}")
            lit[f"{k}{i}"] = [s, got, fn]
            if got != fn:
                mism.append(f"lit {s!r}.{k}: browser {got!r} python {fn!r}")
    # state-held, changed by an event
    st = {}
    for i, (x, y) in enumerate(C["MOD_INT"]):
        page.click(f"#btn-mi-{i}")
        wait_applied(page, f"mi{i}")
        got = txt(page, "#st-mi")
        st[f"mi{i}"] = [x, y, got, x % y]
        if not num_eq(got, x % y):
            mism.append(f"state mod {x} % {y}: browser {got!r} python {x % y!r}")
    for i, (x, y) in enumerate(C["MOD_FLOAT"]):
        page.click(f"#btn-mf-{i}")
        wait_applied(page, f"mf{i}")
        got = txt(page, "#st-mf")
        st[f"mf{i}"] = [x, y, got, x % y]
        if not num_eq(got, x % y):
            mism.append(f"state mod {x} % {y}: browser {got!r} python {x % y!r}")
    for kind in ("li", "ln", "ls"):
        table = C[{"li": "LIST_INT", "ln": "LIST_NESTED", "ls": "LIST_STR"}[kind]]
        for i, (a, b) in enumerate(table):
            page.click(f"#btn-{kind}-{i}")
            wait_applied(page, f"{kind}{i}")
            for op, fn in (("lt", a < b), ("le", a <= b), ("gt", a > b), ("ge", a >= b)):
                got = txt(page, f"#st-{kind}-{op}")
                st[f"{kind}{i}{op}"] = [a, b, got, pyb(fn)]
                if got != pyb(fn):
                    mism.append(f"state {a!r} {op} {b!r}: browser {got} python {pyb(fn)}")
    for i, s in enumerate(C["STRS"]):
        page.click(f"#btn-s-{i}")
        wait_applied(page, f"s{i}")
        for k, fn in (("title", s.title()), ("cap", s.capitalize())):
            got = txt(page, f"#st-{k}")
            st[f"{k}{i}"] = [s, got, fn]
            if got != fn:
                mism.append(f"state {s!r}.{k}: browser {got!r} python {fn!r}")
    r["lit"] = lit
    r["state"] = st
    r["mismatches"] = mism
    r["dattr"] = page.evaluate(
        "() => { const e = document.getElementById('dattr'); return e ? Array.from(e.attributes).map(a => a.name + '=' + a.value) : null }"
    )
    r["dattr_css"] = page.evaluate(
        "() => { const e = document.getElementById('dattr-css'); if (!e) return null; const s = getComputedStyle(e);"
        " return {attrs: Array.from(e.attributes).map(a => a.name), outline: s.outlineColor + ' ' + s.outlineStyle, deco: s.textDecorationLine} }"
    )


def run_opt(page, r, path, ids):
    page.goto(BASE + path)
    try:
        page.wait_for_selector("#applied", timeout=180000)
    except Exception as e:
        r["load_error"] = str(e)[:300]
        r["body"] = page.evaluate("() => document.body.innerText")[:500]
        return
    time.sleep(1.0)
    r["initial"] = {i: txt(page, f"#{i}") for i in ids}
    r["initial_body"] = page.evaluate("() => document.body.innerText")[:400]
    for n, v in enumerate(C["OPT_VALUES"]):
        btn = page.query_selector(f"#btn-opt-{n}")
        if btn is None:
            r[f"case{n}"] = {"error": "button gone", "body": page.evaluate("() => document.body.innerText")[:400]}
            continue
        btn.click()
        ok = wait_applied(page, f"opt{n}", 5)
        r[f"case{n}"] = {"value": v, "applied": ok, **{i: txt(page, f"#{i}") for i in ids}}
        if not ok:
            r[f"case{n}"]["body"] = page.evaluate("() => document.body.innerText")[:400]


def run_backend_fixes(page, r):
    goto(page, "/backend-fixes", "#fix-regular")
    for i in ("fix-regular", "fix-default", "fix-default-cond", "fix-classvar", "fix-mixin"):
        r[i] = txt(page, f"#{i}")
    page.click("#take")
    time.sleep(1.5)
    r["got"] = txt(page, "#got")


def logs(page):
    return [e.text_content() for e in page.query_selector_all(".logline")]


def run_events(page, r):
    goto(page, "/events", "#b-set")
    for sel, key in (("#in-args", "a"), ("#in-kw", "k")):
        if page.query_selector(sel):
            page.click(sel)
            page.keyboard.press(key)
        else:
            r.setdefault("absent", []).append(sel)
    for b in ("#b-set", "#b-fset", "#b-tuple", "#b-tuple2"):
        page.click(b)
        time.sleep(0.4)
    time.sleep(1)
    r["args_and_types"] = logs(page)
    r["match_initial"] = txt(page, "#match-set")
    page.click("#b-tags")
    time.sleep(1)
    r["match_ab"] = txt(page, "#match-set")
    page.click("#b-tags3")
    time.sleep(1)
    r["match_abc"] = txt(page, "#match-set")
    page.click("#b-clear")
    time.sleep(0.5)
    # forms: unchecked first, then checked
    for fid in ("#f-dict", "#f-untyped", "#f-typed"):
        page.click(fid)
        time.sleep(0.8)
    page.click("#cb-agree")
    page.click("#sw")
    page.click("#cb-agree-t")
    page.click("#sw-t")
    for fid in ("#f-dict", "#f-untyped", "#f-typed"):
        page.click(fid)
        time.sleep(0.8)
    if page.query_selector("#f-fd"):
        page.click("#f-fd")
        time.sleep(0.8)
    time.sleep(1)
    r["forms"] = logs(page)


def run_bg(page, r):
    goto(page, "/bg", "#b-work")
    page.click("#b-work")
    time.sleep(2)
    r["work_items"] = txt(page, "#items")
    page.click("#b-pe")
    time.sleep(2)
    r["pe_err"] = txt(page, "#err")
    r["pe_items2_ui"] = txt(page, "#items2")
    page.click("#b-peek")
    time.sleep(1)
    r["pe_seen_backend"] = txt(page, "#seen")
    page.click("#b-gs")
    time.sleep(2)
    r["get_state_note"] = txt(page, "#other-note")
    r["other_val"] = txt(page, "#other-val")
    page.click("#b-ms")
    time.sleep(2)
    r["mixin_n"] = txt(page, "#mixin-n")
    r["mixin_err"] = txt(page, "#mixin-err")
    page.click("#b-ps")
    time.sleep(2)
    r["parent_p"] = txt(page, "#parent-p")
    r["parent_err"] = txt(page, "#parent-err")


TABLE_JS = """() => {
 const out = {};
 const names = ['t-plain','t-styled','t-more','t-styleprop','t-dark'];
 const conts = Array.from(document.querySelectorAll('.gridjs-container'));
 out.count = conts.length;
 out.ids_present = names.filter(n => document.getElementById(n));
 conts.forEach((c, i) => {
   const w = c.parentElement && c.parentElement.parentElement;
   const cs = w ? getComputedStyle(w) : null;
   const td = c.querySelector('td.gridjs-td');
   const th = c.querySelector('th.gridjs-th');
   out[names[i] || ('t' + i)] = {wrap_tag: w && w.tagName, wrap_cls: w && w.className, wrap_id: w && w.id, height: cs && cs.height, overflow: cs && cs.overflowY,
     border: cs && (cs.borderTopWidth + ' ' + cs.borderTopStyle + ' ' + cs.borderTopColor),
     container_cls: c.className, container_style: c.getAttribute('style'),
     td_bg: td ? getComputedStyle(td).backgroundColor : null, td_color: td ? getComputedStyle(td).color : null,
     th_bg: th ? getComputedStyle(th).backgroundColor : null, th_color: th ? getComputedStyle(th).color : null};
 });
 out.html_class = document.documentElement.className;
 return out;
}"""


def run_table(page, r, scheme):
    page.emulate_media(color_scheme=scheme)
    goto(page, "/table", "td.gridjs-td")
    time.sleep(1.5)
    r[scheme] = page.evaluate(TABLE_JS)
    page.screenshot(path=str(OUT.with_suffix(f".table-{scheme}.png")), full_page=True)


def run_og(page, r):
    for path in ("/", "/og-abs"):
        page.goto(BASE + path)
        page.wait_for_selector("body", timeout=120000)
        time.sleep(2)
        r[path] = page.evaluate(
            "() => Array.from(document.querySelectorAll('meta')).filter(m => (m.getAttribute('property')||m.getAttribute('name')||'').match(/image|og:|twitter/)).map(m => (m.getAttribute('property')||m.getAttribute('name')) + '=' + m.getAttribute('content'))"
        )


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    for name in PAGES:
        ctx = browser.new_context()
        page = ctx.new_page()
        r = res["pages"].setdefault(name, {})
        cons, errs, bad = [], [], []
        page.on("console", lambda m, c=cons: c.append(f"{m.type}: {m.text}") if not any(n in m.text for n in NOISE) else None)
        page.on("pageerror", lambda e, l=errs: l.append(str(e)[:400]))
        page.on("response", lambda resp, l=bad: l.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)
        try:
            if name == "varops":
                run_varops(page, r)
            elif name == "opt":
                run_opt(page, r, "/opt", ["opt-lower", "opt-upper", "opt-strip", "opt-title", "opt-split-sp", "opt-split-def", "opt-contains", "opt-startswith", "opt-replace", "opt-plus", "opt-fstr"])
            elif name == "opt-len":
                run_opt(page, r, "/opt-len", ["opt-len"])
            elif name == "opt-rev":
                run_opt(page, r, "/opt-rev", ["opt-rev"])
            elif name == "opt-idx":
                run_opt(page, r, "/opt-idx", ["opt-idx"])
            elif name == "backend-fixes":
                run_backend_fixes(page, r)
            elif name == "events":
                run_events(page, r)
            elif name == "bg":
                run_bg(page, r)
            elif name == "table":
                run_table(page, r, "light")
                run_table(page, r, "dark")
            elif name == "og":
                run_og(page, r)
        except Exception as e:
            r["driver_error"] = f"{type(e).__name__}: {str(e)[:400]}"
            try:
                r["body"] = page.evaluate("() => document.body.innerText")[:500]
            except Exception:
                pass
        r["console"] = cons
        r["pageerrors"] = errs
        r["http_errors"] = bad
        ctx.close()
    browser.close()

OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False))
for name, r in res["pages"].items():
    print("==", name, "mismatches:", len(r.get("mismatches", [])), "pageerrors:", len(r["pageerrors"]), "console:", len(r["console"]), "http:", r["http_errors"], r.get("driver_error", ""))
