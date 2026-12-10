const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  for (const [route, prefix] of [['/', 'h-'], ['/md', 'm-'], ['/mdmap', 'm-'], ['/dyn1','d'],['/dyn2','d'],['/dyn3','d'],['/dyn4','d']]) {
    const p = await b.newPage();
    const errs = [];
    p.on('console', m => { if (m.type() === 'error') errs.push(m.text().slice(0, 300)); });
    p.on('pageerror', e => errs.push('PAGEERROR ' + String(e).slice(0, 300)));
    p.on('dialog', d => { errs.push('DIALOG ' + d.message()); d.dismiss(); });
    await p.goto('http://localhost:'+(process.env.PORT||3111)+'' + route, { waitUntil: 'networkidle' });
    await p.waitForTimeout(route.startsWith('/dyn') ? 4000 : 6000);
    // click all links to trigger javascript: hrefs
    const res = await p.evaluate((prefix) => {
      const out = {};
      document.querySelectorAll(`[id^="${prefix}"]`).forEach(e => out[e.id] = e.innerHTML);
      return out;
    }, prefix);
    console.log('=====', route);
    for (const [k, v] of Object.entries(res)) console.log(k, '=>', v.replace(/<span class="katex">.*?<\/span><\/span><\/span>/gs, '[KATEX]').slice(0, 700));
    for (const a of await p.$$('a[href^="javascript"], a[id^=ajs], svg a')) { try { await a.click({ timeout: 1000, force: true }); } catch (e) {} }
    await p.waitForTimeout(500);
    console.log('PWN:', JSON.stringify(await p.evaluate(() => window.__pwn || [])));
    console.log('ERRS:', JSON.stringify([...new Set(errs)], null, 1).slice(0, 2500));
    await p.close();
  }
  await b.close();
})();
