import { GridCellKind } from "@glideapps/glide-data-grid";

export function getDEColumn(columns, col) {
  const c = columns[col];
  c.pos = col;
  return c;
}

export function getDERow(data, row) {
  return data[row];
}

export function locateCell(row, column) {
  if (Array.isArray(row)) {
    return row[column.pos];
  } else {
    return row[column.id];
  }
}

/**
 * The text Glide draws in a cell. Glide only takes a string here: any other
 * value, such as the null of a None, makes it throw while it draws the grid.
 * @param {*} value The value of the cell.
 * @returns {string} The text, empty for a missing value.
 */
const displayText = (value) =>
  value == null
    ? ""
    : typeof value === "object"
      ? JSON.stringify(value)
      : String(value);

export function formatCell(value, column) {
  const editable = column.editable ?? true;
  switch (column.type) {
    case "int":
    case "float":
      return {
        kind: GridCellKind.Number,
        data: value,
        displayData: displayText(value),
        readonly: !editable,
        allowOverlay: editable,
      };
    case "datetime":
    // value = moment format?
    case "str":
      return {
        kind: GridCellKind.Text,
        data: value,
        displayData: displayText(value),
        readonly: !editable,
        allowOverlay: editable,
      };
    case "image": {
      const images = Array.isArray(value) ? value : value ? [value] : [];
      return {
        kind: GridCellKind.Image,
        data: images,
        allowAdd: false,
        readonly: !editable,
        allowOverlay: true,
      };
    }
    case "bool":
      return {
        kind: GridCellKind.Boolean,
        data: value,
        readonly: !editable,
      };
    case "dropdown": {
      const cellValue = value == null ? "" : String(value);
      return {
        kind: GridCellKind.Custom,
        allowOverlay: editable,
        copyData: cellValue,
        displayData: cellValue,
        readonly: !editable,
        data: {
          kind: "dropdown-cell",
          allowedValues: (column.allowedValues || []).map((v) => String(v)),
          value: cellValue,
        },
      };
    }
    default:
      console.log(
        "Warning: column.type is undefined for column.title=" + column.title,
      );
      return {
        kind: GridCellKind.Text,
        data: value,
        displayData: displayText(value),
      };
  }
}

export function formatDataEditorCells(col, row, columns, data) {
  if (row < data.length && col < columns.length) {
    const column = getDEColumn(columns, col);
    const rowData = getDERow(data, row);
    const cellData = locateCell(rowData, column);
    return formatCell(cellData, column);
  }
  return { kind: GridCellKind.Loading };
}
