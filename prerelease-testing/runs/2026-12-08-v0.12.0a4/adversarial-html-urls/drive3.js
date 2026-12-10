const { chromium } = require('playwright');
const P = "window.__pwn=1";
const urls = [
 `javascript:${P}`, ` javascript:${P}`, `java\tscript:${P}`, `JaVaScRiPt:${P}`, `\u0001javascript:${P}`, `java\nscript:${P}`,
 `javascript :${P}`, `﻿javascript:${P}`, ` javascript:${P}`, `　javascript:${P}`, `%6aavascript:${P}`,
 `data:text/html,<script>${P}</script>`, `vbscript:${P}`, `blob:http://localhost:${process.env.PORT||3111}/x`,
 `//example.org/x`, `/\\example.org/x`, `\\\\example.org/x`, `http://`, `//`, `/ok path?x=%`, `mailto:a@b.c`, `about:blank`,
 `view-source:javascript:${P}`, `feed:javascript:${P}`, `jar:javascript:${P}`, `ws://x`, `http://[::1`, `https://exa mple.com/`,
 `filesystem:http://localhost/x`, `x-custom-app://open`, `tel:+123`,
 `getBackendURL(env.UPLOAD);${P}//`, `(getBackendURL(env.UPLOAD)+"/a.txt")`, `(getBackendURL(env.UPLOAD)+"/../../ping")`,
 `data:text/plain,hello`,
];
(async () => {
  const b = await chromium.launch();
  const btns = (process.env.BTNS || 'go,ext,fe,dl').split(',');
  for (const u of urls.slice(+process.env.SKIP||0)) for (const btn of btns) { await Promise.race([(async()=>{
    const ctx = await b.newContext({ acceptDownloads: true });
    const p = await ctx.newPage();
    const ev = [];
    ctx.on('page', np => ev.push('POPUP'));
    p.on('console', m => { if (m.type() === 'error' && !/Failed to load|ERR_|WebSocket/.test(m.text())) ev.push('E:' + m.text().slice(0, 90)); });
    p.on('pageerror', e => ev.push('PE:' + String(e).slice(0, 90)));
    p.on('dialog', d => { ev.push('DIALOG'); d.dismiss(); });
    p.on('download', d => ev.push('DL:' + d.suggestedFilename() + ' <- ' + d.url().slice(0, 60)));
    await p.goto(`http://localhost:${process.env.PORT||3111}/nav`, { waitUntil: 'networkidle' });
    await p.evaluate((u) => { const el = document.querySelector('#u'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, u); el.dispatchEvent(new Event('input', { bubbles: true })); }, u);
    try { await p.waitForFunction((u) => document.querySelector('#cur')?.textContent === u, u, { timeout: 4000 }); } catch { ev.push('STATE-MISMATCH'); }
    await p.click('#' + btn).catch(() => {});
    await p.waitForTimeout(1200);
    let pwn = null, loc = null;
    try { pwn = await p.evaluate(() => window.__pwn); loc = p.url(); } catch (e) { loc = 'ERR ' + p.url(); }
    for (const op of ctx.pages().slice(1)) { try { ev.push('POPUPURL:' + op.url().slice(0, 60) + ' pwn=' + await op.evaluate(() => window.__pwn)); } catch {} }
    console.log(JSON.stringify(u).padEnd(58), btn.padEnd(4), pwn ? 'PWNED' : '-', loc.replace(/^http:\/\/localhost:\d+/, '').slice(0, 50).padEnd(22), ev.join(' | '));
    await ctx.close();
  })(), new Promise(r=>setTimeout(()=>{console.log(JSON.stringify(u),btn,'TIMEOUT');r()},15000))]); }
  await b.close();
})();
