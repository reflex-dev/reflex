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

test("a late echo retires its report: the same value later is a reset", () => {
  render(30);
  press();
  act(() => vi.advanceTimersByTime(KEPT_FOR));
  expect(shown()).toBe("30");
  // The late echo of the report given up on.
  render(31);
  expect(shown()).toBe("31");
  press();
  render(32);
  press();
  expect(shown()).toBe("33");
  // Another handler sets the state back to 31: no report is waiting on it.
  render(31);
  expect(shown()).toBe("31");
  press();
  expect(reported.at(-1)).toEqual([32, { source: "mouse" }]);
});

test("an echo of a newer report retires the reports given up on", () => {
  render(30);
  press();
  act(() => vi.advanceTimersByTime(KEPT_FOR));
  press();
  press();
  // The state answers the newer reports; the one given up on is past.
  render(32);
  press();
  expect(shown()).toBe("33");
  render(31);
  expect(shown()).toBe("31");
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

/**
 * A part with two values bound to state: a count and a page, each with a
 * button that asks for the next.
 *
 * @param {{ value: number, month: number, onValueChange: (value: number) => void, onMonthChange: (month: number) => void }} props
 *   The values and the callbacks that report their changes.
 * @returns {import("react").ReactElement} The buttons.
 */
function Pair({ value, month, onValueChange, onMonthChange }) {
  return createElement(
    "div",
    null,
    createElement(
      "button",
      { id: "value", onClick: () => onValueChange(value + 1) },
      String(value),
    ),
    createElement(
      "button",
      { id: "month", onClick: () => onMonthChange(month + 1) },
      String(month),
    ),
  );
}

test("two values bound to state are kept apart, changed in turn", () => {
  /** @type {Array<[string, number]>} */
  const reports = [];
  /**
   * Render the part as the state gives it its values.
   *
   * @param {number} value The count.
   * @param {number} month The page.
   */
  const renderPair = (value, month) =>
    act(() =>
      root.render(
        createElement(ReflexUIScoped, {
          rxAs: Pair,
          rxBound: [
            ["value", "onValueChange"],
            ["month", "onMonthChange"],
          ],
          value,
          month,
          onValueChange: (/** @type {number} */ next) =>
            reports.push(["value", next]),
          onMonthChange: (/** @type {number} */ next) =>
            reports.push(["month", next]),
        }),
      ),
    );
  /** @param {string} id The button. */
  const pressPair = (id) =>
    act(() =>
      /** @type {HTMLElement} */ (container.querySelector(`#${id}`)).click(),
    );
  /** @returns {Array<string | null | undefined>} What each button shows. */
  const both = () =>
    ["value", "month"].map(
      (id) => container.querySelector(`#${id}`)?.textContent,
    );
  renderPair(1, 6);
  pressPair("value");
  pressPair("month");
  pressPair("value");
  pressPair("month");
  expect(reports).toEqual([
    ["value", 2],
    ["month", 7],
    ["value", 3],
    ["month", 8],
  ]);
  expect(both()).toEqual(["3", "8"]);
  // The echo of one value answers its own reports and leaves the other's.
  renderPair(2, 6);
  expect(both()).toEqual(["3", "8"]);
  renderPair(2, 7);
  expect(both()).toEqual(["3", "8"]);
  renderPair(3, 8);
  expect(both()).toEqual(["3", "8"]);
  // A value from elsewhere for one is shown, and the other keeps its own.
  pressPair("month");
  renderPair(10, 8);
  expect(both()).toEqual(["10", "9"]);
});

/**
 * A part bound to a list of text and tokens: a press adds a token.
 *
 * @param {{ value: unknown[], onValueChange: (value: unknown[]) => void }} props
 *   The value the part is given, and the callback that reports a change.
 * @returns {import("react").ReactElement} A button.
 */
function Tokens({ value, onValueChange }) {
  const token = { type: "mention", value: `p${value.length}`, label: "Ada" };
  return createElement(
    "button",
    { onClick: () => onValueChange([...value, token]) },
    JSON.stringify(value),
  );
}

/**
 * Render the list part as the state gives it a value.
 *
 * @param {unknown[]} state The value of the state, a new copy each time.
 */
function renderTokens(state) {
  act(() =>
    root.render(
      createElement(ReflexUIScoped, {
        rxAs: Tokens,
        rxValue: "value",
        rxChange: "onValueChange",
        value: structuredClone(state),
        onValueChange: (/** @type {unknown[]} */ value) =>
          reported.push([value.length, {}]),
      }),
    ),
  );
}

test("a list of tokens the state sends back as copies answers its reports", () => {
  renderTokens(["Hi "]);
  press();
  press();
  const two = [
    "Hi ",
    { type: "mention", value: "p1", label: "Ada" },
    { type: "mention", value: "p2", label: "Ada" },
  ];
  expect(shown()).toBe(JSON.stringify(two));
  // The echo of the first report is a copy: the second stays shown.
  renderTokens(two.slice(0, 2));
  expect(shown()).toBe(JSON.stringify(two));
  renderTokens(two);
  expect(shown()).toBe(JSON.stringify(two));
  renderTokens(["Bye"]);
  expect(shown()).toBe(JSON.stringify(["Bye"]));
});

/**
 * A part bound to an object, as the image cropper is to its crop: a press
 * moves the crop right.
 *
 * @param {{ value: { x: number, y: number }, onValueChange: (value: { x: number, y: number }) => void }} props
 *   The value the part is given, and the callback that reports a change.
 * @returns {import("react").ReactElement} A button.
 */
function Crop({ value, onValueChange }) {
  return createElement(
    "button",
    { onClick: () => onValueChange({ ...value, x: value.x + 10 }) },
    JSON.stringify(value),
  );
}

/**
 * Render the object part as the state gives it a value.
 *
 * @param {{ x: number, y: number }} state The value of the state, a new copy
 *   each time.
 */
function renderCrop(state) {
  act(() =>
    root.render(
      createElement(ReflexUIScoped, {
        rxAs: Crop,
        rxValue: "value",
        rxChange: "onValueChange",
        value: structuredClone(state),
        onValueChange: (/** @type {{ x: number }} */ value) =>
          reported.push([value.x, {}]),
      }),
    ),
  );
}

test("an object the state sends back as a copy answers its report, and leaves the newer one", () => {
  renderCrop({ x: 0, y: 5 });
  press();
  press();
  expect(shown()).toBe(JSON.stringify({ x: 20, y: 5 }));
  // The echo of the first move is a copy: the second move stays shown.
  renderCrop({ x: 10, y: 5 });
  expect(shown()).toBe(JSON.stringify({ x: 20, y: 5 }));
  renderCrop({ x: 20, y: 5 });
  expect(shown()).toBe(JSON.stringify({ x: 20, y: 5 }));
  renderCrop({ x: 0, y: 0 });
  expect(shown()).toBe(JSON.stringify({ x: 0, y: 0 }));
  expect(reported).toEqual([
    [10, {}],
    [20, {}],
  ]);
});
