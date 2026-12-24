/**
 * Unit tests for `components/reflex/virtual_table_body.js`: what is rendered
 * without a layout, on the server or in a hidden tab. The scrolling is tested
 * in a browser by `tests/integration/tests_playwright/test_table.py`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";

import VirtualTableBody from "$/components/reflex/virtual_table_body";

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
