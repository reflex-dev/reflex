import json, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.goto(sys.argv[1] + "/grid/", wait_until="networkidle")
    r = pg.evaluate("""() => ({c1: document.querySelector('#c1').getBoundingClientRect().width,
      c5: document.querySelector('#c5').getBoundingClientRect().width,
      c5left: document.querySelector('#c5').getBoundingClientRect().left - document.querySelector('#c1').getBoundingClientRect().right,
      customColor: getComputedStyle(document.querySelector('#custom')).color,
      customPad: getComputedStyle(document.querySelector('#custom')).paddingTop,
      cardBg: getComputedStyle(document.querySelector('#card')).getPropertyValue('--card-background-color')})""")
    print(json.dumps(r)); b.close()
