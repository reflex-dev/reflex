import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// A compiled page can hand breakpoints to a memo, so it needs no Radix import.
const COMPILED_DIRS = ["app", "app_components", "components", "utils"];
const ASSET_DIR = "public";
// An object key, as opposed to the prefix of a Tailwind class.
const BREAKPOINT_VALUE =
  /(?<=[{,]\s*)\[?(["']?)(xs|sm|md|lg|xl)\1\]?\s*:\s*(?:"([^"]*)"|'([^']*)'|(?=\S))/g;
const BREAKPOINT_CLASS = /\.(xs|sm|md|lg|xl)\\:(-?rt-(?:\\.|[\w-])+)/;

/**
 * Collect the values that sources give to each breakpoint of a responsive prop.
 * @param {Iterable<string>} sources The compiled modules of the app.
 * @returns {Map<string, Set<string | null>>} The values, null for a value that
 *   is only known at runtime.
 */
export function responsiveValues(sources) {
  const values = new Map();
  for (const source of sources) {
    for (const [, , name, double, single] of source.matchAll(
      BREAKPOINT_VALUE,
    )) {
      if (!values.has(name)) values.set(name, new Set());
      values.get(name).add(double ?? single ?? null);
    }
  }
  return values;
}

/**
 * Drop the responsive Radix Themes classes that no component can ask for.
 *
 * Radix ships each of its classes once more for each of five breakpoints, which
 * is a third of the stylesheet. A breakpoint keeps its classes for the values
 * the app uses, and all of them when a value is dynamic or matches no class.
 * Classes that read a custom value from a variable stay in either case, since
 * a value such as "auto" can also be the name of another prop's class.
 * @param {import("postcss").Root} root The compiled stylesheet.
 * @param {Map<string, Set<string | null>>} values The result of responsiveValues.
 */
export function pruneBreakpoints(root, values) {
  const rules = [];
  const classes = new Map();
  root.walkRules((rule) => {
    const match = BREAKPOINT_CLASS.exec(rule.selector);
    if (!match) return;
    rules.push(rule);
    if (!classes.has(match[1])) classes.set(match[1], []);
    classes.get(match[1]).push(match[2]);
  });
  const whole = new Set();
  for (const [name, used] of values) {
    for (const value of used) {
      if (
        value === null ||
        !classes.get(name)?.some((item) => item.endsWith(`-${value}`))
      )
        whole.add(name);
    }
  }
  const kept = (rule, selector) => {
    const match = BREAKPOINT_CLASS.exec(selector);
    if (!match || whole.has(match[1])) return true;
    if (
      values.has(match[1]) &&
      rule.nodes.some((node) => node.value?.includes(`-${match[1]})`))
    )
      return true;
    return [...(values.get(match[1]) ?? [])].some((value) =>
      match[2].endsWith(`-${value}`),
    );
  };
  for (const rule of rules) {
    const selectors = rule.selectors.filter((selector) => kept(rule, selector));
    if (selectors.length === rule.selectors.length) continue;
    if (selectors.length) {
      rule.selectors = selectors;
      continue;
    }
    let node = rule;
    while (node.parent?.type === "atrule" && node.parent.nodes.length === 1)
      node = node.parent;
    node.remove();
  }
}

function* readSources(dir) {
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const entry of entries) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* readSources(path);
    else if (/\.[jt]sx?$/.test(entry.name)) yield readFileSync(path, "utf8");
  }
}

export default function pruneRadixBreakpoints() {
  return {
    postcssPlugin: "prune-radix-breakpoints",
    OnceExit(root) {
      // Development compiles pages one at a time, so only a build knows them all.
      if (process.env.NODE_ENV !== "production") return;
      const compiled = COMPILED_DIRS.flatMap((dir) => [...readSources(dir)]);
      const assets = [...readSources(ASSET_DIR)].filter((source) =>
        source.includes("@radix-ui/themes"),
      );
      pruneBreakpoints(root, responsiveValues([...compiled, ...assets]));
    },
  };
}
pruneRadixBreakpoints.postcss = true;
