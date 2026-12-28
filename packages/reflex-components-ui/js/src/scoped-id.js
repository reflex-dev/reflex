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
 * @property {Array<[string, string]>} [rxBound] The props of each value
 *   bound to state and of the callback that reports its change, for an
 *   element with more than one: each is kept on its own.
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
 * is a new array each render, with the same items; an object the state sends
 * back, such as the crop of an image cropper, is a copy with the same fields.
 *
 * @param {unknown} one A value.
 * @param {unknown} other Another value.
 * @returns {boolean} Whether they are the same, arrays of the same items or
 *   objects of the same fields.
 */
function same(one, other) {
  if (Array.isArray(one) && Array.isArray(other)) {
    return (
      one.length === other.length &&
      one.every((item, index) => sameItem(item, other[index]))
    );
  }
  return sameItem(one, other);
}

/**
 * What a part keeps of one value bound to state.
 *
 * @typedef {object} Field
 * @property {unknown[]} reported The values reported that the state has not
 *   sent back yet, oldest first.
 * @property {unknown[]} dropped Those given up on, oldest first, whose echo is
 *   still an answer until the state answers one of them or a newer report.
 * @property {unknown} given The value of the state the last render was given.
 * @property {number} heard When the last report or state value came.
 * @property {ReturnType<typeof setTimeout> | undefined} timer When to give up.
 */

/**
 * Show a part the value it last reported, until the state sends it back.
 *
 * @param {Field} field What the part keeps of the value.
 * @param {Record<string, unknown>} props The props of the part, changed in
 *   place: the value shown and the callback that reports a change.
 * @param {string} valueProp The prop of the value.
 * @param {string} changeProp The prop of the callback.
 * @param {() => void} rerender Render the part again.
 */
function keep(field, props, valueProp, changeProp, rerender) {
  const value = props[valueProp];
  if (!same(field.given, value)) {
    field.given = value;
    field.heard = Date.now();
    // The state answers reports in order, up to the one it sends back: an
    // answer retires the reports given up on before it too, so their values
    // come back later as values from elsewhere. A value none of them asked
    // for comes from elsewhere, and is the one shown.
    const answered = field.reported.findIndex((one) => same(one, value));
    const late = field.dropped.findIndex((one) => same(one, value));
    if (answered !== -1) {
      field.reported = field.reported.slice(answered + 1);
      field.dropped = [];
    } else if (late !== -1) {
      field.dropped = field.dropped.slice(late + 1);
    } else {
      field.reported = [];
      field.dropped = [];
    }
  }
  const waiting = field.reported;
  if (waiting.length > 0) props[valueProp] = waiting[waiting.length - 1];
  const change =
    /** @type {((value: unknown, ...rest: unknown[]) => unknown) | undefined} */ (
      props[changeProp]
    );
  /** Give up on the reports the state has said nothing of for a while. */
  const expire = () => {
    const left = field.heard + KEPT_FOR - Date.now();
    if (left > 0) {
      field.timer = setTimeout(expire, left);
      return;
    }
    field.dropped = [...field.dropped, ...field.reported];
    field.reported = [];
    rerender();
  };
  props[changeProp] = (
    /** @type {unknown} */ reported,
    /** @type {unknown[]} */ ...rest
  ) => {
    field.reported = [...field.reported, reported];
    field.heard = Date.now();
    clearTimeout(field.timer);
    field.timer = setTimeout(expire, KEPT_FOR);
    rerender();
    return change?.(reported, ...rest);
  };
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
  rxBound,
  rxAgent,
  ...props
}) {
  const own = useId();
  const outer = useContext(Scope);
  const id = rxScope ? own : outer;
  if (rxIds && id !== undefined) {
    for (const prop in rxIds) props[prop] = id + rxIds[prop];
  }
  // What each value bound to state keeps, by its prop.
  const fields = useRef(/** @type {Record<string, Field>} */ ({}));
  const [, rerender] = useState(0);
  useEffect(
    () => () => {
      for (const field of Object.values(fields.current)) {
        clearTimeout(field.timer);
      }
    },
    [],
  );
  const bound =
    rxBound ??
    (rxValue !== undefined && rxChange !== undefined
      ? [[rxValue, rxChange]]
      : []);
  for (const [valueProp, changeProp] of bound) {
    const field = (fields.current[valueProp] ??= {
      reported: [],
      dropped: [],
      given: undefined,
      heard: 0,
      timer: undefined,
    });
    keep(field, props, valueProp, changeProp, () =>
      rerender((count) => count + 1),
    );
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
