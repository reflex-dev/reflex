import { useMemo } from "react";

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
 * Create a map function that keeps the elements of its last call.
 * @returns {(iterable: any, render: (item: any, index: number) => any, deps: any[], usesIndex: boolean) => any[]}
 * The map function. `deps` are the values `render` reads besides its arguments,
 * and `usesIndex` tells whether it reads the index.
 */
const createForeach = () => {
  /** @type {any[]} */
  let items = [];
  /** @type {any[]} */
  let elements = [];
  /** @type {any[] | undefined} */
  let lastDeps;
  return (iterable, render, deps, usesIndex) => {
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
};

/**
 * Get a map function that reuses the elements of unchanged items.
 *
 * React skips an element it was given before, so a change to one item of a long
 * list renders that item alone. A hot reload clears what `useMemo` holds, and
 * with it the elements the edited code replaces.
 * @returns {ReturnType<typeof createForeach>} The map function, for one list
 * rendered once by the calling component.
 */
export const useForeach = () => useMemo(createForeach, []);
