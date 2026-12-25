import { useEffect, useMemo } from "react";

/**
 * Whether two items render the same.
 *
 * `Object.entries` builds a new pair for every entry on each render, so pairs
 * are compared by what they hold.
 * @param {any} a The previous item.
 * @param {any} b The current item.
 * @returns {boolean} Whether the items are interchangeable.
 */
const isSameItem = (a, b) =>
  Object.is(a, b) ||
  (Array.isArray(a) &&
    Array.isArray(b) &&
    a.length === 2 &&
    b.length === 2 &&
    Object.is(a[0], b[0]) &&
    Object.is(a[1], b[1]));

/**
 * @typedef {(iterable: any, render: (item: any, index: number) => any, deps: any[], usesIndex: boolean) => any[]} ForeachMap
 * `deps` are the values `render` reads besides its arguments, and `usesIndex`
 * tells whether it reads the index.
 */

/**
 * Create a map function that keeps the elements of its last call.
 * @returns {{map: ForeachMap, start: () => void, release: () => void}} The map
 * function, what to call before a render, and what to call after it, which lets
 * go of the elements if the render did not use the map function.
 */
const createForeach = () => {
  /** @type {any[]} */
  let items = [];
  /** @type {any[]} */
  let elements = [];
  /** @type {any[] | undefined} */
  let lastDeps;
  let used = false;
  const start = () => {
    used = false;
  };
  const release = () => {
    if (!used) {
      items = [];
      elements = [];
      lastDeps = undefined;
    }
  };
  /** @type {ForeachMap} */
  const map = (iterable, render, deps, usesIndex) => {
    used = true;
    const next = iterable ?? [];
    if (
      lastDeps === undefined ||
      deps.length !== lastDeps.length ||
      deps.some((dep, i) => !Object.is(dep, lastDeps[i]))
    ) {
      items = [];
      elements = [];
    }
    // Items after an insertion or a removal moved by the change in length.
    const shift = usesIndex ? 0 : items.length - next.length;
    const rendered = Array.prototype.map.call(next, (item, i) => {
      if (i < items.length && isSameItem(items[i], item)) {
        return elements[i];
      }
      const from = i + shift;
      if (
        shift !== 0 &&
        from >= 0 &&
        from < items.length &&
        isSameItem(items[from], item)
      ) {
        return elements[from];
      }
      return render(item, i);
    });
    // A copy, as the page may change the array in place before the next render.
    items = Array.prototype.slice.call(next);
    elements = rendered;
    lastDeps = deps;
    return rendered;
  };
  return { map, start, release };
};

/**
 * Get a map function that reuses the elements of unchanged items.
 *
 * React skips an element it was given before, so a change to one item of a long
 * list renders that item alone. A hot reload clears what `useMemo` holds, and
 * with it the elements the edited code replaces.
 * @returns {ForeachMap} The map function, for one list rendered once by the
 * calling component.
 */
export const useForeach = () => {
  const { map, start, release } = useMemo(createForeach, []);
  start();
  // A list behind a condition may be hidden for as long as the page is open.
  useEffect(release);
  return map;
};
