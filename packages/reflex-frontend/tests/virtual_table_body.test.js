/**
 * Unit tests for `components/reflex/virtual_table_body.js`: what is rendered
 * without a layout, on the server or in a hidden tab. The scrolling is tested
 * in a browser by `tests/integration/tests_playwright/test_table.py`.
 */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";

import VirtualTableBody from "$/components/reflex/virtual_table_body";

// React 19 wants this set when driving roots manually.
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// jsdom has no layout to observe.
globalThis.ResizeObserver = class {
  observe() {}
  disconnect() {}
};

const row = (i, key = i) => createElement("tr", { key, id: `r${i}` });
const rows = (count) => Array.from({ length: count }, (_, i) => row(i));
const html = (count) =>
  Array.from({ length: count }, (_, i) => `<tr id="r${i}"></tr>`).join("");
const render = (props, ...children) =>
  renderToStaticMarkup(createElement(VirtualTableBody, props, ...children));

test("a short table is rendered whole, with the props of the body", () => {
  expect(render({ id: "x", className: "mine" }, rows(3))).toBe(
    `<tbody id="x" class="rt-TableBody mine">${html(3)}</tbody>`,
  );
  expect(render({}, [])).toBe('<tbody class="rt-TableBody"></tbody>');
  expect(render({})).toBe('<tbody class="rt-TableBody"></tbody>');
});

test("space is kept for the rows of a long table", () => {
  expect(render({ rowHeight: 20 }, rows(1000))).toBe(
    `<tbody class="rt-TableBody">${html(30)}` +
      '<tr aria-hidden="true" style="overflow-anchor:none">' +
      '<td colSpan="1000" style="height:19400px;padding:0;border:0"></td>' +
      "</tr></tbody>",
  );
});

test("a changed row height changes the space kept", async () => {
  const table = document.createElement("table");
  const root = createRoot(table);
  const heightFor = async (rowHeight) => {
    await act(async () =>
      root.render(createElement(VirtualTableBody, { rowHeight }, rows(1000))),
    );
    return table.querySelector("td").style.height;
  };
  expect(await heightFor(20)).toBe("19400px");
  expect(await heightFor(30)).toBe("29100px");
  // Nothing is measured here, so the last height stays.
  expect(await heightFor(undefined)).toBe("29100px");
  await act(async () => root.unmount());
});

test("rows written out, conditional or from several loops are all rows", () => {
  expect(
    render(
      {},
      row(0, null),
      false,
      null,
      [row(1), row(2)],
      [row(3, 1), row(4, 2)],
    ),
  ).toBe(`<tbody class="rt-TableBody">${html(5)}</tbody>`);
});
