const { chromium } = require('playwright');
const fs = require('fs');
const ctl = (c) => fs.writeFileSync(__dirname + '/ctl12', c);
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  fs.writeFileSync(__dirname + '/app_trace.log', '');
  const b = await chromium.launch({args: ['--host-resolver-rules=MAP localhost:8951 127.0.0.1:8952']});
  const p = await b.newPage();
  await p.goto('http://localhost:8951/'); await sleep(2500);
  await p.click('#bg_script_loop'); await sleep(1700);
  ctl('dropblock'); await sleep(1500); ctl('unblock'); // 1.5 s network blip
  await sleep(9000);
  console.log(fs.readFileSync(__dirname + '/app_trace.log', 'utf8').split('\n').filter(l => l.includes('bg_script_loop')).join('\n'));
  await b.close();
})();
