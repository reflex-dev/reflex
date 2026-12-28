// @vitest-environment node
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { expect, test } from "vitest";

import { ReflexUIScoped } from "../src/scoped-id.js";

/**
 * Render a field: a label and a control that read its id, the control in a
 * component of its own, as a part that runs hooks of its own renders.
 *
 * @returns {import("react").ReactElement} The field.
 */
function field() {
  const Apart = () =>
    createElement(ReflexUIScoped, {
      rxAs: "input",
      rxIds: { id: "-control", name: "" },
    });
  return createElement(
    ReflexUIScoped,
    { rxAs: "div", rxScope: true },
    createElement(ReflexUIScoped, {
      rxAs: "label",
      rxIds: { htmlFor: "-control" },
    }),
    createElement(Apart),
  );
}

/**
 * Name each id React gave by the order it first appears in.
 *
 * @param {string} html The rendered page.
 * @returns {string} The page, each id replaced by `id1`, `id2`, ...
 */
function numbered(html) {
  /** @type {Map<string, string>} */
  const ids = new Map();
  return html.replace(/(_R_[0-9a-z]+_|«[^»]*»|:[^:"]+:)/g, (id) => {
    if (!ids.has(id)) ids.set(id, `id${ids.size + 1}`);
    return /** @type {string} */ (ids.get(id));
  });
}

test("each rendered scope gives its readers an id of its own, wherever they render", () => {
  const html = renderToString(createElement("main", null, field(), field()));
  expect(numbered(html)).toBe(
    "<main>" +
      '<div><label for="id1-control"></label><input id="id1-control" name="id1"/></div>' +
      '<div><label for="id2-control"></label><input id="id2-control" name="id2"/></div>' +
      "</main>",
  );
});

test("an element that owns its scope reads its own id", () => {
  const html = renderToString(
    createElement(ReflexUIScoped, {
      rxAs: "section",
      rxScope: true,
      rxIds: { "data-value": "" },
    }),
  );
  expect(numbered(html)).toBe('<section data-value="id1"></section>');
});

test("outside a scope an element is rendered as it is given", () => {
  expect(
    renderToString(
      createElement(ReflexUIScoped, {
        rxAs: "input",
        rxIds: { name: "" },
        type: "radio",
        value: "a",
      }),
    ),
  ).toBe('<input type="radio" value="a"/>');
});
