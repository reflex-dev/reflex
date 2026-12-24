import {
  Children,
  createElement,
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

// Rows rendered before the page is measured, on the server included.
const INITIAL_ROWS = 30;

/**
 * Get the rows of a table body.
 * @param {any} children The children of the body.
 * @returns {any[]} One element per row.
 */
const rowsOf = (children) =>
  // The rows of a single loop have keys and are taken as they are: toArray
  // copies every element, and React could not skip the unchanged ones.
  Array.isArray(children) && children.every((child) => child?.key != null)
    ? children
    : Children.toArray(children);

/**
 * The heights of the rows, assumed equal until measured otherwise.
 */
class RowHeights {
  /** @param {number} estimate The height of a row not measured yet. */
  constructor(estimate) {
    this.estimate = estimate;
    /** @type {any[]} */
    this.rows = [];
    // The heights that differ from the estimate, by row key.
    /** @type {Map<any, number>} */
    this.exceptions = new Map();
    /** @type {Float64Array | null} */
    this.offsets = null;
  }

  /** @param {any[]} rows The current rows. */
  setRows(rows) {
    if (rows !== this.rows) {
      this.rows = rows;
      this.offsets = null;
    }
  }

  /** @param {number} index The index of a row. */
  keyOf(index) {
    return this.rows[index]?.key ?? index;
  }

  /**
   * Record the height of a row.
   * @param {number} index The index of the row.
   * @param {number} height Its height.
   */
  measure(index, height) {
    const key = this.keyOf(index);
    const known = this.exceptions.get(key) ?? this.estimate;
    // Browsers round heights to a fraction of a pixel.
    if (Math.abs(known - height) < 0.1) return;
    if (Math.abs(this.estimate - height) < 0.1) {
      this.exceptions.delete(key);
    } else {
      this.exceptions.set(key, height);
    }
    this.offsets = null;
  }

  /** @param {number} estimate The new height of rows not measured yet. */
  reset(estimate) {
    this.estimate = estimate;
    this.exceptions.clear();
    this.offsets = null;
  }

  /**
   * Get the distance from the top of the body to a row.
   * @param {number} index The index of the row, or the number of rows for the
   * height of the body.
   * @returns {number} The distance.
   */
  offsetOf(index) {
    if (this.exceptions.size === 0) {
      return index * this.estimate;
    }
    if (this.offsets === null) {
      if (this.exceptions.size > this.rows.length) {
        // Most of these rows are gone.
        const keys = new Set(this.rows.map((_, i) => this.keyOf(i)));
        for (const key of this.exceptions.keys()) {
          if (!keys.has(key)) this.exceptions.delete(key);
        }
      }
      const offsets = new Float64Array(this.rows.length + 1);
      for (let i = 0; i < this.rows.length; i++) {
        offsets[i + 1] =
          offsets[i] + (this.exceptions.get(this.keyOf(i)) ?? this.estimate);
      }
      this.offsets = offsets;
    }
    return this.offsets[index];
  }

  /**
   * Find the row at a distance from the top of the body.
   * @param {number} distance The distance.
   * @returns {number} The index of the row, the nearest one if none is there.
   */
  indexAt(distance) {
    let low = 0;
    let high = this.rows.length - 1;
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if (this.offsetOf(middle) <= distance) {
        low = middle;
      } else {
        high = middle - 1;
      }
    }
    return low;
  }
}

/**
 * Get the visible part of an element, from the top of the element.
 * @param {HTMLElement} element The element.
 * @returns {[number, number]} Where the visible part starts and ends.
 */
const visiblePart = (element) => {
  let top = 0;
  let bottom = window.innerHeight;
  for (let node = element.parentElement; node; node = node.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(node).overflowY)) {
      // The rect of the page itself moves as it scrolls.
      if (node === document.documentElement || node === document.body) break;
      const rect = node.getBoundingClientRect();
      top = Math.max(top, rect.top);
      bottom = Math.min(bottom, rect.bottom);
    }
  }
  const start = element.getBoundingClientRect().top;
  return [top - start, bottom - start];
};

/**
 * Keep the columns at their current widths.
 *
 * A table sizes its columns by the rows it holds, so they would change as rows
 * come and go. Widths are shares, for the columns to follow the table's width.
 * @param {HTMLTableElement} table The table.
 * @returns {(() => void) | undefined} Undo it, or undefined if the table has no
 * header to size, or sizes its columns by the header already.
 */
const lockColumns = (table) => {
  const cells = [...(table.tHead?.rows[0]?.cells ?? [])];
  if (cells.length === 0 || getComputedStyle(table).tableLayout === "fixed") {
    return undefined;
  }
  const widths = cells.map((cell) => cell.getBoundingClientRect().width);
  const total = widths.reduce((sum, width) => sum + width, 0);
  if (total === 0) return undefined;
  const before = cells.map((cell) => cell.style.width);
  cells.forEach((cell, i) => {
    cell.style.width = `${(widths[i] / total) * 100}%`;
  });
  table.style.tableLayout = "fixed";
  return () => {
    table.style.tableLayout = "";
    cells.forEach((cell, i) => {
      cell.style.width = before[i];
    });
  };
};

/**
 * Stand in for the rows that are not rendered on one side.
 * @param {string} key The key of the element.
 * @param {number} height The height of those rows.
 * @returns {any} A table row, or null if there are none.
 */
const spacer = (key, height) =>
  height > 0
    ? createElement(
        "tr",
        { key, "aria-hidden": true, style: { overflowAnchor: "none" } },
        createElement("td", {
          // More columns than there are count as all of them.
          colSpan: 1000,
          style: { height, padding: 0, border: 0 },
        }),
      )
    : null;

/**
 * A table body that renders only the rows in view.
 *
 * It follows any scrolling around it, of an element or of the page.
 * @param {object} props The props; others go to the `tbody`.
 * @param {any} [props.children] The rows, one `tr` each.
 * @param {string} [props.className] The class of the `tbody`.
 * @param {number} [props.rowHeight] The expected height of a row, by default
 * that of the first one.
 * @param {number} [props.overscan] How many rows to render beyond each edge of
 * the visible part.
 * @param {any} [props.ref] The ref of the `tbody`.
 * @returns {any} The table body.
 */
export default function VirtualTableBody({
  children,
  className,
  rowHeight,
  overscan = 10,
  ref,
  ...props
}) {
  const rows = useMemo(() => rowsOf(children), [children]);
  /** @type {import("react").RefObject<HTMLTableSectionElement | null>} */
  const body = useRef(null);
  /** @type {import("react").RefObject<(() => void) | undefined>} */
  const unlock = useRef(undefined);
  const estimated = useRef(false);
  const [heights] = useState(() => new RowHeights(rowHeight ?? 44));
  heights.setRows(rows);
  const [range, setRange] = useState([0, INITIAL_ROWS]);
  // Render again when the rows out of view turn out to take another height.
  const [, setTotal] = useState(0);
  const [, setResizes] = useState(0);
  // Rows may be gone since the range was set; the effect below corrects it.
  const end = Math.min(range[1], rows.length);
  const start = Math.max(0, Math.min(range[0], end - (range[1] - range[0])));

  const update = useCallback(() => {
    const element = body.current;
    // An element that is not displayed has no visible part to follow.
    if (element === null || element.offsetParent === null) return;
    const [top, bottom] = visiblePart(element);
    const count = heights.rows.length;
    setTotal(heights.offsetOf(count));
    const first = heights.indexAt(top);
    const last = Math.min(count, heights.indexAt(Math.max(top, bottom)) + 1);
    setRange((current) => {
      const slack = Math.ceil(overscan / 2);
      if (
        current[0] <= Math.max(0, first - slack) &&
        current[1] >= Math.min(count, last + slack) &&
        // Shrink a range left over from a larger visible part.
        current[1] - current[0] <= last - first + 2 * overscan + INITIAL_ROWS
      ) {
        return current;
      }
      let from = Math.max(0, first - overscan);
      // The spacer is a row too: with an odd number of rows before it, the
      // others keep the parity they have in the full table, for striped rows.
      if (from > 0 && from % 2 === 0) from -= 1;
      return [from, Math.min(count, last + overscan)];
    });
  }, [heights, overscan]);

  useLayoutEffect(() => {
    const element = body.current;
    const table = element?.closest("table");
    if (!element || !table || element.offsetParent === null) return;
    if (rows.length > 0) {
      unlock.current ??= lockColumns(table);
    }
    const rendered = [...element.rows].filter(
      (row) => !row.hasAttribute("aria-hidden"),
    );
    // An item that renders no row, or several, cannot be told apart.
    if (rendered.length === end - start) {
      const sizes = rendered.map((row) => row.getBoundingClientRect().height);
      if (!estimated.current && sizes.length > 0) {
        estimated.current = true;
        heights.reset(rowHeight ?? sizes[0]);
      }
      const before = table.tHead?.rows.length ?? 0;
      table.setAttribute("aria-rowcount", String(before + rows.length));
      rendered.forEach((row, i) => {
        heights.measure(start + i, sizes[i]);
        row.setAttribute("aria-rowindex", String(before + start + i + 1));
      });
    }
    update();
  });

  useLayoutEffect(() => {
    const table = body.current?.closest("table");
    let width = table?.offsetWidth;
    const observer = new ResizeObserver(() => {
      if (table?.offsetWidth !== width) {
        // The text of the rows wraps differently.
        width = table?.offsetWidth;
        heights.reset(heights.estimate);
      }
      // The effect above measures the rows again.
      setResizes((count) => count + 1);
    });
    if (table) observer.observe(table);
    // Scroll events do not bubble, but every one passes the document first.
    const options = { capture: true, passive: true };
    document.addEventListener("scroll", update, options);
    window.addEventListener("resize", update);
    return () => {
      observer.disconnect();
      document.removeEventListener("scroll", update, options);
      window.removeEventListener("resize", update);
      table?.removeAttribute("aria-rowcount");
      unlock.current?.();
      unlock.current = undefined;
    };
  }, [heights, update]);

  const setBody = useCallback(
    (/** @type {HTMLTableSectionElement | null} */ element) => {
      body.current = element;
      if (typeof ref === "function") return ref(element);
      if (ref) ref.current = element;
    },
    [ref],
  );

  return createElement(
    "tbody",
    {
      ...props,
      ref: setBody,
      className: className ? `rt-TableBody ${className}` : "rt-TableBody",
    },
    spacer("before", heights.offsetOf(start)),
    rows.slice(start, end),
    spacer("after", heights.offsetOf(rows.length) - heights.offsetOf(end)),
  );
}
