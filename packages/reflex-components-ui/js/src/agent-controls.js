// The native controls of rx.ui, as UI SDK's agent bridge sees them.
//
// A text field, a text area, a checkbox, a switch, a group of checkboxes or of
// checkbox cards, a radio group, radio cards and a segmented control are
// native inputs, so that they work before the page's javascript loads,
// and the bridge sees only the components UI SDK gives a behaviour. Each
// kind here is a primitive of UI SDK, `definePrimitive`, that adds nothing to
// what the element does: it reads the element's state for the bridge, and an
// agent's step changes the element as a person would, clicking or typing, through
// the same React handlers. The event it dispatches says it came from the
// agent, which the handler of rx.ui hands over as the source of the change.
//
// The module that creates the bridge imports this one, so a page without the
// bridge loads none of it. It registers each kind on `globalThis`, where the
// element that renders an rx.ui control looks the kind up.

import { definePrimitive, labelOf } from "@ui-sdk/core";
import { usePart, usePrimitive } from "@ui-sdk/react/primitive";
import { useEffect } from "react";

import { KEPT_FOR } from "./scoped-id.js";

// What an event an agent's step dispatches carries, for the handler.
export const SOURCE = "reflexUISource";

/**
 * Press an element as a person does, saying the agent did.
 *
 * A click on a checkbox or a radio button checks it, and fires the change
 * React's `onChange` hears.
 *
 * @param {HTMLElement} el The element.
 */
function press(el) {
  const click = new MouseEvent("click", { bubbles: true, cancelable: true });
  Object.defineProperty(click, SOURCE, { value: "agent" });
  el.dispatchEvent(click);
}

/**
 * Read an input as an element of the page.
 *
 * @param {HTMLElement | undefined} el A bound element.
 * @returns {HTMLInputElement | undefined} The element, when it is an input.
 */
function input(el) {
  return el instanceof HTMLInputElement ? el : undefined;
}

/**
 * The radio buttons of a group, with the text that names each.
 *
 * @param {HTMLElement | undefined} root The element of the group.
 * @returns {Array<{ el: HTMLInputElement, value: string, label: string }>} Each
 *   radio button that is not disabled, in page order: those an agent may
 *   choose.
 */
function radios(root) {
  if (!root) return [];
  return [...root.querySelectorAll("input[type=radio]")]
    .filter((el) => el instanceof HTMLInputElement && !el.disabled)
    .map((el) => {
      const radio = /** @type {HTMLInputElement} */ (el);
      const label = radio.labels?.[0] ?? radio.closest("label");
      return {
        el: radio,
        value: radio.value,
        label: label ? labelOf(label).trim() : radio.value,
      };
    });
}

/**
 * The primitive of a native checkbox, or of a switch.
 *
 * @param {string} name What the bridge calls it.
 * @returns {import("@ui-sdk/core").Primitive} The
 *   primitive.
 */
const checked = (name) =>
  definePrimitive({
    name,
    state: () => ({ checked: false }),
    controlled: ["checked"],
    api: (context) => ({
      /** Read whether the checkbox is checked, as the page shows it. */
      read() {
        const el = input(context.element("root"));
        if (el) context.store.set({ checked: el.checked });
      },
      /**
       * Check or uncheck the checkbox.
       *
       * @param {boolean} checked Whether it is to be checked.
       */
      setChecked(checked) {
        const el = input(context.element("root"));
        if (el && el.checked !== Boolean(checked)) press(el);
      },
    }),
    agent: { actions: ["setChecked"] },
    slots: (slot) => ({
      root: slot({
        bind: (el, part) => {
          const read = () => part.api.read();
          read();
          el.addEventListener("change", read);
          return () => el.removeEventListener("change", read);
        },
      }),
    }),
  });

/**
 * The primitive of the element around a group of native radio buttons.
 *
 * @param {string} name What the bridge calls it.
 * @returns {import("@ui-sdk/core").Primitive} The
 *   primitive.
 */
const choice = (name) =>
  definePrimitive({
    name,
    state: () => ({ value: /** @type {string | undefined} */ (undefined) }),
    controlled: ["value"],
    api: (context) => ({
      /** Read the value of the checked radio button, as the page shows it. */
      read() {
        // Among every radio button: a checked one that is disabled is still
        // the value the page shows and submits.
        const checked = context
          .element("root")
          ?.querySelector("input[type=radio]:checked");
        context.store.set({
          value:
            checked instanceof HTMLInputElement ? checked.value : undefined,
        });
      },
      /** @returns {Array<{ value: string, label: string }>} The choices. */
      items() {
        return radios(context.element("root")).map(({ value, label }) => ({
          value,
          label,
        }));
      },
      /**
       * Check the radio button of a value, or of a label.
       *
       * @param {string} value The value, or the text of its label.
       */
      setValue(value) {
        const wanted = String(value);
        const choices = radios(context.element("root"));
        const radio =
          choices.find((choice) => choice.value === wanted) ??
          choices.find((choice) => choice.label === wanted);
        if (radio && !radio.el.checked) press(radio.el);
      },
    }),
    agent: {
      actions: ["setValue"],
      closed: true,
      items: (api) => api.items(),
    },
    slots: (slot) => ({
      root: slot({
        bind: (el, part) => {
          const read = () => part.api.read();
          read();
          el.addEventListener("change", read);
          return () => el.removeEventListener("change", read);
        },
      }),
    }),
  });

/**
 * Type into a text field as a person does, saying the agent did.
 *
 * The value is set through the element's own setter, which React's tracker
 * of the value does not see, so the input event is a change to React.
 *
 * @param {HTMLInputElement | HTMLTextAreaElement} el The field.
 * @param {string} value Its new value.
 */
function type(el, value) {
  const prototype = Object.getPrototypeOf(el);
  Object.getOwnPropertyDescriptor(prototype, "value")?.set?.call(el, value);
  const event = new InputEvent("input", {
    bubbles: true,
    inputType: "insertReplacementText",
  });
  Object.defineProperty(event, SOURCE, { value: "agent" });
  el.dispatchEvent(event);
}

/**
 * Read a text field as an element of the page.
 *
 * @param {HTMLElement | undefined} el A bound element.
 * @returns {HTMLInputElement | HTMLTextAreaElement | undefined} The element,
 *   when it is a field of text.
 */
function field(el) {
  return el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement
    ? el
    : undefined;
}

/**
 * The primitive of a native field of text.
 *
 * @param {string} name What the bridge calls it.
 * @returns {import("@ui-sdk/core").Primitive} The primitive.
 */
const text = (name) =>
  definePrimitive({
    name,
    state: () => ({ value: "" }),
    controlled: ["value"],
    api: (context) => ({
      /** Read the text of the field, as the page shows it. */
      read() {
        const el = field(context.element("root"));
        if (el) context.store.set({ value: el.value });
      },
      /**
       * Replace the text of the field.
       *
       * @param {string} value The new text.
       */
      setValue(value) {
        const el = field(context.element("root"));
        if (el && !el.disabled && !el.readOnly) type(el, String(value ?? ""));
      },
      /** Empty the field. */
      clear() {
        const el = field(context.element("root"));
        if (el && !el.disabled && !el.readOnly) type(el, "");
      },
    }),
    agent: { actions: ["setValue", "clear"] },
    slots: (slot) => ({
      root: slot({
        bind: (el, part) => {
          const read = () => part.api.read();
          read();
          el.addEventListener("input", read);
          return () => el.removeEventListener("input", read);
        },
      }),
    }),
  });

// How often a step looks whether the page shows a change it made: a timer,
// which runs in a tab that is hidden, where animation frames do not.
const LOOK_EVERY = 25;

/**
 * Wait until the page shows something, for as long as a bound control shows
 * a value it reported without the state answering.
 *
 * @param {() => boolean} done Whether it does.
 * @returns {Promise<boolean>} Whether it did in time.
 */
function shown(done) {
  const until = Date.now() + KEPT_FOR;
  return new Promise((resolve) => {
    const check = () => {
      if (done()) resolve(true);
      else if (Date.now() > until) resolve(false);
      else setTimeout(check, LOOK_EVERY);
    };
    check();
  });
}

/**
 * The checkboxes of a group, with the text that names each.
 *
 * @param {HTMLElement | undefined} root The element of the group.
 * @returns {Array<{ el: HTMLInputElement, value: string, label: string }>} Each
 *   checkbox, in page order.
 */
function checkboxes(root) {
  if (!root) return [];
  return [...root.querySelectorAll("input[type=checkbox]")].map((el) => {
    const box = /** @type {HTMLInputElement} */ (el);
    const label = box.labels?.[0] ?? box.closest("label");
    return {
      el: box,
      value: box.value,
      label: label ? labelOf(label).trim() : box.value,
    };
  });
}

/**
 * The primitive of the element around a group of native checkboxes.
 *
 * @param {string} name What the bridge calls it.
 * @returns {import("@ui-sdk/core").Primitive} The primitive.
 */
const several = (name) =>
  definePrimitive({
    name,
    state: () => ({
      value: /** @type {string[]} */ ([]),
      // While a step presses the boxes one at a time, which the bridge
      // waits for: an action's promise it does not.
      pending: false,
      error: /** @type {string | undefined} */ (undefined),
    }),
    controlled: ["value"],
    api: (context) => ({
      /** Read the values of the checked checkboxes, as the page shows them. */
      read() {
        context.store.set({
          value: checkboxes(context.element("root"))
            .filter((box) => box.el.checked)
            .map((box) => box.value),
        });
      },
      /** @returns {Array<{ value: string, label: string }>} The choices. */
      items() {
        return checkboxes(context.element("root"))
          .filter((box) => !box.el.disabled)
          .map(({ value, label }) => ({ value, label }));
      },
      /**
       * Check the checkboxes of some values, or of their labels, and uncheck
       * the others.
       *
       * One at a time: a group bound to state reads its checkboxes when one
       * changes, and React shows each as the state has it until the state
       * answers, so the next waits for the page to show the last.
       *
       * @param {string[] | string} values The values to check.
       * @returns {Promise<void>} When the page shows every one.
       * @throws {Error} If the page does not show one in time.
       */
      async setValue(values) {
        const wanted = (Array.isArray(values) ? values : [values]).map(String);
        context.store.set({ pending: true, error: undefined });
        try {
          for (const box of checkboxes(context.element("root"))) {
            const on = wanted.includes(box.value) || wanted.includes(box.label);
            if (box.el.disabled || box.el.checked === on) continue;
            press(box.el);
            // The next press reads the page, which would lose this one.
            if (!(await shown(() => box.el.checked === on))) {
              const error = `The page did not show "${box.label}" ${on ? "checked" : "unchecked"}.`;
              context.store.set({ error });
              throw new Error(error);
            }
          }
        } finally {
          context.store.set({ pending: false });
        }
      },
    }),
    agent: {
      actions: ["setValue"],
      closed: true,
      items: (api) => api.items(),
    },
    slots: (slot) => ({
      root: slot({
        bind: (el, part) => {
          const read = () => part.api.read();
          read();
          el.addEventListener("change", read);
          return () => el.removeEventListener("change", read);
        },
      }),
    }),
  });

/**
 * Render a native control as a part of a primitive, for the agent bridge.
 *
 * The element is the one rx.ui renders without the bridge, with the
 * `data-slot` of the primitive. After each render, the primitive reads the
 * element: a control bound to state is changed by React, which fires no
 * event.
 *
 * @param {import("@ui-sdk/core").Primitive} primitive
 *   The kind of control.
 * @param {{ rxTag: string } & Record<string, unknown>} props The element and
 *   its props.
 * @returns {import("react").ReactNode} The element.
 */
function useNative(primitive, { rxTag, ...props }) {
  const handle = usePrimitive(primitive, {});
  useEffect(() => {
    /** @type {{ read: () => void }} */ (handle.api).read();
  });
  return usePart(handle, "root", {}, props, /** @type {any} */ (rxTag));
}

/**
 * Render a native control as a part of the primitive of its kind.
 *
 * @param {import("@ui-sdk/core").Primitive} primitive
 *   The kind.
 * @returns {(props: { rxTag: string } & Record<string, unknown>) => import("react").ReactNode}
 *   The component that renders it.
 */
const control = (primitive) => (props) => useNative(primitive, props);

/**
 * Each kind of native control, by the name rx.ui renders it with.
 *
 * @type {Record<string, (props: { rxTag: string } & Record<string, unknown>) => import("react").ReactNode>}
 */
const controls = {
  checkbox: control(checked("checkbox")),
  switch: control(checked("switch")),
  "radio-group": control(choice("radio-group")),
  "segmented-control": control(choice("segmented-control")),
  input: control(text("input")),
  textarea: control(text("textarea")),
  "checkbox-group": control(several("checkbox-group")),
};

/** @type {any} */ (globalThis).reflexUIAgentControls = controls;
