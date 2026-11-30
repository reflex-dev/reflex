// @vitest-environment node
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { expect, test } from "vitest";

import { ReflexUIRadioInput, ReflexUIRadioName } from "../src/radio-name.js";

/**
 * Render a group of two radio buttons, the second in a component of its own,
 * as a button that renders with hooks of its own is.
 *
 * @param {string} value The value of the first button.
 * @returns {import("react").ReactElement} The group.
 */
function group(value) {
  const Apart = () =>
    createElement(ReflexUIRadioInput, { type: "radio", value: "b" });
  return createElement(
    ReflexUIRadioName,
    null,
    createElement(ReflexUIRadioInput, { type: "radio", value }),
    createElement(Apart),
  );
}

/**
 * Name each id React gave by the order it first appears in.
 *
 * @param {string} html The rendered page.
 * @returns {string} The page, each name replaced by `id1`, `id2`, ...
 */
function numbered(html) {
  /** @type {Map<string, string>} */
  const ids = new Map();
  return html.replace(/name="([^"]*)"/g, (_, id) => {
    if (!ids.has(id)) ids.set(id, `id${ids.size + 1}`);
    return `name="${ids.get(id)}"`;
  });
}

test("each rendered group names its buttons apart, wherever they render", () => {
  const html = renderToString(
    createElement("main", null, group("a"), group("c")),
  );
  expect(numbered(html)).toBe(
    "<main>" +
      '<input type="radio" name="id1" value="a"/>' +
      '<input type="radio" name="id1" value="b"/>' +
      '<input type="radio" name="id2" value="c"/>' +
      '<input type="radio" name="id2" value="b"/>' +
      "</main>",
  );
});

test("a radio button outside a group is given no name", () => {
  expect(
    renderToString(
      createElement(ReflexUIRadioInput, { type: "radio", value: "a" }),
    ),
  ).toBe('<input type="radio" value="a"/>');
});
