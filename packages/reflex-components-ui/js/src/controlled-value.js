// The value of an rx.ui component bound to state, which the state sends back
// later than the next key.
//
// A UI SDK component controlled by `value` shows what it is given. Bound to
// state, it is given what it reported a round trip ago, and a fast typist's
// next keys are lost. This shows what the component reported at once, and
// takes a value from the state only when it is not the echo of one the
// component reported: an echo moves the state along, anything else replaces
// what is shown. Reflex buffers a native input with react-debounce-input for
// the same reason.

import { createElement, useState } from "react";

/**
 * The props of a component whose value the state controls.
 *
 * @typedef {object} ControlledProps
 * @property {import("react").ElementType} rxAs What is rendered.
 * @property {unknown} value The value the state holds.
 * @property {((value: unknown, ...rest: unknown[]) => void) | undefined} [onValueChange]
 *   What the component reports a change to, the state's event among them.
 */

/**
 * What is shown, the last value the state gave, and the values reported to
 * it whose echo has not come back.
 *
 * @typedef {object} Buffer
 * @property {unknown} shown
 * @property {unknown} given
 * @property {unknown[]} sent
 */

/**
 * Render a component controlled by state, without losing what is typed.
 *
 * @param {ControlledProps & Record<string, unknown>} props The component, its
 *   value and its change callback, and its other props.
 * @returns {import("react").ReactElement} The component, given what was
 *   last reported, or the value the state replaced it with.
 */
export function ReflexUIControlled({ rxAs, value, onValueChange, ...props }) {
  const [buffer, setBuffer] = useState(
    /** @type {Buffer} */ ({ shown: value, given: value, sent: [] }),
  );
  let current = buffer;
  if (!Object.is(value, buffer.given)) {
    const echo = buffer.sent.findIndex((sent) => Object.is(sent, value));
    current =
      echo === -1
        ? { shown: value, given: value, sent: [] }
        : {
            shown: buffer.shown,
            given: value,
            sent: buffer.sent.slice(echo + 1),
          };
    setBuffer(current);
  }
  return createElement(rxAs, {
    ...props,
    value: current.shown,
    /**
     * @param {unknown} next The value the component reports.
     * @param {unknown[]} rest The details of the change.
     */
    onValueChange: (next, ...rest) => {
      setBuffer((previous) => ({
        ...previous,
        shown: next,
        sent: [...previous.sent, next],
      }));
      onValueChange?.(next, ...rest);
    },
  });
}
