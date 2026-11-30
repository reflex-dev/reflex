// The name of the radio buttons of a group that is given none.
//
// The browser takes radio buttons for one group by their name. A group given
// none names its buttons from React's useId, the same on the server and in
// the browser. The name reaches the buttons through a context, so that each
// group a list renders has its own, whichever component renders a button.

import { createContext, createElement, useContext, useId } from "react";

const RadioName = createContext(/** @type {string | undefined} */ (undefined));

/**
 * Name the radio buttons below: one name for each rendered group.
 *
 * @param {{ children?: import("react").ReactNode }} props What the group holds.
 * @returns {import("react").ReactElement} Its children, under the name.
 */
export function ReflexUIRadioName({ children }) {
  return createElement(RadioName.Provider, { value: useId() }, children);
}

/**
 * A radio button, named by the group it is rendered in.
 *
 * @param {import("react").InputHTMLAttributes<HTMLInputElement>} props The
 *   props of the input.
 * @returns {import("react").ReactElement} The input.
 */
export function ReflexUIRadioInput(props) {
  return createElement("input", { ...props, name: useContext(RadioName) });
}
