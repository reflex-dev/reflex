const { chromium } = require('playwright');
const fs = require('fs');
const PORT = process.argv[2]; const PPORT = process.argv[5];
const CTL = process.argv[3] || 'ctl12';
const TRACE = process.argv[4] || 'app_trace.log';
const ctl = (c) => fs.writeFileSync(__dirname + '/' + CTL, c);
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const traceCount = (pat) => fs.readFileSync(__dirname + '/' + TRACE, 'utf8').split('\n').filter(l => l.includes(pat)).length;
(async () => {
  fs.writeFileSync(__dirname + '/' + TRACE, '');
  const b = await chromium.launch({args: ['--host-resolver-rules=MAP localhost:' + PORT + ' 127.0.0.1:' + PPORT]});
  const p = await b.newPage();
  const logs = [];
  p.on('console', m => logs.push(m.type() + ': ' + m.text().slice(0, 200)));
  p.on('pageerror', e => logs.push('PAGEERROR ' + e.message.slice(0, 300)));
  const get = async (id) => (await p.textContent('#' + id));
  await p.goto(`http://localhost:${PORT}/`);
  await sleep(2500);
  console.log('P1 initial loads', await get('loads'), 'count', await get('count'));
  ctl('drop'); await sleep(3000);
  console.log('P1 after transient drop: loads', await get('loads'), 'on_load_h runs', traceCount('on_load_h'));
  // P2 offline clicks
  ctl('dropblock'); await sleep(800);
  await p.click('#inc'); await p.click('#inc'); await p.click('#inc');
  await sleep(1500);
  console.log('P2 while offline count', await get('count'));
  ctl('unblock'); await sleep(5000);
  console.log('P2 after reconnect count', await get('count'), 'inc runs', traceCount(' inc '), 'loads', await get('loads'));
  // P3/P4 drop mid-slow with queued incs
  const c0 = Number(await get('count'));
  await p.click('#slow'); await sleep(200);
  await p.click('#inc'); await p.click('#inc'); await p.click('#inc');
  await sleep(800); ctl('drop'); await sleep(7000);
  console.log('P3/P4 count delta (expect 103):', Number(await get('count')) - c0, 'slow starts', traceCount('slow start'), 'inc runs', traceCount(' inc '), 'loads', await get('loads'));
  // P5 bg_script with transient drop inside grace
  await p.click('#bg_script'); await sleep(1000); ctl('drop'); await sleep(6000);
  console.log('P5 script result after transient drop:', JSON.stringify(await get('script')));
  // P5b bg_script then reload
  await p.click('#bg_script'); await sleep(1000); await p.reload(); await sleep(3000);
  // P6 bg_loop then close
  await p.click('#bg_loop'); await sleep(1500);
  console.log('console tail:', logs.slice(-12));
  await b.close();
  await sleep(5000);
  const tr = fs.readFileSync(__dirname + '/' + TRACE, 'utf8').split('\n');
  console.log(tr.filter(l => /bg_script|bg_loop/.test(l)).map(l => l.slice(0, 220)).join('\n'));
})();
