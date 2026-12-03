// What an rx.ui component takes from React itself, rather than from its
// props alone.
//
// The ids, names and values it needs one of for each time it is rendered: the
// id of a field's control and the label that points at it, the name of the
// radio buttons of a group, the value of an item. A component that owns them
// takes an id from React's useId, the same on the server and in the browser,
// and gives it to what it renders through a context: each instance a page
// renders, each row of a list included, has its own, whichever component
// renders the parts that read it.
//
// The value a part bound to state last reported. The part asks for a change,
// and the state sends the value back a round trip later: until then the part
// is shown the value it asked for, so that a second change, a key held down
// or pressed twice, starts from the first rather than from the value before.

import {
  createContext,
  createElement,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";

// How long a part keeps showing the values it asked for while the state
// sends nothing back for it: the time from the last report, or from the last
// value the state sent, whichever is later. Past it, the handler is taken to
// have kept the value it had, and the part shows the state's value again. A
// round trip that takes longer only shows the state's value until its echo
// arrives, which is still taken as the answer to its report.
export const KEPT_FOR = 5000;

const Scope = createContext(/** @type {string | undefined} */ (undefined));

/**
 * The props of an element that reads the id of its scope.
 *
 * @typedef {object} ScopedProps
 * @property {import("react").ElementType} rxAs What is rendered.
 * @property {Record<string, string>} [rxIds] Each prop to set from the id,
 *   and what follows the id in it.
 * @property {boolean} [rxScope] Whether the element owns an id of its own,
 *   which what it renders reads.
 * @property {string} [rxValue] The prop of a value bound to state, which the
 *   element is shown as it last reported it until the state changes it.
 * @property {string} [rxChange] The prop of the callback that reports a
 *   change of that value, with the value first.
 * @property {string} [rxAgent] The kind of native control the element is to
 *   UI SDK's agent bridge, whose module registers how each kind is rendered:
 *   see `agent-controls.js`. Without the bridge, the element is rendered as
 *   it is.
 */

/**
 * Say whether two items of a list of the state are the same item.
 *
 * An object the state sends back, such as a token of a token input, is a copy
 * of the one reported, with the same fields.
 *
 * @param {unknown} one An item.
 * @param {unknown} other Another item.
 * @returns {boolean} Whether they are the same, or objects of the same fields.
 */
function sameItem(one, other) {
  if (Object.is(one, other)) return true;
  if (
    typeof one !== "object" ||
    typeof other !== "object" ||
    one === null ||
    other === null ||
    Array.isArray(one) ||
    Array.isArray(other)
  ) {
    return false;
  }
  const keys = Object.keys(one);
  return (
    keys.length === Object.keys(other).length &&
    keys.every((key) =>
      Object.is(
        /** @type {Record<string, unknown>} */ (one)[key],
        /** @type {Record<string, unknown>} */ (other)[key],
      ),
    )
  );
}

/**
 * Say whether two values of the state are the same value.
 *
 * A list written around a value of the state, such as the value of a slider,
 * is a new array each render, with the same items.
 *
 * @param {unknown} one A value.
 * @param {unknown} other Another value.
 * @returns {boolean} Whether they are the same, or arrays of the same items.
 */
function same(one, other) {
  if (Object.is(one, other)) return true;
  return (
    Array.isArray(one) &&
    Array.isArray(other) &&
    one.length === other.length &&
    one.every((item, index) => sameItem(item, other[index]))
  );
}

/**
 * Render an element, with the props that name it set from its scope's id, and
 * the value it last reported.
 *
 * Outside a scope the element is rendered as it is given.
 *
 * @param {ScopedProps & Record<string, unknown>} props The element, what it
 *   reads, and its other props.
 * @returns {import("react").ReactElement} The element, in its own scope when
 *   it owns one.
 */
export function ReflexUIScoped({
  rxAs,
  rxIds,
  rxScope,
  rxValue,
  rxChange,
  rxAgent,
  ...props
}) {
  const own = useId();
  const outer = useContext(Scope);
  const id = rxScope ? own : outer;
  if (rxIds && id !== undefined) {
    for (const prop in rxIds) props[prop] = id + rxIds[prop];
  }
  // The values reported that the state has not sent back yet, oldest first;
  // those given up on, whose echo is still an answer; the value of the state
  // the last render was given; and when the last report or state value came.
  const reported = useRef(/** @type {unknown[]} */ ([]));
  const dropped = useRef(/** @type {unknown[]} */ ([]));
  const given = useRef(/** @type {unknown} */ (undefined));
  const heard = useRef(0);
  const [, rerender] = useState(0);
  const timer = useRef(
    /** @type {ReturnType<typeof setTimeout> | undefined} */ (undefined),
  );
  useEffect(() => () => clearTimeout(timer.current), []);
  if (rxValue !== undefined && rxChange !== undefined) {
    const value = props[rxValue];
    if (!same(given.current, value)) {
      given.current = value;
      heard.current = Date.now();
      // The state answers the reports up to the one it sends back. A value
      // none of them asked for, nor any given up on, comes from elsewhere,
      // and is the one shown.
      const answered = reported.current.findIndex((one) => same(one, value));
      if (answered !== -1) {
        reported.current = reported.current.slice(answered + 1);
      } else if (!dropped.current.some((one) => same(one, value))) {
        reported.current = [];
        dropped.current = [];
      }
    }
    const waiting = reported.current;
    if (waiting.length > 0) props[rxValue] = waiting[waiting.length - 1];
    const change =
      /** @type {((value: unknown, ...rest: unknown[]) => unknown) | undefined} */ (
        props[rxChange]
      );
    /** Give up on the reports the state has said nothing of for a while. */
    const expire = () => {
      const left = heard.current + KEPT_FOR - Date.now();
      if (left > 0) {
        timer.current = setTimeout(expire, left);
        return;
      }
      dropped.current = [...dropped.current, ...reported.current];
      reported.current = [];
      rerender((count) => count + 1);
    };
    props[rxChange] = (
      /** @type {unknown} */ value,
      /** @type {unknown[]} */ ...rest
    ) => {
      reported.current = [...reported.current, value];
      heard.current = Date.now();
      clearTimeout(timer.current);
      timer.current = setTimeout(expire, KEPT_FOR);
      rerender((count) => count + 1);
      return change?.(value, ...rest);
    };
  }
  const control =
    rxAgent === undefined
      ? undefined
      : /** @type {any} */ (globalThis).reflexUIAgentControls?.[rxAgent];
  const element =
    control === undefined
      ? createElement(rxAs, props)
      : createElement(control, { ...props, rxTag: rxAs });
  return rxScope
    ? createElement(Scope.Provider, { value: own }, element)
    : element;
}
