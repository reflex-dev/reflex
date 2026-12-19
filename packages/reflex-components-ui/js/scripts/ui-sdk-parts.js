// Reads the "Data Attributes" and "Styling" sections of every component page
// UI SDK ships in `@ui-sdk/react/docs/components`, into the python module rx.ui
// takes each part's `data-slot` and state attributes from, for its agent docs
// and the `slots` of its styles, and the CSS variables each component sets,
// as the `vars` of its namespace.

import { readdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

const require = createRequire(import.meta.url);

/**
 * A state attribute of a part: its name, the values it takes when it has a
 * value, and what it says.
 *
 * @typedef {[string, string[], string]} Attribute
 */

/**
 * A part of UI SDK: its `data-slot`, or null when the docs name none, and its
 * state attributes.
 *
 * @typedef {[string | null, Attribute[]]} SDKPart
 */

const HEADING = /^### (\w+)$/;
const SLOT = /^`\[data-slot="([\w-]+)"\]`$/;
const ATTRIBUTE = /^- `([\w-]+)`(?: \(([^)]*)\))?(?:: (.*))?$/;
const STATELESS = /^(.*) (?:has|have) no state attributes\.$/;

/**
 * Read the parts of one component page.
 *
 * @param {string} page The Markdown of the page.
 * @returns {Map<string, SDKPart>} Each part the page's "Data Attributes"
 *   section names, in its order.
 */
export function parseDataAttributes(page) {
  /** @type {Map<string, SDKPart>} */
  const parts = new Map();
  let inSection = false;
  /** @type {SDKPart | null} */
  let current = null;
  for (const line of page.split("\n")) {
    if (line.startsWith("## ")) {
      inSection = line === "## Data Attributes";
      current = null;
      continue;
    }
    if (!inSection) continue;
    const heading = HEADING.exec(line);
    if (heading) {
      current = [null, []];
      parts.set(heading[1], current);
      continue;
    }
    const stateless = STATELESS.exec(line);
    if (stateless && current === null) {
      for (const [, name] of stateless[1].matchAll(/`(\w+)`/g)) {
        parts.set(name, [null, []]);
      }
      continue;
    }
    if (current === null) continue;
    const slot = SLOT.exec(line);
    if (slot) {
      current[0] = slot[1];
      continue;
    }
    const attribute = ATTRIBUTE.exec(line);
    if (attribute) {
      const values = attribute[2]
        ? [...attribute[2].matchAll(/`([^`]*)`/g)].map((match) => match[1])
        : [];
      current[1].push([attribute[1], values, attribute[3] ?? ""]);
    }
  }
  return parts;
}

const VARIABLE = /^- `(--[a-z][a-z-]*)`: (.*)$/;

/**
 * Read the CSS variables a component page lists under "Styling".
 *
 * @param {string} page The Markdown of the page.
 * @returns {[string, string][]} Each variable, with its dashes, and the
 *   first sentence of what it is, without the markup of code: once, as the
 *   first part that sets it says.
 */
export function readVariables(page) {
  /** @type {Map<string, string>} */
  const variables = new Map();
  let inSection = false;
  let inPart = false;
  for (const line of page.split("\n")) {
    if (line.startsWith("## ")) {
      inSection = line === "## Styling";
      inPart = false;
    } else if (line.startsWith("### ")) {
      inPart = inSection;
    } else if (inPart) {
      const variable = VARIABLE.exec(line);
      if (variable && !variables.has(variable[1])) {
        variables.set(variable[1], firstSentence(variable[2]));
      }
    }
  }
  return [...variables];
}

/**
 * Get the first sentence of a description, without the markup of code.
 *
 * @param {string} text The description.
 * @returns {string} Its first sentence.
 */
function firstSentence(text) {
  const plain = text.replaceAll("`", "");
  const end = plain.search(/\.(\s|$)/);
  return end === -1 ? plain : plain.slice(0, end + 1);
}

/**
 * Name the class of the variables of a page, such as `HoverCardVars`.
 *
 * @param {string} name The page, named as the component in kebab case.
 * @returns {string} The class name.
 */
export function className(name) {
  return `${name
    .split("-")
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join("")}Vars`;
}

/**
 * Write an attribute of a class as ruff formats it.
 *
 * @param {string} name The attribute.
 * @param {string} value Its value, as python.
 * @returns {string} Its line, or its lines when one is too long.
 */
function attribute(name, value) {
  const line = `    ${name}: Final = ${value}\n`;
  return line.length <= 89
    ? line
    : `    ${name}: Final = (\n        ${value}\n    )\n`;
}

/**
 * Render the class of the CSS variables of a component.
 *
 * @param {string} name The page, named as the component in kebab case.
 * @param {[string, string][]} variables Each variable and what it is.
 * @returns {string} The class, after two blank lines.
 */
function variablesClass(name, variables) {
  return `

class ${className(name)}:
    """The CSS variables UI SDK sets on the parts of ${name.replaceAll("-", " ")}, as values of a style."""

${variables
  .map(
    ([variable, description]) =>
      `    # ${description}\n${attribute(variable.slice(2).replaceAll("-", "_"), `"var(${variable})"`)}`,
  )
  .join("")}`;
}

/**
 * A python string, quoted the way `ruff format` prefers: in double quotes,
 * unless single quotes need fewer escapes.
 *
 * @param {string} value The string.
 * @returns {string} The literal.
 */
export function pythonString(value) {
  const literal = JSON.stringify(value);
  const doubles = value.split('"').length - 1;
  const singles = value.split("'").length - 1;
  if (doubles <= singles) return literal;
  const body = literal
    .slice(1, -1)
    .replaceAll('\\"', '"')
    .replaceAll("'", "\\'");
  return `'${body}'`;
}

/**
 * A python literal, laid out the way `ruff format` leaves it.
 *
 * @param {unknown} value A string, null, an array (a tuple) or a Map (a dict).
 * @param {string} indent The indentation of the line the literal starts on.
 * @param {number} prefix The width of what precedes it on that line, such as
 *   the key of a dict entry.
 * @returns {string} The literal, followed on its line by a comma.
 */
export function python(value, indent = "", prefix = 0) {
  if (value === null) return "None";
  if (typeof value === "string") return pythonString(value);
  const inner = `${indent}    `;
  if (Array.isArray(value)) {
    if (value.length === 0) return "()";
    const flat = `(${value.map((item) => python(item)).join(", ")}${value.length === 1 ? "," : ""})`;
    // The line holds the indent, what precedes the literal, and a comma.
    if (!flat.includes("\n") && indent.length + prefix + flat.length + 1 <= 88)
      return flat;
    return `(\n${value.map((item) => `${inner}${python(item, inner)},\n`).join("")}${indent})`;
  }
  const map = /** @type {Map<string, unknown>} */ (value);
  if (map.size === 0) return "{}";
  return `{\n${[...map].map(([key, item]) => `${inner}${pythonString(key)}: ${python(item, inner, pythonString(key).length + 2)},\n`).join("")}${indent}}`;
}

/**
 * Render the python module of the parts of UI SDK.
 *
 * @param {string} version The version of `@ui-sdk/react` the docs are from.
 * @param {[string, string][]} pages Each component page: its name, such as
 *   `hover-card`, and its Markdown.
 * @returns {string} The module.
 */
export function renderSDKParts(version, pages) {
  /** @type {Map<string, SDKPart>} */
  const parts = new Map();
  for (const [, page] of pages) {
    for (const [name, part] of parseDataAttributes(page)) parts.set(name, part);
  }
  const sorted = new Map([...parts].sort(([a], [b]) => (a < b ? -1 : 1)));
  const classes = pages
    .map(([name, page]) => [name, readVariables(page)])
    .filter(([, variables]) => variables.length > 0)
    .map(([name, variables]) =>
      variablesClass(
        /** @type {string} */ (name),
        /** @type {[string, string][]} */ (variables),
      ),
    )
    .join("");
  return (
    '"""The data-slot and state attributes of each part of UI SDK, from its docs.\n\n' +
    "Generated by js/scripts/generate.js from the component pages of\n" +
    "@ui-sdk/react. Do not edit.\n" +
    '"""\n\n' +
    (classes ? "from typing import Final\n\n" : "") +
    `UI_SDK_DOCS_VERSION: str = ${python(version)}\n\n` +
    "# A state attribute: its name, the values it takes, and what it says.\n" +
    "Attribute = tuple[str, tuple[str, ...], str]\n\n" +
    "# Each part by its export: its data-slot, or None where the docs name\n" +
    "# none, and its state attributes.\n" +
    `SDK_PARTS: dict[str, tuple[str | None, tuple[Attribute, ...]]] = ${python(sorted)}\n` +
    classes
  );
}

/**
 * The generated module, from the `@ui-sdk/react` this package installs.
 *
 * @returns {string} The module.
 */
export function sdkParts() {
  const manifest = require.resolve("@ui-sdk/react/package.json");
  const { version } = JSON.parse(readFileSync(manifest, "utf8"));
  const directory = join(dirname(manifest), "docs", "components");
  const pages = readdirSync(directory)
    .filter((name) => name.endsWith(".md"))
    .sort()
    .map(
      (name) =>
        /** @type {[string, string]} */ ([
          name.slice(0, -3),
          readFileSync(join(directory, name), "utf8"),
        ]),
    );
  return renderSDKParts(version, pages);
}
