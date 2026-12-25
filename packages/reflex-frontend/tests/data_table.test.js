/**
 * Unit tests for `components/reflex/data_table.js`, with the real Grid.js: what
 * a change of the props does to the grid on the page. Which rows of a long
 * table are drawn depends on the layout, and is tested in a browser by
 * `tests/integration/tests_playwright/test_table.py`.
 */
import { act, createElement, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { Grid } from "$/components/reflex/data_table";

// React 19 wants this set when driving roots manually.
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// jsdom has no layout to observe.
globalThis.ResizeObserver = class {
  observe() {}
  disconnect() {}
};

let host;
let root;

beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

const COLUMNS = ["id", "name"];
const data = (count) =>
  Array.from({ length: count }, (_, i) => [i, `item ${i}`]);

/** Render the table, in strict mode as an app in development does. */
const show = (props) =>
  act(async () =>
    root.render(createElement(StrictMode, null, createElement(Grid, props))),
  );
const rows = () => [...host.querySelectorAll("tbody tr")];
const text = () =>
  rows().map((row) => [...row.cells].map((cell) => cell.textContent).join("|"));
const button = (label) =>
  [...host.querySelectorAll(".gridjs-pages button")].find(
    (element) => element.textContent === label,
  );
/** Compare by identity, which `toEqual` does not for elements. */
const sameElements = (a, b) =>
  a.length === b.length && a.every((element, i) => element === b[i]);
/** Wait for the grid, which works in its own time, to show these rows. */
const settle = (expected) =>
  vi.waitFor(() => expect(text()).toEqual(expected), { timeout: 2000 });

test("the grid is in a div with the class name of the component", async () => {
  await show({
    className: "mine",
    gridClassName: { table: "inner" },
    columns: COLUMNS,
    data: data(2),
  });
  await settle(["0|item 0", "1|item 1"]);
  expect(host.children).toHaveLength(1);
  expect(host.firstChild.className).toBe("mine");
  expect(host.querySelectorAll("table")).toHaveLength(1);
  expect(host.querySelector("table").className).toBe("gridjs-table inner");
});

test("an edit updates its cell and keeps the page, sort and other elements", async () => {
  const before = data(50);
  const props = { columns: COLUMNS, sort: true, pagination: true };
  await show({ ...props, data: before });
  await settle(before.slice(0, 10).map((row) => row.join("|")));

  // Descending, second page.
  host.querySelector("th").click();
  await settle(before.slice(0, 10).map((row) => row.join("|")));
  await vi.waitFor(() =>
    expect(host.querySelector("th .gridjs-sort-asc")).not.toBe(null),
  );
  host.querySelector("th").click();
  const descending = before.toReversed().map((row) => row.join("|"));
  await settle(descending.slice(0, 10));
  button("2").click();
  await settle(descending.slice(10, 20));

  const elements = rows();
  // Row 38 is the second one shown. All rows are new objects, as they are when
  // the whole var is sent.
  const after = before.map((row) => [...row]);
  after[38][1] = "edited";
  await show({ ...props, data: after });
  await settle(descending.slice(10, 20).with(1, "38|edited"));
  expect(sameElements(rows(), elements)).toBe(true);
  expect(host.querySelector(".gridjs-currentPage").textContent).toBe("2");

  // The same with the unchanged rows kept, as a patch does.
  await show({ ...props, data: after.with(37, [37, "patched"]) });
  await settle(
    descending.slice(10, 20).with(1, "38|edited").with(2, "37|patched"),
  );
  expect(sameElements(rows(), elements)).toBe(true);
});

test("a row put in front moves the others", async () => {
  const before = data(3);
  await show({ columns: COLUMNS, data: before });
  await settle(["0|item 0", "1|item 1", "2|item 2"]);
  const elements = rows();
  await show({ columns: COLUMNS, data: [[9, "new"], ...before] });
  await settle(["9|new", "0|item 0", "1|item 1", "2|item 2"]);
  expect(sameElements(rows().slice(1), elements)).toBe(true);
});

test("the first page is shown when the current one is gone", async () => {
  const props = { columns: COLUMNS, pagination: { limit: 2 } };
  await show({ ...props, data: data(6) });
  await settle(["0|item 0", "1|item 1"]);
  button("3").click();
  await settle(["4|item 4", "5|item 5"]);
  await show({ ...props, data: data(3) });
  await settle(["0|item 0", "1|item 1"]);
  expect(host.querySelector(".gridjs-currentPage").textContent).toBe("1");
  expect(host.querySelector(".gridjs-summary").textContent).toBe(
    "Showing 1 to 2 of 3 results",
  );
});

test("a search stays, with the focus, while the data changes", async () => {
  const props = { columns: COLUMNS, search: true };
  await show({ ...props, data: data(20) });
  await settle(data(20).map((row) => row.join("|")));
  const input = host.querySelector("input");
  input.focus();
  input.value = "item 1";
  input.dispatchEvent(new Event("input", { bubbles: true }));
  const found = [1, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19];
  await settle(found.map((i) => `${i}|item ${i}`));
  await show({ ...props, data: data(12) });
  await settle([1, 10, 11].map((i) => `${i}|item ${i}`));
  expect(document.activeElement).toBe(input);
});

test("rendering again with equal props leaves the grid alone", async () => {
  const rowsOfData = data(3);
  const props = () => ({
    columns: [{ name: "id" }, { name: "name", sort: false }],
    data: rowsOfData,
    pagination: { limit: 2 },
    sort: true,
  });
  await show(props());
  await settle(["0|item 0", "1|item 1"]);
  button("2").click();
  await settle(["2|item 2"]);
  const changes = [];
  const observer = new MutationObserver((records) => changes.push(...records));
  observer.observe(host, { childList: true, subtree: true, attributes: true });
  await show(props());
  await new Promise((resolve) => setTimeout(resolve, 150));
  observer.disconnect();
  expect(changes).toEqual([]);
});

test("other props rebuild the grid", async () => {
  await show({ columns: COLUMNS, data: data(3) });
  await settle(["0|item 0", "1|item 1", "2|item 2"]);
  await show({
    columns: ["name", "id"],
    data: data(3),
    pagination: { limit: 1 },
  });
  await settle(["0|item 0"]);
  expect(
    [...host.querySelectorAll("th")].map((cell) => cell.textContent),
  ).toEqual(["name", "id"]);
});

test("rows are read as Grid.js reads them", async () => {
  const columns = [
    { id: "a", name: "A" },
    {
      name: "Own",
      data: (row) => `own ${Array.isArray(row) ? row[0] : row.a}`,
    },
    {
      name: "Group",
      columns: [
        { id: "b", name: "B" },
        { id: "c", name: "C", hidden: true },
      ],
    },
    {
      id: "d",
      name: "D",
      formatter: (cell, row) =>
        `${cell}/${row.cells[0].data}/${row.cell(4).data}`,
    },
  ];
  await show({ columns, data: [{ a: 1, b: 2, c: 3, d: 4 }] });
  await vi.waitFor(() => expect(rows()).toHaveLength(1));
  expect(text()).toEqual(["1|own 1|2|4/1/4"]);
  await show({ columns, data: [[5, 6, 7, 8, 9]] });
  await settle(["5|own 5|6|8/5/8"]);
  // The columns of the component are not written to.
  expect(columns[0]).toEqual({ id: "a", name: "A" });
});

test("no data, then some, then none", async () => {
  await show({ columns: COLUMNS, data: [] });
  await settle(["No matching records found"]);
  await show({ columns: COLUMNS, data: data(1) });
  await settle(["0|item 0"]);
  await show({ columns: COLUMNS, data: [] });
  await settle(["No matching records found"]);
});

test("the last of several quick changes is the one shown", async () => {
  await show({ columns: COLUMNS, data: data(1) });
  await settle(["0|item 0"]);
  // Each one is on the page before the grid gets to work on the one before it.
  for (const count of [5, 2, 4]) {
    act(() =>
      root.render(
        createElement(
          StrictMode,
          null,
          createElement(Grid, { columns: COLUMNS, data: data(count) }),
        ),
      ),
    );
  }
  expect(text()).toEqual(["0|item 0"]);
  const last = data(4).map((row) => row.join("|"));
  await settle(last);
  // Nor does an earlier one arrive late.
  await new Promise((resolve) => setTimeout(resolve, 150));
  expect(text()).toEqual(last);
});
