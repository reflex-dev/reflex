/**
 * Grid.js for React, behind `rx.data_table`.
 *
 * `gridjs-react` rebuilds the whole grid whenever its component renders: it
 * makes objects for every cell of the data again, and forgets the page and the
 * focus of the user. This one passes new data to the grid in place, makes those
 * objects when they are needed, and draws only the rows of a long table that
 * are in view.
 */
import { Cell, Grid as GridJs, Row } from "gridjs";
import { createElement, useEffect, useRef } from "react";

import {
  INITIAL_ROWS,
  RowHeights,
  clampRange,
  rangeInView,
  watchView,
} from "$/utils/helpers/virtual_rows";

// Tables that show more rows than this draw only those in view.
const MAX_DRAWN_ROWS = 500;
const OVERSCAN = 10;

// Grid.js does not export these: `ProcessorType` and `Status`.
const TRANSFORMER = 5;
const LIMIT = 8;
const LOADED = 2;
const RENDERED = 3;
const FAILED = 4;

let lastKey = 0;

/** A Grid.js cell without the random id Grid.js generates for each. */
class LazyCell {
  /**
   * @param {string} key What identifies the cell.
   * @param {any} data Its value.
   */
  constructor(key, data) {
    this.key = key;
    this.update(data);
  }

  get id() {
    return this.key;
  }

  /** @param {any} data The new value. */
  update(data) {
    // Grid.js converts an element in its own cell class.
    this.data = data instanceof HTMLElement ? new Cell(data).data : data;
    return this;
  }
}

/** A Grid.js row that makes its cells when something asks for them. */
class LazyRow {
  /**
   * @param {string} key What identifies the row.
   * @param {any} raw The row of the data, a list or an object.
   * @param {(raw: any) => any[]} read Get the values of its cells.
   */
  constructor(key, raw, read) {
    this.key = key;
    this.raw = raw;
    this.read = read;
    /** @type {LazyCell[] | null} */
    this.made = null;
    // The conversion that last used this row.
    this.pass = 0;
  }

  get id() {
    return this.key;
  }

  get cells() {
    this.made ??= this.read(this.raw).map(
      (data, i) => new LazyCell(`${this.key}-${i}`, data),
    );
    return this.made;
  }

  set cells(cells) {
    this.made = cells;
  }

  get length() {
    return this.cells.length;
  }

  /** @param {number} index The index of a cell. */
  cell(index) {
    return this.cells[index];
  }

  toArray() {
    return this.made?.map((cell) => cell.data) ?? this.read(this.raw);
  }
}
// For `instanceof`, without running the constructors of Grid.js.
Object.setPrototypeOf(LazyCell.prototype, Cell.prototype);
Object.setPrototypeOf(LazyRow.prototype, Row.prototype);

/**
 * Check for an object literal, rather than an element or a class instance.
 * @param {any} value The value.
 * @returns {boolean} Whether it is one.
 */
const isPlain = (value) =>
  value !== null &&
  typeof value === "object" &&
  Object.getPrototypeOf(value) === Object.prototype &&
  !("$$typeof" in value) &&
  !Object.hasOwn(value, "constructor");

/**
 * Compare two values by their contents.
 * @param {any} a One value.
 * @param {any} b The other.
 * @returns {boolean} Whether they are the same.
 */
const same = (a, b) => {
  if (Object.is(a, b)) return true;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, i) => same(item, b[i]));
  }
  if (!isPlain(a) || !isPlain(b)) return false;
  const keys = Object.keys(a);
  return (
    keys.length === Object.keys(b).length &&
    keys.every((key) => Object.hasOwn(b, key) && same(a[key], b[key]))
  );
};

/**
 * Copy the columns, as Grid.js writes ids and widths into them.
 * @param {any[]} columns The columns.
 * @returns {any[]} The copies.
 */
const copyColumns = (columns) =>
  columns.map((column) =>
    isPlain(column)
      ? {
          ...column,
          ...(column.columns && { columns: copyColumns(column.columns) }),
        }
      : column,
  );

/**
 * Get the columns that hold cells, rather than group others.
 * @param {any[]} columns The columns.
 * @returns {any[]} Those columns, in order.
 */
const leafColumns = (columns) =>
  columns.flatMap((column) =>
    column.columns?.length ? leafColumns(column.columns) : [column],
  );

/** The rows of the data as Grid.js rows, kept from one update to the next. */
class RowSource {
  /** @param {any[]} columns The leaf columns. */
  constructor(columns) {
    this.columns = columns;
    /** @type {LazyRow[]} */
    this.rows = [];
    /** @type {WeakMap<object, LazyRow>} */
    this.byRaw = new WeakMap();
    this.pass = 0;
    // Whether the last data had a row of the data before.
    this.kept = false;
  }

  /**
   * Check for data in a form read here; Grid.js handles the others.
   * @param {any} data The data.
   * @returns {boolean} Whether it is a list of lists or of objects.
   */
  accepts(data) {
    return (
      this.columns.length > 0 &&
      Array.isArray(data) &&
      typeof data[0] === "object" &&
      data[0] !== null
    );
  }

  /** @param {any} raw A row of the data, a list. */
  readList = (raw) => {
    // Columns with their own data take no value from the row.
    let own = 0;
    return this.columns.map(({ data }, i) => {
      if (data === undefined) return raw[i - own];
      own++;
      return typeof data === "function" ? data(raw) : data;
    });
  };

  /** @param {any} raw A row of the data, an object. */
  readObject = (raw) =>
    this.columns.map(({ data, id }) => {
      if (data === undefined) return raw[id];
      return typeof data === "function" ? data(raw) : data;
    });

  /**
   * Convert the data, reusing the rows that did not change.
   * @param {any[]} data The data.
   * @returns {LazyRow[]} One row per row of the data.
   */
  convert(data) {
    const read = Array.isArray(data[0]) ? this.readList : this.readObject;
    const before = this.rows;
    const pass = ++this.pass;
    /** @type {LazyRow[]} */
    const rows = new Array(data.length);
    this.kept = false;
    const keep = (/** @type {number} */ i, /** @type {LazyRow} */ row) => {
      row.pass = pass;
      rows[i] = row;
      this.kept = true;
    };
    // Rows that are the same object may have moved.
    for (let i = 0; i < data.length; i++) {
      const row =
        before[i]?.raw === data[i] ? before[i] : this.byRaw.get(data[i]);
      if (row && row.pass !== pass) keep(i, row);
    }
    for (let i = 0; i < data.length; i++) {
      if (rows[i]) continue;
      const old = before[i];
      const free = old && old.pass !== pass;
      if (free && same(old.raw, data[i])) {
        // Data sent whole again has equal rows in new objects.
        old.raw = data[i];
        keep(i, old);
      } else {
        // An edited row keeps its key, for its elements to be updated.
        rows[i] = new LazyRow(
          free ? old.key : `reflex-${++lastKey}`,
          data[i],
          read,
        );
        if (free) old.pass = pass;
      }
      this.byRaw.set(data[i], rows[i]);
    }
    this.rows = rows;
    return rows;
  }
}

/**
 * The rows a grid shows and which of them to draw, in the place of the result
 * that Grid.js keeps in its store.
 */
class View {
  /**
   * @param {any[]} all The rows to show, those left after searching, sorting
   * and paging.
   * @param {number[] | null} range Which of them to draw, or null for all.
   * @param {any[]} samples Rows to draw besides, for the columns to fit them.
   * @param {(view: View) => void} onDraw Called when Grid.js draws this.
   */
  constructor(all, range, samples, onDraw) {
    this.all = all;
    this.length = all.length;
    this.range = range;
    this.samples = samples;
    this.onDraw = onDraw;
    /** @type {any[] | null} */
    this.drawn = null;
  }

  /** The rows to draw. Grid.js reads them when it renders the table body. */
  get rows() {
    this.onDraw(this);
    if (this.drawn === null) {
      this.drawn = this.range ? this.all.slice(...this.range) : this.all;
      const samples = new Set(this.samples);
      for (const row of samples.size > 0 ? this.drawn : []) samples.delete(row);
      if (samples.size > 0) this.drawn = [...this.drawn, ...samples];
    }
    return this.drawn;
  }
}

/** One grid on the page. */
class DataTable {
  /**
   * @param {HTMLElement} container The empty element to render into.
   * @param {any} config The Grid.js config.
   * @param {boolean} virtual Whether to draw only the rows in view.
   */
  constructor(container, config, virtual) {
    this.container = container;
    this.config = config;
    this.virtual = virtual;
    this.heights = new RowHeights();
    // What is on the page, which is behind the store until Grid.js draws.
    /** @type {View | null} */
    this.view = null;
    this.removed = false;
    /** @type {HTMLTableElement | null} */
    this.table = null;
    /** @type {(() => void) | undefined} */
    this.unwatch = undefined;

    /** @type {any} */
    this.grid = new GridJs(this.prepare(config));
    this.connect();
    this.unsubscribe = this.grid.config.store.subscribe(
      (/** @type {any} */ { data, status }) => {
        if (!data) {
          // Loading failed, and a message is shown instead.
          this.view = null;
          this.sync();
        } else if (status === RENDERED && data.samples?.length > 0) {
          // The columns have their widths.
          this.draw(data.all, data.range);
        }
      },
    );
    this.grid.render(container);
  }

  /** @param {any} config The config to pass to Grid.js. */
  prepare(config) {
    return Array.isArray(config.columns)
      ? { ...config, columns: copyColumns(config.columns) }
      : config;
  }

  /** Take over how the current pipeline of the grid makes and returns rows. */
  connect() {
    const { pipeline, header, autoWidth } = this.grid.config;
    const columns = leafColumns(header?.columns ?? []);
    this.source = new RowSource(columns);
    // The columns Grid.js sizes by their content.
    this.sized = autoWidth
      ? columns.filter((column) => !column.width && !column.hidden)
      : [];
    this.columns = columns;
    const { source } = this;
    const [toLists, toRows] = pipeline.getStepsByType(TRANSFORMER);
    const makeLists = toLists.process.bind(toLists);
    const makeRows = toRows.process.bind(toRows);
    toLists.process = (/** @type {any} */ response) =>
      source.accepts(response.data) ? response : makeLists(response);
    toRows.process = (/** @type {any} */ response) =>
      source.accepts(response.data)
        ? { rows: this.convert(response.data), length: response.total }
        : makeRows(response);
    const process = pipeline.process.bind(pipeline);
    pipeline.process = async (/** @type {any} */ data) =>
      this.show(await process(data));
  }

  /**
   * Convert the data to rows.
   * @param {any[]} data The data.
   * @returns {any[]} The rows.
   */
  convert(data) {
    const rows = this.source.convert(data);
    if (!this.source.kept) {
      // Other data altogether: have Grid.js size the columns for it.
      for (const column of this.sized) {
        column.width = undefined;
        column.minWidth = undefined;
      }
    }
    return rows;
  }

  /**
   * Set the rows to show, those left after searching, sorting and paging.
   * @param {any} tabular The result of the pipeline.
   * @returns {any} What Grid.js should draw of it.
   */
  show({ rows }) {
    if (!this.virtual || rows.length <= MAX_DRAWN_ROWS) {
      return this.viewOf(rows, null);
    }
    const sized = this.sized.filter((column) => !column.width);
    return this.viewOf(
      rows,
      clampRange(this.view?.range ?? [0, INITIAL_ROWS], rows.length),
      sized.length > 0 ? this.longestRows(rows, sized) : [],
    );
  }

  /**
   * Make a view that tells this table when it is drawn.
   * @param {any[]} all The rows to show.
   * @param {number[] | null} range Which of them to draw, or null for all.
   * @param {any[]} [samples] Rows to draw besides.
   * @returns {View} The view.
   */
  viewOf(all, range, samples = []) {
    return new View(all, range, samples, (view) => {
      this.view = view;
      // Once the rendering that asked is done, and before the browser paints.
      queueMicrotask(() => this.sync());
    });
  }

  /**
   * Find the rows with the longest text, which decide the widths of columns.
   * @param {any[]} all The rows.
   * @param {any[]} sized The columns.
   * @returns {any[]} A row for each column.
   */
  longestRows(all, sized) {
    const columns = sized.map((column) => this.columns.indexOf(column));
    const rows = columns.map(() => all[0]);
    const lengths = columns.map(() => -1);
    for (const row of all) {
      const values = row.toArray();
      for (let i = 0; i < columns.length; i++) {
        const { length } = String(values[columns[i]] ?? "");
        if (length > lengths[i]) {
          lengths[i] = length;
          rows[i] = row;
        }
      }
    }
    return rows;
  }

  /**
   * Draw other rows, without processing the data again.
   * @param {any[]} all The rows to show.
   * @param {number[] | null} range Which of them to draw.
   */
  draw(all, range) {
    this.dispatch({ data: this.viewOf(all, range) });
  }

  /**
   * Change the state of the grid, which it draws a moment later.
   * @param {object} change The new values.
   */
  dispatch(change) {
    this.grid.config.store.dispatch((/** @type {any} */ state) => ({
      ...state,
      ...change,
    }));
  }

  /** Match the page to the drawn rows, and draw others if they are in view. */
  sync() {
    if (this.removed) return;
    const table = this.container.querySelector("table");
    if (table !== this.table) {
      this.unwatch?.();
      this.table = table;
      this.unwatch =
        table === null
          ? undefined
          : watchView(
              table,
              this.heights,
              () => this.follow(),
              () => this.sync(),
            );
    }
    if (table === null) return;
    const rows = [...(table.tBodies[0]?.rows ?? [])];
    if (!this.view?.range) {
      if (table.hasAttribute("aria-rowcount")) {
        this.container.style.removeProperty("--rows-spacer");
        table.removeAttribute("aria-rowcount");
        for (const row of rows) row.removeAttribute("aria-rowindex");
      }
      return;
    }
    const { all, range } = this.view;
    this.heights.setRows(all);
    // Before anything reads the layout: without room for the rows that are
    // gone, the browser would move the scroll position to make up for them.
    this.makeRoom(range);
    // A table that is not displayed is measured when it has a size again.
    if (table.offsetParent === null) return;
    this.heights.measure(rows.slice(0, range[1] - range[0]), range[0], table);
    this.makeRoom(range);
    this.follow();
  }

  /**
   * Keep room in the table body for the rows that are not drawn.
   * @param {number[]} range The rows that are.
   */
  makeRoom([start, end]) {
    const { heights } = this;
    const { style } = this.container;
    const above = heights.offsetOf(start);
    const below = heights.offsetOf(heights.rows.length) - heights.offsetOf(end);
    style.setProperty("--rows-spacer", "block");
    style.setProperty("--rows-above", `${above}px`);
    style.setProperty("--rows-below", `${below}px`);
  }

  /** Draw the rows in view if they are not. */
  follow() {
    const { view } = this;
    const body = this.table?.tBodies[0];
    // Wait for what Grid.js is about to draw: `sync` runs after it.
    if (!view?.range || this.grid.config.store.getState().data !== view) return;
    // The samples are drawn for a moment only, to size the columns.
    if (!body || view.samples.length > 0) return;
    if (this.table?.offsetParent === null) return;
    const range = rangeInView(body, this.heights, view.range, OVERSCAN);
    if (range !== view.range) this.draw(view.all, range);
  }

  /**
   * Bring the grid up to date with the props of the component.
   * @param {any} config The Grid.js config.
   * @param {boolean} virtual Whether to draw only the rows in view.
   */
  update(config, virtual) {
    const before = this.config;
    const changed = Object.keys({ ...before, ...config }).filter((key) =>
      key === "data"
        ? before.data !== config.data
        : !same(before[key], config[key]),
    );
    this.config = config;
    if (virtual !== this.virtual) {
      this.virtual = virtual;
      changed.push("virtual");
    }
    if (changed.length === 0) return;
    if (
      changed.length === 1 &&
      changed[0] === "data" &&
      Array.isArray(before.data) &&
      Array.isArray(config.data) &&
      // Without them the columns come from the data.
      config.columns &&
      !config.server &&
      !config.from
    ) {
      this.replaceData(config.data);
      return;
    }
    this.grid.updateConfig(this.prepare(config));
    this.connect();
    this.grid.forceRender();
  }

  /**
   * Show other data in the same columns, keeping the search, sort and page.
   * @param {any[]} data The data.
   */
  async replaceData(data) {
    const { config } = this.grid;
    const { pipeline, storage } = config;
    config.data = data;
    storage.set(data);
    pipeline.clearCache();
    let result;
    try {
      result = await pipeline.process();
    } catch {
      // The pipeline has logged it.
      this.dispatch({ data: null, status: FAILED });
      return;
    }
    // The grid was rebuilt, or removed, in the meantime.
    if (config.pipeline !== pipeline || this.removed) return;
    if (
      result.length === 0 &&
      pipeline
        .getStepsByType(LIMIT)
        .some((/** @type {any} */ step) => step.props.page > 0)
    ) {
      // The page is gone: an update from elsewhere returns to the first one.
      pipeline.emit("updated");
    }
    const resize = this.sized.some((column) => !column.width);
    // Grid.js sizes the columns of loaded data, then calls it rendered.
    this.dispatch({ data: result, status: resize ? LOADED : RENDERED });
    if (resize) {
      setTimeout(() => this.removed || this.dispatch({ status: RENDERED }));
    }
  }

  /** Remove the grid from the page. */
  destroy() {
    this.removed = true;
    this.unsubscribe();
    this.unwatch?.();
    this.grid.destroy();
  }
}

/**
 * A Grid.js table in a div that takes the class name of the component.
 * @param {object} props The props; the others are the Grid.js config.
 * @param {string} [props.className] The class of the div.
 * @param {any} [props.gridClassName] The `className` option of Grid.js.
 * @param {boolean} [props.virtual] Whether to draw only the rows in view when
 * there are many.
 * @param {any} [props.ref] The ref of the div.
 * @returns {any} The table.
 */
export function Grid({
  className,
  gridClassName,
  virtual = true,
  ref,
  ...config
}) {
  const container = useRef(null);
  /** @type {import("react").RefObject<DataTable | null>} */
  const table = useRef(null);
  /** @type {any} */
  const gridConfig = config;
  if (gridClassName !== undefined) gridConfig.className = gridClassName;

  useEffect(() => {
    // The first config is passed by the effect below, which runs after this.
    table.current?.update(gridConfig, virtual);
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: later props are passed by the effect above
  useEffect(() => {
    table.current = new DataTable(container.current, gridConfig, virtual);
    return () => {
      table.current.destroy();
      table.current = null;
    };
  }, []);

  return createElement(
    "div",
    { ref, className },
    createElement("div", { ref: container }),
  );
}
