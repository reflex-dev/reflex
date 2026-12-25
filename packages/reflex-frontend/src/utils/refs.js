// The refs of the elements that have an id, by name, and the callback refs
// that attach one element to several. Apart from utils/state.js, which
// re-exports its names, so that a page whose only need is to register or join
// a ref bundles none of the event runtime.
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

/**
 * Merge refs into a single callback ref, attaching the node to all of them.
 *
 * Handles ref objects and callback refs, including React 19 callback refs
 * that return a cleanup function.
 * @param refsToMerge The refs to merge.
 * @returns The merged callback ref.
 */
export const mergeRefs =
  (...refsToMerge) =>
  (node) => {
    const cleanups = refsToMerge.map((ref) => {
      if (ref == null) {
        return null;
      }
      if (typeof ref === "function") {
        const cleanup = ref(node);
        return typeof cleanup === "function" ? cleanup : () => ref(null);
      }
      ref.current = node;
      return () => {
        ref.current = null;
      };
    });
    return () => {
      for (const cleanup of cleanups) {
        cleanup?.();
      }
    };
  };

// The callback refs joinRefs made, by the pair of refs they attach a node to.
// Both levels are weak, so an entry dies with either ref.
const joinedRefs = new WeakMap();

/**
 * Attach a node to two refs, as an element two components render as one is.
 *
 * The callback ref stays the same for as long as the refs do, so a render
 * neither detaches the node nor sets a ref to null for a moment. A ref that is
 * absent, as React allows, leaves the other one as it is.
 * @param {object | Function | null | undefined} first The first ref to attach the node to.
 * @param {object | Function | null | undefined} second The second ref.
 * @returns {any} The callback ref, or the one ref when the other is absent.
 */
export const joinRefs = (first, second) => {
  if (first == null) {
    return second;
  }
  if (second == null) {
    return first;
  }
  let bySecond = joinedRefs.get(first);
  if (bySecond === undefined) {
    bySecond = new WeakMap();
    joinedRefs.set(first, bySecond);
  }
  let joined = bySecond.get(second);
  if (joined === undefined) {
    joined = mergeRefs(first, second);
    bySecond.set(second, joined);
  }
  return joined;
};
