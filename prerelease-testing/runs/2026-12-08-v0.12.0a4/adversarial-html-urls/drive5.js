const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('http://localhost:3111/', { waitUntil: 'networkidle' }); await p.waitForTimeout(5000);
  console.log(await p.evaluate(() => { const e = document.querySelector('#h-class_overlay .rx-Html > div'); const c = getComputedStyle(e); const r = e.getBoundingClientRect(); return JSON.stringify({pos: c.position, inset: c.inset, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight, rootIsOurs: document.getElementById('root') === e, winRoot: String(window.root), gb: String(window.getBackendURL)}); }));
  await b.close();
})();
