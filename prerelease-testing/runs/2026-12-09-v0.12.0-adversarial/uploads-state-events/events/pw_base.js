const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  p.on('console', m => console.log('CONSOLE', m.type(), m.text().slice(0,300)));
  p.on('websocket', ws => {
    ws.on('framesent', f => console.log('>>', String(f.payload).slice(0, 600)));
    ws.on('framereceived', f => console.log('<<', String(f.payload).slice(0, 400)));
  });
  p.on('request', r => { if (r.url().includes('_reflex')) console.log('REQ', r.method(), r.url(), r.postData()); });
  p.on('response', async r => { if (r.url().includes('_reflex')) console.log('RESP', r.status(), JSON.stringify(await r.allHeaders()).slice(0,500), (await r.text()).slice(0,300)); });
  await p.goto('http://localhost:8951/');
  await p.waitForTimeout(2500);
  await p.click('#inc');
  await p.waitForTimeout(500);
  await p.click('#boom');
  await p.waitForTimeout(800);
  console.log('count', await p.textContent('#count'));
  await b.close();
})();
