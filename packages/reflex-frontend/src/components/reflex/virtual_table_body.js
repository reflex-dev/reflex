import {
  Children,
  createElement,
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  INITIAL_ROWS,
  RowHeights,
  clampRange,
  rangeInView,
  watchView,
} from "$/utils/helpers/virtual_rows";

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
  const [heights] = useState(() => new RowHeights(rowHeight));
  heights.setExpected(rowHeight);
  heights.setRows(rows);
  const [range, setRange] = useState([0, INITIAL_ROWS]);
  // Render again when the rows out of view turn out to take another height.
  const [, setTotal] = useState(0);
  const [, setResizes] = useState(0);
  // Rows may be gone since the range was set; the effect below corrects it.
  const [start, end] = clampRange(range, rows.length);

  const update = useCallback(() => {
    const element = body.current;
    // An element that is not displayed has no visible part to follow.
    if (element === null || element.offsetParent === null) return;
    setTotal(heights.offsetOf(heights.rows.length));
    setRange((current) => rangeInView(element, heights, current, overscan));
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
      heights.measure(rendered, start, table);
    }
    update();
  });

  useLayoutEffect(() => {
    const table = body.current?.closest("table");
    if (!table) return;
    // The effect above measures the rows again.
    const unwatch = watchView(table, heights, update, () =>
      setResizes((count) => count + 1),
    );
    return () => {
      unwatch();
      table.removeAttribute("aria-rowcount");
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
