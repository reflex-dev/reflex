import { readFileSync } from "node:fs";

import { beforeAll, describe, expect, test } from "vitest";

let formatCell;

beforeAll(async () => {
  const sourcePath = `${__WEB_ROOT__}/utils/helpers/dataeditor.js`;
  const source = readFileSync(sourcePath, "utf8");
  const glideImport =
    'import { GridCellKind } from "@glideapps/glide-data-grid";';
  expect(source).toContain(glideImport);

  const testSource = source.replace(
    glideImport,
    `const GridCellKind = ${JSON.stringify({
      Image: "image",
      Loading: "loading",
      Number: "number",
      Text: "text",
      Boolean: "boolean",
      Custom: "custom",
    })};`,
  );
  const moduleUrl = `data:text/javascript;base64,${Buffer.from(testSource).toString("base64")}`;
  ({ formatCell } = await import(moduleUrl));
});

describe("unsupported DataEditor column types", () => {
  test.each([
    [125, "125"],
    [0, "0"],
    [false, "false"],
    [true, "true"],
    ["", ""],
    ["text", "text"],
    [null, ""],
    [undefined, ""],
    [{ amount: 125 }, '{"amount":125}'],
    [[], "[]"],
    [[1, "a", null], '[1,"a",null]'],
  ])("display %j as text without replacing the raw value", (value, displayData) => {
    const cell = formatCell(value, { type: "currency" });
    expect(cell).toStrictEqual({ kind: "text", data: value, displayData });
    expect(cell.data).toBe(value);
  });
});

describe("dropdown DataEditor cells", () => {
  test.each([
    [0, "0", [0, 1], ["0", "1"]],
    [false, "false", [false, true], ["false", "true"]],
    ["", "", ["", "a"], ["", "a"]],
    ["a", "a", ["a", "b"], ["a", "b"]],
    [null, "", ["a", "b"], ["a", "b"]],
    [undefined, "", ["a", "b"], ["a", "b"]],
  ])("displays %j as %j", (value, expectedValue, allowedValues, expectedAllowedValues) => {
    const cell = formatCell(value, {
      type: "dropdown",
      allowedValues,
    });
    expect(cell).toStrictEqual({
      kind: "custom",
      allowOverlay: true,
      copyData: expectedValue,
      displayData: expectedValue,
      readonly: false,
      data: {
        kind: "dropdown-cell",
        allowedValues: expectedAllowedValues,
        value: expectedValue,
      },
    });
  });
});

describe("number, text and datetime DataEditor cells", () => {
  test.each([
    ["int", 0, "0"],
    ["int", 125, "125"],
    ["float", 1.5, "1.5"],
    ["int", null, ""],
    ["int", undefined, ""],
    ["float", null, ""],
    ["float", undefined, ""],
  ])("displays the %s %j as %j", (type, value, displayData) => {
    expect(formatCell(value, { type })).toStrictEqual({
      kind: "number",
      data: value,
      displayData,
      readonly: false,
      allowOverlay: true,
    });
  });

  test.each([
    ["str", "text", "text"],
    ["str", "", ""],
    ["str", 125, "125"],
    ["str", false, "false"],
    ["str", null, ""],
    ["str", undefined, ""],
    ["str", { amount: 125 }, '{"amount":125}'],
    ["datetime", "2026-12-27", "2026-12-27"],
    ["datetime", null, ""],
  ])("displays the %s %j as %j", (type, value, displayData) => {
    expect(formatCell(value, { type })).toStrictEqual({
      kind: "text",
      data: value,
      displayData,
      readonly: false,
      allowOverlay: true,
    });
  });
});
