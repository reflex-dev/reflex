/**
 * Which rows of a long table are in view, for rendering only those.
 *
 * Shared by the tables that do: `components/reflex/virtual_table_body.js` and
 * `components/reflex/data_table.js`.
 */

// Rows rendered before the page is measured, on the server included.
export const INITIAL_ROWS = 30;

/**
 * The heights of the rows, assumed equal until measured otherwise.
 *
 * A row is any object with a `key` that identifies it.
 */
export class RowHeights {
  /**
   * @param {number} [expected] The height of a row not measured yet, by default
   * that of the first row measured.
   */
  constructor(expected) {
    this.expected = expected;
    this.estimate = expected ?? 44;
    this.estimated = expected !== undefined;
    /** @type {any[]} */
    this.rows = [];
    // The heights that differ from the estimate, by row key.
    /** @type {Map<any, number>} */
    this.exceptions = new Map();
    /** @type {Float64Array | null} */
    this.offsets = null;
  }

  /**
   * Start over if another height is expected.
   * @param {number} [expected] The height, as for the constructor.
   */
  setExpected(expected) {
    if (expected !== this.expected) {
      this.expected = expected;
      this.estimated = expected !== undefined;
      this.reset(expected ?? this.estimate);
    }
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
   * Record the heights of the rendered rows, and number them for assistive
   * technology, which only finds these in the page.
   * @param {HTMLTableRowElement[]} elements The rendered rows, in order.
   * @param {number} start The index of the first one.
   * @param {HTMLTableElement} table Their table.
   */
  measure(elements, start, table) {
    // Read every height before writing: a write makes the next read lay out.
    const sizes = elements.map((row) => row.getBoundingClientRect().height);
    if (!this.estimated && sizes.length > 0) {
      this.estimated = true;
      this.reset(sizes[0]);
    }
    const before = table.tHead?.rows.length ?? 0;
    table.setAttribute("aria-rowcount", String(before + this.rows.length));
    elements.forEach((row, i) => {
      this.record(start + i, sizes[i]);
      row.setAttribute("aria-rowindex", String(before + start + i + 1));
    });
  }

  /**
   * Record the height of a row.
   * @param {number} index The index of the row.
   * @param {number} height Its height.
   */
  record(index, height) {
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
 * Fit a range of rows to the number of rows there are.
 * @param {number[]} range The indexes of the first row and after the last one.
 * @param {number} count The number of rows.
 * @returns {number[]} A range of the same length, if there are enough rows.
 */
export const clampRange = ([from, to], count) => {
  const end = Math.min(to, count);
  return [Math.max(0, Math.min(from, end - (to - from))), end];
};

/**
 * Choose the rows to render for the visible part of a table body.
 * @param {HTMLElement} body The table body, with room for all of its rows.
 * @param {RowHeights} heights The heights of the rows.
 * @param {number[]} current The range rendered now.
 * @param {number} overscan How many rows to render beyond each visible edge.
 * @returns {number[]} The range to render, `current` itself while it will do.
 */
export const rangeInView = (body, heights, current, overscan) => {
  const [top, bottom] = visiblePart(body);
  const count = heights.rows.length;
  const first = heights.indexAt(top);
  const last = Math.min(count, heights.indexAt(Math.max(top, bottom)) + 1);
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
  // A spacer may be a row too: with an odd number of rows before it, the
  // others keep the parity they have in the full table, for striped rows.
  if (from > 0 && from % 2 === 0) from -= 1;
  return [from, Math.min(count, last + overscan)];
};

/**
 * Follow what can change the rows in view.
 * @param {HTMLTableElement} table The table.
 * @param {RowHeights} heights The heights of its rows, forgotten when the
 * table's width changes, since text wraps differently then.
 * @param {() => void} onMove Called when something around the table scrolls, or
 * the window is resized.
 * @param {() => void} onResize Called when the table has another size.
 * @returns {() => void} Stop following.
 */
export const watchView = (table, heights, onMove, onResize) => {
  let width = table.offsetWidth;
  const observer = new ResizeObserver(() => {
    if (table.offsetWidth !== width) {
      width = table.offsetWidth;
      heights.reset(heights.estimate);
    }
    onResize();
  });
  observer.observe(table);
  // Scroll events do not bubble, but every one passes the document first.
  const options = { capture: true, passive: true };
  document.addEventListener("scroll", onMove, options);
  window.addEventListener("resize", onMove);
  return () => {
    observer.disconnect();
    document.removeEventListener("scroll", onMove, options);
    window.removeEventListener("resize", onMove);
  };
};
