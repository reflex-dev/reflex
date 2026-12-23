import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect
base = sys.argv[1]
with session(base) as (page, logs):
    page.goto(base + "/")
    page.wait_for_load_state("networkidle")
    for sel in ("#ui-inc", "#radix-inc"):
        print(sel, page.locator(sel).evaluate("""e => { const s = getComputedStyle(e); return {bg: s.backgroundColor, radius: s.borderRadius, accent9: s.getPropertyValue('--accent-9'), cls: e.className.slice(0,80), chain: (() => { const out=[]; let n=e; while(n){ if (n.className && typeof n.className==='string' && (n.className.includes('radix-themes') || n.getAttribute('data-accent-color'))) out.push(n.tagName+':'+n.getAttribute('data-accent-color')+':'+n.className.slice(0,60)); n=n.parentElement;} return out; })() } }"""))
    page.locator("#f-name").fill("Ada")
    page.locator("#f-submit").click()
    page.wait_for_timeout(1000)
    print(page.evaluate("""() => { const t = document.querySelector('[data-sonner-toast]'); const r = t.getBoundingClientRect(); const els = document.elementsFromPoint(r.right + 4, r.bottom + 4).slice(0,5).map(e => e.tagName + '#' + e.id + '.' + (e.className||'').toString().slice(0,80) + ' ' + JSON.stringify(Object.fromEntries([...e.attributes].filter(a=>a.name.startsWith('data-')||a.name==='role').map(a=>[a.name,a.value.slice(0,40)])))); return els; }"""))
    print(page.evaluate("""() => [...document.querySelectorAll('[data-sonner-toaster], [role=region], [role=status], [aria-live]')].map(e => e.tagName + ' ' + e.outerHTML.slice(0,300))"""))
    report(logs)
