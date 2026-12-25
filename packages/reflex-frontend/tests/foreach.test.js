/**
 * Unit tests for `utils/foreach.js`: which items of a loop render again.
 */
import { act, createElement, useState } from "react";
import { createRoot } from "react-dom/client";
import { expect, test } from "vitest";

import { useForeach } from "$/utils/foreach";

// React 19 wants this set when driving roots manually.
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/** Mount a list, counting the items its body renders. */
const mountList = async ({ keyed }) => {
  const rendered = [];
  const List = ({ rows, color, extra = [] }) => {
    const map = useForeach();
    return createElement(
      "ul",
      null,
      map(
        rows,
        (row, i) => {
          const item = Array.isArray(row) ? row[1] : row;
          rendered.push(item.id);
          return createElement(
            "li",
            { key: keyed ? item.id : i, className: color },
            keyed ? item.id : `${i}:${item.id}`,
          );
        },
        [color, ...extra],
        !keyed,
      ),
    );
  };
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = async (props) => {
    rendered.length = 0;
    await act(async () => root.render(createElement(List, props)));
    return [...rendered];
  };
  const texts = () =>
    [...container.querySelectorAll("li")].map((li) => li.textContent);
  return { container, render, texts };
};

const rowsOf = (...ids) => ids.map((id) => ({ id }));

test("only a changed item renders again", async () => {
  const { render, texts } = await mountList({ keyed: false });
  const rows = rowsOf("a", "b", "c");
  expect(await render({ rows })).toEqual(["a", "b", "c"]);
  expect(await render({ rows: [...rows] })).toEqual([]);
  expect(await render({ rows: [rows[0], { id: "B" }, rows[2]] })).toEqual([
    "B",
  ]);
  expect(texts()).toEqual(["0:a", "1:B", "2:c"]);
});

test("items render again when something else the body reads changes", async () => {
  const { container, render } = await mountList({ keyed: true });
  const rows = rowsOf("a", "b");
  await render({ rows, color: "red" });
  expect(await render({ rows, color: "blue" })).toEqual(["a", "b"]);
  expect(container.innerHTML).toBe(
    '<ul><li class="blue">a</li><li class="blue">b</li></ul>',
  );
  expect(await render({ rows, color: "blue", extra: [1] })).toEqual(["a", "b"]);
  expect(await render({ rows, color: "blue", extra: [NaN] })).toEqual([
    "a",
    "b",
  ]);
  expect(await render({ rows, color: "blue", extra: [NaN] })).toEqual([]);
});

test("items that moved are reused only if the body does not read the index", async () => {
  const rows = rowsOf("a", "b", "c", "d");
  const added = [rows[0], { id: "x" }, { id: "y" }, ...rows.slice(1)];
  const keyed = await mountList({ keyed: true });
  await keyed.render({ rows });
  const last = keyed.container.querySelector("li:last-child");
  expect(await keyed.render({ rows: added })).toEqual(["x", "y"]);
  expect(keyed.texts()).toEqual(["a", "x", "y", "b", "c", "d"]);
  expect(keyed.container.querySelector("li:last-child")).toBe(last);
  expect(await keyed.render({ rows: rows.slice(1) })).toEqual([]);
  expect(keyed.texts()).toEqual(["b", "c", "d"]);

  const indexed = await mountList({ keyed: false });
  await indexed.render({ rows });
  expect(await indexed.render({ rows: added })).toEqual([
    "x",
    "y",
    "b",
    "c",
    "d",
  ]);
  expect(indexed.texts()).toEqual(["0:a", "1:x", "2:y", "3:b", "4:c", "5:d"]);
});

test("the pairs of a dict are compared by key and value", async () => {
  const { render, texts } = await mountList({ keyed: true });
  const table = { k: { id: "a" }, l: { id: "b" } };
  await render({ rows: Object.entries(table) });
  expect(
    await render({ rows: Object.entries({ ...table, l: { id: "B" } }) }),
  ).toEqual(["B"]);
  expect(texts()).toEqual(["a", "B"]);
});

test("an array changed in place by the page renders its new items", async () => {
  const { render, texts } = await mountList({ keyed: true });
  const rows = rowsOf("a", "b");
  await render({ rows });
  rows[1] = { id: "B" };
  expect(await render({ rows })).toEqual(["B"]);
  expect(texts()).toEqual(["a", "B"]);
});

test("a missing or shrinking list renders what is there", async () => {
  const { render, texts } = await mountList({ keyed: true });
  await render({ rows: undefined });
  expect(texts()).toEqual([]);
  const rows = rowsOf("a", "b");
  await render({ rows });
  await render({ rows: [] });
  expect(texts()).toEqual([]);
  await render({ rows });
  expect(texts()).toEqual(["a", "b"]);
});

test("a loop that a condition hides releases its items", async () => {
  const rendered = [];
  const List = ({ rows, shown }) => {
    const map = useForeach();
    return shown
      ? map(
          rows,
          (row) => {
            rendered.push(row.id);
            return createElement("li", { key: row.id }, row.id);
          },
          [],
          false,
        )
      : null;
  };
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = async (props) => {
    rendered.length = 0;
    await act(async () => root.render(createElement(List, props)));
    return [...rendered];
  };
  const rows = rowsOf("a", "b");
  expect(await render({ rows, shown: true })).toEqual(["a", "b"]);
  expect(await render({ rows, shown: true })).toEqual([]);
  expect(await render({ rows, shown: false })).toEqual([]);
  // Nothing was kept to reuse.
  expect(await render({ rows, shown: true })).toEqual(["a", "b"]);
  expect(container.textContent).toBe("ab");
});

test("a reused item keeps rendering its own updates", async () => {
  let bump;
  const Counter = () => {
    const [count, setCount] = useState(0);
    bump = () => setCount((n) => n + 1);
    return count;
  };
  const List = ({ rows }) =>
    useForeach()(rows, (id) => createElement(Counter, { key: id }), [], false);
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = (rows) =>
    act(async () => root.render(createElement(List, { rows })));
  await render(["a"]);
  await act(async () => bump());
  await render(["b", "a"]);
  expect(container.textContent).toBe("01");
});
