const { chromium } = require('playwright');
(async () => {
  const url = process.argv[2];
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto(url, { waitUntil: 'networkidle' });
  const input = p.locator('#BookmarkEditorTitle');
  await input.waitFor();
  const attrs = await input.evaluate(el => ({ tag: el.tagName, id: el.id, name: el.getAttribute('name'), value: el.value, focused: document.activeElement === el }));
  await input.fill('Edited title');
  await p.click('#save');
  await p.waitForFunction(() => document.querySelector('#submitted')?.textContent?.length > 0, null, { timeout: 15000 });
  const submitted = await p.locator('#submitted').textContent();
  console.log(JSON.stringify({ attrs, submitted }, null, 1));
  await b.close();
})();
