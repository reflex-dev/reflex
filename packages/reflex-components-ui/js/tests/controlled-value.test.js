import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, test } from "vitest";

import { ReflexUIControlled } from "$/reflex-ui/controlled-value.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/** @type {{ value?: unknown, onValueChange?: (value: unknown, details: unknown) => void }} */
let field = {};

/** @type {unknown[][]} */
let reported = [];

/** @type {import("react-dom/client").Root | undefined} */
let root;

/**
 * Stand in for a component of UI SDK: keep the props it is rendered with.
 *
 * @param {typeof field} props The props.
 * @returns {null} Nothing.
 */
function Field(props) {
  field = props;
  return null;
}

/**
 * Render the field bound to a value of the state.
 *
 * @param {unknown} value The value the state holds.
 */
function bind(value) {
  act(() => {
    /** @type {import("react-dom/client").Root} */ (root).render(
      createElement(ReflexUIControlled, {
        rxAs: Field,
        value,
        onValueChange: (/** @type {unknown[]} */ ...args) =>
          reported.push(args),
        name: "code",
      }),
    );
  });
}

/**
 * Report a change of the field, as UI SDK does.
 *
 * @param {unknown} value The value typed.
 */
function type(value) {
  act(() => field.onValueChange?.(value, { reason: "input-change" }));
}

afterEach(() => {
  act(() => root?.unmount());
  field = {};
  reported = [];
});

test("what is typed shows at once, and the state's echoes do not take it back", () => {
  root = createRoot(globalThis.document.createElement("div"));
  bind("");
  expect(field).toMatchObject({ value: "", name: "code" });
  type("1");
  type("12");
  type("123");
  expect(field.value).toBe("123");
  expect(reported).toEqual([
    ["1", { reason: "input-change" }],
    ["12", { reason: "input-change" }],
    ["123", { reason: "input-change" }],
  ]);
  bind("1");
  expect(field.value).toBe("123");
  bind("12");
  expect(field.value).toBe("123");
  bind("123");
  expect(field.value).toBe("123");
});

test("a value the field never reported replaces what is shown", () => {
  root = createRoot(globalThis.document.createElement("div"));
  bind("a");
  type("ab");
  bind("AB");
  expect(field.value).toBe("AB");
  // An echo that comes back after the state moved on is a value of its own.
  bind("ab");
  expect(field.value).toBe("ab");
  bind("");
  expect(field.value).toBe("");
});
