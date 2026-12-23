import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import session, report, step, expect
base = sys.argv[1]
with session(base) as (page, logs):
    page.set_default_timeout(4000)
    page.goto(base + "/overlays"); page.wait_for_load_state("networkidle")
    page.locator("#a-open").click()
    page.locator("#a-rsel").click()
    page.wait_for_timeout(500)
    info = page.evaluate("""() => {
      const opt = [...document.querySelectorAll('[role=option]')].find(e => e.textContent.includes('r2'));
      if (!opt) return 'no option';
      const chain = []; let n = opt;
      while (n && n !== document.body) { chain.push(n.tagName + (n.hasAttribute('inert') ? '[inert]' : '') + (n.getAttribute('aria-hidden') ? '[aria-hidden=' + n.getAttribute('aria-hidden') + ']' : '') + (n.hasAttribute('data-radix-popper-content-wrapper') ? '[radix-popper]' : '') + (n.hasAttribute('data-radix-portal')?'[radix-portal]':'')); n = n.parentElement; }
      const r = opt.getBoundingClientRect();
      const top = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
      return {chain, topAtOption: top ? top.tagName + '#' + top.id + ' role=' + top.getAttribute('role') : null,
              bodyChildren: [...document.body.children].map(e => e.tagName + (e.id?'#'+e.id:'') + (e.hasAttribute('inert') ? '[inert]' : '') + (e.getAttribute('aria-hidden')?'[aria-hidden]':'') + (e.hasAttribute('data-radix-portal')?'[radix-portal]':'') + (e.hasAttribute('data-radix-popper-content-wrapper')?'[radix-popper]':'')) };
    }""")
    print(info)
    report(logs)
