// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { KEPT_FOR, ReflexUIScoped } from "../src/scoped-id.js";

// What React needs to flush updates inside `act` outside a test renderer.
/** @type {any} */ (globalThis).IS_REACT_ACT_ENVIRONMENT = true;

/**
 * A part bound to state: it shows its value, and a press asks for the next.
 *
 * @param {{ value: number, onValueChange: (value: number, details: object) => void }} props
 *   The value the part is given, and the callback that reports a change.
 * @returns {import("react").ReactElement} A button.
 */
function Counter({ value, onValueChange }) {
  return createElement(
    "button",
    { onClick: () => onValueChange(value + 1, { source: "mouse" }) },
    String(value),
  );
}

/** @type {HTMLDivElement} */
let container;
/** @type {import("react-dom/client").Root} */
let root;
/** @type {Array<[number, object]>} */
let reported;

beforeEach(() => {
  vi.useFakeTimers();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  reported = [];
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.useRealTimers();
});

/**
 * Render the part as the state gives it a value.
 *
 * @param {number} state The value of the state.
 */
function render(state) {
  act(() =>
    root.render(
      createElement(ReflexUIScoped, {
        rxAs: Counter,
        rxValue: "value",
        rxChange: "onValueChange",
        value: state,
        onValueChange: (
          /** @type {number} */ value,
          /** @type {object} */ details,
        ) => reported.push([value, details]),
      }),
    ),
  );
}

/** Press the part. */
function press() {
  act(() => container.querySelector("button")?.click());
}

/**
 * Read what the part shows.
 *
 * @returns {string | null | undefined} Its text.
 */
function shown() {
  return container.querySelector("button")?.textContent;
}

test("a second change before the state answers starts from the first", () => {
  render(30);
  press();
  press();
  press();
  expect(reported).toEqual([
    [31, { source: "mouse" }],
    [32, { source: "mouse" }],
    [33, { source: "mouse" }],
  ]);
  expect(shown()).toBe("33");
  // The state answers each in turn: the part shows the last it reported
  // until the state has sent that one back.
  render(31);
  expect(shown()).toBe("33");
  render(32);
  expect(shown()).toBe("33");
  render(33);
  expect(shown()).toBe("33");
  render(40);
  expect(shown()).toBe("40");
});

test("a value of the state no change asked for is shown at once", () => {
  render(30);
  press();
  press();
  render(7);
  expect(shown()).toBe("7");
  press();
  expect(reported.at(-1)).toEqual([8, { source: "mouse" }]);
});

test("a change the state never answers is dropped after a while", () => {
  render(30);
  press();
  expect(shown()).toBe("31");
  act(() => vi.advanceTimersByTime(KEPT_FOR - 1));
  expect(shown()).toBe("31");
  act(() => vi.advanceTimersByTime(1));
  expect(shown()).toBe("30");
});

test("a slow echo is waited for, the part showing its report all along", () => {
  render(30);
  press();
  press();
  act(() => vi.advanceTimersByTime(KEPT_FOR - 1000));
  render(31);
  expect(shown()).toBe("32");
  // Each value the state sends gives the reports left as long again.
  act(() => vi.advanceTimersByTime(KEPT_FOR - 1));
  expect(shown()).toBe("32");
  render(32);
  expect(shown()).toBe("32");
  press();
  expect(reported.at(-1)).toEqual([33, { source: "mouse" }]);
});

test("a late echo answers its report, and leaves the newer ones", () => {
  render(30);
  press();
  act(() => vi.advanceTimersByTime(KEPT_FOR));
  // Given up on: the part shows the state's value, and starts from it.
  expect(shown()).toBe("30");
  press();
  press();
  expect(shown()).toBe("32");
  // The echo of the report given up on is no value from elsewhere: the
  // reports made since stay.
  render(31);
  expect(shown()).toBe("32");
  render(32);
  expect(shown()).toBe("32");
  render(40);
  expect(shown()).toBe("40");
});

test("a part bound to no state is shown as it is given", () => {
  act(() =>
    root.render(
      createElement(ReflexUIScoped, {
        rxAs: Counter,
        value: 5,
        onValueChange: (/** @type {number} */ value) =>
          reported.push([value, {}]),
      }),
    ),
  );
  press();
  expect(shown()).toBe("5");
  expect(reported).toEqual([[6, {}]]);
});
