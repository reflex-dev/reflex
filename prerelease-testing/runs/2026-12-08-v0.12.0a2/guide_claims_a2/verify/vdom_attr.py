"""VERIFIER: what the HTML DOM does with a camel-cased data- attribute set by script (React client render) and by markup (prerendered HTML)."""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.set_content('<div id="ssr" data-urlCode="en">ssr</div><div id="csr">csr</div><style>[data-urlCode="en"]{outline:1px solid red}</style>')
    print(pg.evaluate("""() => { const c = document.getElementById('csr'); c.setAttribute('data-urlCode', 'en');
      return ['ssr', 'csr'].map(id => { const e = document.getElementById(id);
        return [id, e.getAttributeNames(), JSON.stringify(e.dataset), e.dataset.urlCode ?? null, getComputedStyle(e).outlineStyle] }) }"""))
    b.close()
