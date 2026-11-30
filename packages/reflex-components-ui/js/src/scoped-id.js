// The ids, names and values an rx.ui component needs one of for each time it
// is rendered: the id of a field's control and the label that points at it,
// the name of the radio buttons of a group, the value of an item.
//
// A component that owns them takes an id from React's useId, the same on the
// server and in the browser, and gives it to what it renders through a
// context: each instance a page renders, each row of a list included, has its
// own, whichever component renders the parts that read it.

import { createContext, createElement, useContext, useId } from "react";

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
 */

/**
 * Render an element, with the props that name it set from its scope's id.
 *
 * Outside a scope the element is rendered as it is given.
 *
 * @param {ScopedProps & Record<string, unknown>} props The element, what it
 *   reads, and its other props.
 * @returns {import("react").ReactElement} The element, in its own scope when
 *   it owns one.
 */
export function ReflexUIScoped({ rxAs, rxIds, rxScope, ...props }) {
  const own = useId();
  const outer = useContext(Scope);
  const id = rxScope ? own : outer;
  if (rxIds && id !== undefined) {
    for (const prop in rxIds) props[prop] = id + rxIds[prop];
  }
  const element = createElement(rxAs, props);
  return rxScope
    ? createElement(Scope.Provider, { value: own }, element)
    : element;
}
