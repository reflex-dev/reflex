// The refs of the elements that have an id, by name. Apart from
// utils/state.js, which re-exports its names, so that a page whose only need
// is to register a ref bundles none of the event runtime.
import { useRef } from "react";

// Dictionary holding component references. Internal: not covered by any
// compatibility guarantee. Framework vars reach it through `Var._as_ref()`,
// whose var data imports `refs`. It is also published as a global, only so
// code written against 0.10 that reads `refs[...]` without the import keeps
// working; a module that binds its own `refs` shadows the global.
export const refs = {};
globalThis.refs = refs;

const registeredRefHandles = Object.create(null);

/**
 * Read a registered ref even if its component mounts later.
 * @param {string} name The registry key, e.g. "ref_my_id".
 * @returns {{ readonly current: any }} The ref object.
 */
export const getRegisteredRef = (name) => {
  return (registeredRefHandles[name] ??= {
    get current() {
      return refs[name]?.current ?? null;
    },
  });
};

/**
 * Create a ref and register it in `refs` under the given name.
 * @param {string} name The registry key, e.g. "ref_my_id".
 * @returns {import("react").RefObject<any>} The ref object.
 */
export const useRegisteredRef = (name) => {
  const ref = useRef(null);
  refs[name] = ref;
  return ref;
};
