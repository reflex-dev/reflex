import { createAgent } from "@ui-sdk/react/agent";
import { act, createElement, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, test } from "vitest";

import "../src/agent-controls.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/** @type {Record<string, (props: Record<string, unknown>) => import("react").ReactNode>} */
const controls = /** @type {any} */ (globalThis).reflexUIAgentControls;

/** @type {import("react-dom/client").Root | null} */
let root = null;

afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.replaceChildren();
});

/**
 * Render a page with the agent bridge on.
 *
 * @param {() => import("react").ReactNode} Page The page.
 * @returns {ReturnType<typeof createAgent>} The agent.
 */
function render(Page) {
  const agent = createAgent({ timeout: 20_000 });
  const container = document.createElement("div");
  document.body.append(container);
  act(() => {
    root = createRoot(container);
    root.render(createElement(Page));
  });
  return agent;
}

/**
 * A radio button inside its label.
 *
 * @param {string} value Its value, and its text.
 * @param {{ checked?: boolean, disabled?: boolean }} options Its state.
 * @returns {import("react").ReactNode} The label.
 */
const radio = (value, { checked = false, disabled = false }) =>
  createElement(
    "label",
    { key: value },
    createElement("input", {
      type: "radio",
      name: "size",
      value,
      defaultChecked: checked,
      disabled,
    }),
    value,
  );

test("a checked radio button that is disabled is still the value the agent reads", () => {
  const agent = render(() =>
    controls["radio-group"]({
      rxTag: "div",
      "aria-label": "Size",
      children: [
        radio("small", {}),
        radio("large", { checked: true, disabled: true }),
      ],
    }),
  );
  // A ref counts the parts of the page since it loaded: of every test here.
  const [{ ref }] = agent.snapshot();
  expect(agent.snapshot()).toEqual([
    {
      ref,
      component: "radio-group",
      actions: ["setValue"],
      label: "Size",
      value: "large",
      items: [{ value: "small", label: "small" }],
    },
  ]);
});

test("a group whose every radio button is disabled reads its value, and offers no item", () => {
  const agent = render(() =>
    controls["radio-group"]({
      rxTag: "div",
      "aria-label": "Size",
      children: [
        radio("small", { disabled: true }),
        radio("large", { checked: true, disabled: true }),
      ],
    }),
  );
  // A ref counts the parts of the page since it loaded: of every test here.
  const [{ ref }] = agent.snapshot();
  expect(agent.snapshot()).toEqual([
    {
      ref,
      component: "radio-group",
      actions: ["setValue"],
      label: "Size",
      value: "large",
    },
  ]);
});

/** How long the state of the slow page takes to answer a change. */
let ROUND_TRIP = 2500;

/**
 * A group of checkboxes bound to a state that answers each change late, as
 * one bound to an app's state across a slow connection.
 *
 * @returns {import("react").ReactNode} The group.
 */
function SlowToppings() {
  const [checked, setChecked] = useState(/** @type {string[]} */ ([]));
  /** @param {import("react").ChangeEvent<HTMLInputElement>} event */
  const changed = (event) => {
    const { value, checked: on } = event.target;
    setTimeout(
      () =>
        setChecked((now) =>
          on ? [...now, value] : now.filter((item) => item !== value),
        ),
      ROUND_TRIP,
    );
  };
  return controls["checkbox-group"]({
    rxTag: "div",
    "aria-label": "Toppings",
    children: ["cheese", "olives"].map((value) =>
      createElement(
        "label",
        { key: value },
        createElement("input", {
          type: "checkbox",
          value,
          checked: checked.includes(value),
          onChange: changed,
        }),
        value,
      ),
    ),
  });
}

test("a checkbox group whose state answers late keeps each box the agent checks", async () => {
  const agent = render(SlowToppings);
  // As in a browser: React puts a controlled checkbox back as soon as it
  // is clicked, not when a test's `act` ends.
  globalThis.IS_REACT_ACT_ENVIRONMENT = false;
  const result = await agent.act({
    steps: [
      { ref: "Toppings", action: "setValue", args: [["cheese", "olives"]] },
    ],
  });
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  expect(result.ok).toBe(true);
  expect(
    [...document.querySelectorAll("input:checked")].map(
      (box) => /** @type {HTMLInputElement} */ (box).value,
    ),
  ).toEqual(["cheese", "olives"]);
}, 20_000);

test("a checkbox the page never shows checked fails the step, rather than losing it", async () => {
  ROUND_TRIP = 60_000;
  const agent = render(SlowToppings);
  const [{ ref }] = agent.snapshot();
  globalThis.IS_REACT_ACT_ENVIRONMENT = false;
  const result = await agent.act({
    steps: [{ ref: "Toppings", action: "setValue", args: [["cheese"]] }],
  });
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  ROUND_TRIP = 2500;
  expect([result.ok, result.error]).toEqual([
    false,
    {
      step: 0,
      message: `setValue on Toppings (${ref}) failed: The page did not show "cheese" checked.`,
    },
  ]);
}, 20_000);
