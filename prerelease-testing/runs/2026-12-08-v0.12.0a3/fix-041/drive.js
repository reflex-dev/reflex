const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ args: ['--ignore-certificate-errors', '--no-proxy-server'] });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await ctx.newPage();
  const out = { url: process.argv[2], statuses: [], console: [], websockets: [] };
  page.on('response', r => { const u = new URL(r.url()); if (u.pathname.startsWith('/_reflex/session') || u.pathname.startsWith('/_upload')) out.statuses.push(`${r.request().method()} ${u.pathname} ${r.status()}`); });
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') out.console.push(m.text()); });
  page.on('websocket', ws => { out.websockets.push(`open ${new URL(ws.url()).pathname}`); ws.on('close', () => out.websockets.push('close')); });
  try {
    await page.goto(out.url);
    await page.waitForSelector('#count');
    await page.waitForTimeout(3000);
    for (let i = 0; i < 3; i++) { await page.click('#inc'); await page.waitForTimeout(500); }
    await page.waitForTimeout(1000);
    out.before = await page.textContent('#count');
    await page.reload();
    await page.waitForSelector('#count');
    await page.waitForTimeout(3000);
    out.afterReload = await page.textContent('#count');
    await page.setInputFiles('input[type=file]', { name: 'hello.txt', mimeType: 'text/plain', buffer: Buffer.from('hi') });
    await page.click('#send');
    await page.waitForTimeout(3000);
    out.uploaded = await page.textContent('#uploaded');
    out.cookies = (await ctx.cookies()).map(c => c.name);
  } catch (e) { out.error = e.message.split('\n')[0]; }
  console.log(JSON.stringify(out, null, 2));
  await browser.close();
})();
