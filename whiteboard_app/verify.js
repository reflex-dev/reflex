// Drives every feature of the whiteboard in Chromium and writes screenshots and
// results.json to screenshots/. Run it against the app, with screenshots/ out
// of hot reload, which would otherwise reconnect the page mid-run:
//   REFLEX_HOT_RELOAD_EXCLUDE_PATHS=$PWD/screenshots uv run reflex run
//   node whiteboard_app/verify.js [http://localhost:3000/]
const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");

const URL = process.argv[2] || "http://localhost:3000/";
const OUT = path.join(__dirname, "screenshots");
const results = { checks: [], drags: [], console: [] };

function check(name, ok, detail) {
  results.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail === undefined ? "" : `  ${JSON.stringify(detail)}`}`);
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 860 }, deviceScaleFactor: 2 });
  const sent = [];
  page.on("console", (m) => {
    if (["error", "warning"].includes(m.type())) results.console.push(`[${m.type()}] ${m.text()}`);
  });
  page.on("pageerror", (e) => results.console.push(`[pageerror] ${e.message}`));
  page.on("websocket", (ws) =>
    ws.on("framesent", (f) => {
      const name = (String(f.payload).match(/"name":"([^"]+)"/) || [])[1];
      if (name) sent.push(name.split(".").pop());
    }),
  );
  const shot = (name) => page.screenshot({ path: path.join(OUT, `${name}.png`) });
  const cards = page.locator('[data-slot="whiteboard-card"]');
  const card = (i) => cards.nth(i);
  const box = (loc) => loc.boundingBox();
  const selected = () =>
    page.evaluate(() => [...document.querySelectorAll('[data-slot="whiteboard-card"]')].map((e) => (e.hasAttribute("data-selected") ? 1 : 0)).join(""));
  const rowsSelected = () => page.evaluate(() => [...document.querySelectorAll(".row")].map((e) => (e.dataset.selected === "true" ? 1 : 0)).join(""));
  const world = () => page.locator('[data-slot="whiteboard-world"]').getAttribute("style");
  const zoom = () => page.locator(".tb-zoom").textContent();
  const saves = async () => Number(await page.locator("#saves").textContent());
  async function drag(x0, y0, x1, y1, { steps = 16, during } = {}) {
    await page.mouse.move(x0, y0);
    await page.mouse.down();
    for (let i = 1; i <= steps; i++) {
      await page.mouse.move(x0 + ((x1 - x0) * i) / steps, y0 + ((y1 - y0) * i) / steps);
      await page.waitForTimeout(16);
    }
    const mid = during ? await during() : undefined;
    await page.mouse.up();
    await page.waitForTimeout(400);
    return mid;
  }

  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(1500);
  // Start from the seed notes, whatever an earlier run saved.
  await page.getByText("Reset board").click();
  await page.waitForTimeout(500);
  check("four seed notes render", (await cards.count()) === 4, await cards.count());
  await shot("01-board");

  // Selection: click, then shift-click.
  let b0 = await box(card(0));
  let b1 = await box(card(1));
  await page.mouse.click(b0.x + 30, b0.y + 30);
  await page.waitForTimeout(150);
  check("click selects one note, sidebar row follows", (await selected()) === "1000" && (await rowsSelected()) === "1000", [await selected(), await rowsSelected()]);
  await page.keyboard.down("Shift");
  await page.mouse.click(b1.x + 30, b1.y + 30);
  await page.keyboard.up("Shift");
  await page.waitForTimeout(150);
  check("shift-click adds a note", (await selected()) === "1100", await selected());
  await shot("02-multi-select");

  // Drag the group: count backend events during and after.
  sent.length = 0;
  let savesBefore = await saves();
  const mid = await drag(b1.x + 40, b1.y + 40, b1.x + 140, b1.y + 120, {
    during: async () => ({ events: sent.length, dragging: await card(1).getAttribute("data-dragging"), row: await page.locator(".row-meta").nth(1).textContent() }),
  });
  await shot("04-after-group-drag");
  const after = sent.length;
  results.drags.push({ kind: "group move (2 notes)", eventsDuringDrag: mid.events, eventsAfterDrop: after, saveCalls: sent.filter((n) => n === "save_cards").length });
  check("no backend event while dragging; sidebar unchanged mid-drag", mid.events === 0 && mid.dragging === "" && mid.row === "380, 120 · 220×150", mid);
  check("exactly one backend event per drag", after === 1 && (await saves()) === savesBefore + 1, sent);
  check("sidebar list shows the dropped position", (await page.locator(".row-meta").nth(1).textContent()) === "480, 200 · 220×150", await page.locator(".row-meta").nth(1).textContent());
  check("both selected notes moved", (await page.locator(".row-meta").nth(0).textContent()) === "180, 160 · 240×168", await page.locator(".row-meta").nth(0).textContent());

  // A mid-drag screenshot of a single note.
  await page.mouse.click(1250, 120);
  let b2 = await box(card(2));
  sent.length = 0;
  await drag(b2.x + 60, b2.y + 50, b2.x + 260, b2.y + 150, { during: () => shot("03-dragging") });
  results.drags.push({ kind: "single move", eventsAfterDrop: sent.length });

  // Resize from the south-east corner, then the west edge.
  await page.mouse.click(b1.x + 140, b1.y + 120);
  b1 = await box(card(1));
  sent.length = 0;
  await drag(b1.x + b1.width - 1, b1.y + b1.height - 1, b1.x + b1.width + 80, b1.y + b1.height + 60, { during: () => shot("05-resizing") });
  results.drags.push({ kind: "resize se", eventsAfterDrop: sent.length });
  check("corner resize commits size once", sent.length === 1 && (await page.locator(".row-meta").nth(1).textContent()) === "480, 200 · 300×212", [sent, await page.locator(".row-meta").nth(1).textContent()]);
  b1 = await box(card(1));
  await drag(b1.x + 1, b1.y + b1.height / 2, b1.x - 40, b1.y + b1.height / 2);
  check("edge resize moves the west edge", (await page.locator(".row-meta").nth(1).textContent()) === "440, 200 · 340×212", await page.locator(".row-meta").nth(1).textContent());

  // Lasso from empty canvas.
  await page.mouse.click(1250, 120);
  check("click on empty canvas clears the selection", (await selected()) === "0000", await selected());
  b0 = await box(card(0));
  await drag(b0.x - 40, b0.y - 30, b0.x + 220, 760, { during: () => shot("06-lasso") });
  check("lasso selects the notes it touches", (await selected()) === "1010", await selected());

  // Delete, then undo it.
  sent.length = 0;
  await page.keyboard.press("Delete");
  await page.waitForTimeout(400);
  check("Delete removes the selected notes everywhere", (await cards.count()) === 2 && (await page.locator(".row").count()) === 2, [await cards.count(), sent]);
  await shot("07-deleted");
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(400);
  check("Ctrl+Z brings them back", (await cards.count()) === 4 && (await page.locator(".row").count()) === 4, await cards.count());
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(400);
  check("Ctrl+Z again undoes the edge resize", (await page.locator(".row-meta").nth(1).textContent()) === "480, 200 · 300×212", await page.locator(".row-meta").nth(1).textContent());
  await page.keyboard.press("Control+Shift+z");
  await page.waitForTimeout(400);
  check("Ctrl+Shift+Z redoes it", (await page.locator(".row-meta").nth(1).textContent()) === "440, 200 · 340×212", await page.locator(".row-meta").nth(1).textContent());

  // Edit in place.
  b2 = await box(card(2));
  await page.mouse.dblclick(b2.x + 50, b2.y + 50);
  await page.waitForTimeout(200);
  check("double click opens the editor, focused", (await page.evaluate(() => document.activeElement.dataset.slot)) === "whiteboard-editor");
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Edited in place");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("with two lines");
  await shot("08-editing");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  check("Escape cancels the edit", (await card(2).innerText()).trim() === "Double click to edit me", await card(2).innerText());
  await page.mouse.dblclick(b2.x + 50, b2.y + 50);
  await page.waitForTimeout(200);
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Edited in place");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("with two lines");
  sent.length = 0;
  await page.keyboard.press("Enter");
  await page.waitForTimeout(400);
  check("Enter saves the text, the sidebar shows it", (await card(2).innerText()).trim() === "Edited in place\nwith two lines" && (await page.locator(".row-title").nth(2).textContent()) === "Edited in place\nwith two lines" && sent.length === 1, [await card(2).innerText(), sent]);

  // Keyboard: focus from the sidebar, nudge, spatial arrows, Space.
  await page.locator(".row").nth(3).click();
  await page.waitForTimeout(200);
  check("a sidebar row selects and focuses its note", (await selected()) === "0001" && (await page.evaluate(() => document.activeElement.textContent)) === "Shift-click or lasso to select many");
  sent.length = 0;
  await page.keyboard.press("Alt+ArrowRight");
  await page.keyboard.press("Alt+Shift+ArrowUp");
  await page.waitForTimeout(400);
  check("Alt+arrows nudge the note, one save each", (await page.locator(".row-meta").nth(3).textContent()) === "464, 300 · 240×160" && sent.length === 2, [await page.locator(".row-meta").nth(3).textContent(), sent]);
  await page.keyboard.press("ArrowLeft");
  check("arrow keys move focus to the nearest note", (await page.evaluate(() => document.activeElement.textContent)).startsWith("Edited in place"));
  await page.keyboard.press("Space");
  await page.waitForTimeout(150);
  check("Space toggles the focused note into the selection", (await selected()) === "0011", await selected());
  await shot("09-keyboard");

  // Colour of the selected notes, from the sidebar picker.
  sent.length = 0;
  await page.locator('[data-slot="color-picker-swatch-item"]').nth(4).click();
  await page.waitForTimeout(400);
  const colours = await page.evaluate(() => [...document.querySelectorAll('[data-slot="whiteboard-card"]')].map((e) => getComputedStyle(e).backgroundColor));
  check("picker colours both selected notes with one save", colours[2] === "rgb(221, 214, 254)" && colours[3] === "rgb(221, 214, 254)" && colours[0] !== colours[2] && sent.length === 1, [colours, sent]);
  await shot("10-colour");

  // Add a note from the sidebar: it lands in view, selected and editing.
  await page.getByRole("button", { name: "Add note" }).click();
  await page.waitForTimeout(400);
  check("Add note adds an editing note", (await cards.count()) === 5 && (await page.evaluate(() => document.activeElement.dataset.slot)) === "whiteboard-editor");
  await page.keyboard.type("Added from the sidebar");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(400);
  check("the new note's text is saved", (await page.locator(".row-title").nth(4).textContent()) === "Added from the sidebar");
  await shot("11-added");

  // Pan and zoom.
  await page.mouse.click(1250, 120);
  const w0 = await world();
  await page.mouse.move(900, 450);
  await page.mouse.wheel(60, 120);
  await page.waitForTimeout(200);
  // Headless Chromium scales a wheel's delta by the device pixel ratio.
  const panned = (await world()).match(/translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(1\)/);
  check("wheel pans against the wheel, without zooming", w0.startsWith("transform: translate(0px, 0px) scale(1)") && panned && Number(panned[1]) < 0 && Number(panned[2]) === 2 * Number(panned[1]), await world());
  await page.keyboard.down("Control");
  await page.mouse.wheel(0, -150);
  await page.keyboard.up("Control");
  await page.waitForTimeout(200);
  const zoomed = parseInt(await zoom());
  check("Ctrl+wheel zooms in", zoomed > 100, await zoom());
  await page.keyboard.press("-");
  await page.keyboard.press("-");
  await page.waitForTimeout(150);
  // Each - zooms by 0.8.
  check("- zooms out from the keyboard", Math.abs(parseInt(await zoom()) - zoomed * 0.64) <= 1, [zoomed, await zoom()]);
  await page.keyboard.press("h");
  sent.length = 0;
  const w1 = await world();
  await drag(1200, 650, 1000, 500);
  check("the hand tool pans with a drag on empty space, no backend events", (await world()) !== w1 && sent.length === 0, [await world(), sent]);
  await shot("12-zoomed-panned");
  await page.locator('[aria-label="Fit to notes"]').click();
  await page.waitForTimeout(200);
  await page.keyboard.press("v");
  await shot("13-fit");
  check("zoom and pan never reached the backend", sent.length === 0, sent);

  results.console = results.console.filter((line) => !/React DevTools|vite/.test(line));
  check("no console errors or warnings", results.console.length === 0, results.console);
  fs.writeFileSync(path.join(OUT, "results.json"), JSON.stringify(results, null, 2) + "\n");
  await browser.close();
  process.exit(results.checks.every((c) => c.ok) ? 0 : 1);
})();
