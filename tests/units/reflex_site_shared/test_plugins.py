"""Tests for shared site compiler plugins."""

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from reflex_site_shared import plugins
from reflex_site_shared.docs import DocsSiteConfig
from reflex_site_shared.plugins import (
    DocsMarkdownPlugin,
    PaintFirstPlugin,
    RadixBreakpointsPlugin,
    SharedSiteStylesPlugin,
)

_needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Requires Node")


def _run_node(code: str, *args: str) -> str:
    """Run an ES module snippet.

    Args:
        code: The module source.
        args: Command line arguments of the snippet.

    Returns:
        What the snippet printed.
    """
    return subprocess.run(
        ["node", "--input-type=module", "-e", code, *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_shared_site_styles_plugin_includes_fontsource_css_by_default():
    """Import Fontsource declarations alongside the shared global CSS."""
    plugin = SharedSiteStylesPlugin()

    assert plugin.get_stylesheet_paths() == (
        "./reflex-site-shared/custom-colors.css",
        "./reflex-site-shared/tailwind-theme.css",
        "./reflex-site-shared/fonts.css",
    )


def test_shared_site_styles_plugin_can_preserve_consumer_fonts():
    """Omit Fontsource for an existing site that owns its font assets."""
    plugin = SharedSiteStylesPlugin(include_fonts=False)

    assert plugin.get_stylesheet_paths() == (
        "./reflex-site-shared/custom-colors.css",
        "./reflex-site-shared/tailwind-theme.css",
    )


def test_shared_site_styles_plugin_emits_package_css():
    """Emit every imported local stylesheet into the generated styles tree."""
    assets = SharedSiteStylesPlugin().get_static_assets()

    assert [path for path, _content in assets] == [
        Path("styles/reflex-site-shared/custom-colors.css"),
        Path("styles/reflex-site-shared/tailwind-theme.css"),
        Path("styles/reflex-site-shared/fonts.css"),
        Path("public/components/AlgoliaSearch.tsx"),
        Path("public/components/DeferredDemo.jsx"),
        Path("public/components/GradientButton.tsx"),
        Path("public/icons/search.svg"),
        Path("public/components/marketing-date.jsx"),
        Path("public/homepage/lib/use-isomorphic-layout-effect.ts"),
    ]
    assert all(content.strip() for _path, content in assets)
    assert "ph-conversations-widget" in assets[1][1]
    assert "export function AlgoliaSearch" in assets[3][1]
    assert "export function DeferredDemo" in assets[4][1]
    assert "export function GradientButton" in assets[5][1]
    assert "<svg" in assets[6][1]
    assert Path("public/favicon.svg") not in dict(assets)


def test_docs_markdown_plugin_emits_route_equivalents(tmp_path: Path, monkeypatch):
    """Emit Markdown at direct and trailing-slash URL variants."""
    (tmp_path / "index.md").write_text("# Home\n", encoding="utf-8")
    (tmp_path / "guides").mkdir()
    (tmp_path / "guides" / "first_steps.md").write_text(
        "# First steps\n", encoding="utf-8"
    )
    (tmp_path / "private.md").write_text("# Private\n", encoding="utf-8")
    demo = "# Tested\n\n```python demo\nrx.text('Hi')\n```\n\n"
    (tmp_path / "tested.md").write_text(
        demo + "```python test\ndef test_hi(demo):\n    pass\n```\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "reflex_site_shared.plugins.get_config",
        lambda: SimpleNamespace(frontend_path="/docs/product"),
    )

    assets = DocsMarkdownPlugin(
        docs=DocsSiteConfig(content_dir=tmp_path, exclude=("private.md",))
    ).get_static_assets()

    # A doc's `python test` blocks are not published.
    assert assets == (
        (Path("public/docs/product/index.md"), "# Home\n"),
        (Path("public/docs/product/.md"), "# Home\n"),
        (
            Path("public/docs/product/guides/first-steps.md"),
            "# First steps\n",
        ),
        (
            Path("public/docs/product/guides/first-steps/.md"),
            "# First steps\n",
        ),
        (Path("public/docs/product/tested.md"), demo),
        (Path("public/docs/product/tested/.md"), demo),
    )


def test_docs_markdown_plugin_stages_assets_for_production_relocation(
    tmp_path: Path, monkeypatch
):
    """Preserve nested Markdown when the build moves route directories."""
    content_dir = tmp_path / "content"
    content_dir.mkdir()
    (content_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")
    static_dir = tmp_path / "static"
    prefixed_root = static_dir / "docs" / "product"
    (prefixed_root / "guide").mkdir(parents=True)
    (prefixed_root / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (prefixed_root / "guide" / ".md").write_text("# Guide\n", encoding="utf-8")
    (prefixed_root / "guide.html").write_text("<main>Guide</main>", encoding="utf-8")
    monkeypatch.setattr(
        "reflex_site_shared.plugins.get_config",
        lambda: SimpleNamespace(frontend_path="/docs/product"),
    )

    DocsMarkdownPlugin(docs=DocsSiteConfig(content_dir=content_dir)).post_build(
        static_dir=static_dir
    )

    assert (static_dir / "guide.md").read_text(encoding="utf-8") == "# Guide\n"
    assert (static_dir / "guide" / ".md").read_text(encoding="utf-8") == "# Guide\n"
    assert not (static_dir / "guide.html").exists()


def test_compact_marketing_buttons_use_navigation_spacing():
    """Keep compact navigation actions at the marketing control size."""
    assets = dict(SharedSiteStylesPlugin().get_static_assets())
    button = assets[Path("public/components/GradientButton.tsx")]
    assert 'sm: "px-4 h-9 rounded-control gap-2 text-sm leading-none"' in button


def test_docs_code_uses_github_syntax_themes():
    """Code components select the light and dark GitHub syntax palettes."""
    from reflex_site_shared.components.blocks.code import doccmdoutput

    rendered = str(doccmdoutput("echo hello", "hello"))
    assert "github-light-high-contrast" in rendered
    assert "github-dark-high-contrast" in rendered
    assets = dict(SharedSiteStylesPlugin().get_static_assets())
    theme = assets[Path("styles/reflex-site-shared/tailwind-theme.css")]
    assert ".counter-code-block .token.keyword" not in theme
    assert "filter: grayscale(1)" not in theme


def test_unused_modules_leave_the_tailwind_scan():
    """Name each unused module by its path from the root stylesheet."""
    plugin = SharedSiteStylesPlugin(
        include_fonts=False, unused_modules=("site.views.header", "site.old")
    )

    assert plugin.get_stylesheet_paths() == (
        "./reflex-site-shared/custom-colors.css",
        "./reflex-site-shared/tailwind-theme.css",
        "./reflex-site-shared/unused-sources.css",
    )
    assert dict(plugin.get_static_assets())[
        Path("styles/reflex-site-shared/unused-sources.css")
    ] == (
        '@source not "../app_components/site/views/header.jsx";\n'
        '@source not "../app_components/site/old.jsx";\n'
    )


_PRELOAD = '<link rel="{}" href="/assets/a.js"/>'
_ENTRY = 'import "/assets/manifest-1.js";\nimport("/assets/entry.client-1.js");'


def test_paint_first_holds_the_modules_of_each_page(tmp_path: Path):
    """Hold the preloads and the entry, and leave a page without them alone."""
    code = "&lt;link rel=&quot;modulepreload&quot;"
    tail = f"<p>{code}</p><script>window.a = 1</script>"
    (tmp_path / "guide").mkdir()
    (tmp_path / "guide" / "index.html").write_text(
        f'{_PRELOAD.format("modulepreload")}<script type="module" async="">'
        f"{_ENTRY}</script>{tail}",
        encoding="utf-8",
    )
    plain = _PRELOAD.format("modulepreload") + tail
    (tmp_path / "plain.html").write_text(plain, encoding="utf-8")
    # The fallback is blank until its modules run, so it must not wait for a paint.
    # React Router renames it to index.html when the site is below a path.
    fallback = (
        '<script>window.__reactRouterContext = {"ssr":false,"isSpaMode":true};'
        f'</script><script type="module" async="">{_ENTRY}</script>'
    )
    fallbacks = [tmp_path / name for name in ("__spa-fallback.html", "index.html")]
    for path in fallbacks:
        path.write_text(fallback, encoding="utf-8")

    PaintFirstPlugin().post_build(static_dir=tmp_path)

    assert (tmp_path / "guide" / "index.html").read_text(encoding="utf-8") == (
        f'{_PRELOAD.format("x-modulepreload")}<script type="x-module" async="">'
        f"{_ENTRY}</script>{plugins._START_AFTER_PAINT}{tail}"
    )
    assert (tmp_path / "plain.html").read_text(encoding="utf-8") == plain
    assert [path.read_text(encoding="utf-8") for path in fallbacks] == [fallback] * 2


@_needs_node
@pytest.mark.parametrize(
    ("setup", "expected"),
    [
        ("", [["x-modulepreload", 0], ["modulepreload", 1], ["modulepreload", 1]]),
        (
            "document.visibilityState = 'hidden';",
            [["modulepreload", 1], ["modulepreload", 1], ["modulepreload", 1]],
        ),
        (
            "PerformanceObserver.supportedEntryTypes = [];",
            [["modulepreload", 1], ["modulepreload", 1], ["modulepreload", 1]],
        ),
        (
            "paints = false;",
            [["x-modulepreload", 0], ["x-modulepreload", 0], ["modulepreload", 1]],
        ),
    ],
)
def test_paint_first_starts_the_modules_once(setup: str, expected: list):
    """Start at the first paint, or right away or by the timer without one."""
    script = plugins._START_AFTER_PAINT.removeprefix("<script>").removesuffix(
        "</script>"
    )
    output = _run_node(
        """
const link = { rel: "x-modulepreload" };
const started = [];
let paints = true, removed = 0, report, timer;
const held = { textContent: "entry", replaceWith: (entry) => started.push(entry) };
const document = {
  visibilityState: "visible",
  addEventListener() {},
  currentScript: { remove: () => removed++ },
  querySelectorAll: () => [link],
  querySelector: () => held,
  createElement: () => ({}),
};
class PerformanceObserver {
  static supportedEntryTypes = ["paint"];
  constructor(callback) { report = callback; }
  observe() {}
  disconnect() {}
}
const window = { PerformanceObserver };
const setTimeout = (callback) => { timer = callback; };
"""
        + setup
        + "\neval(process.argv[1]);\n"
        + """
const states = [[link.rel, started.length]];
const list = { getEntriesByName: () => (paints ? [{}] : []) };
report?.(list, { disconnect() {} });
states.push([link.rel, started.length]);
timer?.();
states.push([link.rel, started.length]);
console.log(JSON.stringify([states, removed, started[0]]));
""",
        script,
    )

    assert json.loads(output) == [
        expected,
        1,
        {"type": "module", "async": True, "textContent": "entry"},
    ]


@_needs_node
@pytest.mark.parametrize(
    ("then", "expected"),
    [
        ("menu.__reactProps$1 = {}; tick();", ["click menu"]),
        # A button in raw HTML never gets props of its own.
        ("wrapper.__reactProps$1 = {}; tick();", ["click menu"]),
        # React handles a newer press, so the held one is dropped.
        ("tap(menu);", []),
        # The app never loads, however rarely the browser runs the timer.
        ("now = 30001; tick();", []),
    ],
)
def test_paint_first_repeats_an_early_press_once_the_app_is_ready(
    then: str, expected: list[str]
):
    """Hold the last early press of a button until React is ready to handle it."""
    script = plugins._START_AFTER_PAINT.removeprefix("<script>").removesuffix(
        "</script>"
    )
    output = _run_node(
        """
const log = [];
let press, tick, listening = true, now = 0;
const performance = { now: () => now };
const document = {
  visibilityState: "visible",
  currentScript: { remove() {} },
  addEventListener: (type, listener) => { press = listener; },
  removeEventListener: () => { listening = false; },
  querySelectorAll: () => [],
};
class PerformanceObserver {
  static supportedEntryTypes = ["paint"];
  observe() {}
}
const window = { PerformanceObserver };
const setTimeout = () => {};
const setInterval = (callback) => { tick = callback; return 1; };
const clearInterval = () => { tick = undefined; };
const control = (tagName, name) => ({
  tagName,
  isConnected: true,
  closest() { return this; },
  click: () => log.push(`click ${name}`),
});
const tap = (target) =>
  press({
    target,
    preventDefault: () => log.push(`keep ${target.tagName}`),
    stopImmediatePropagation: () => log.push("hold"),
  });
eval(process.argv[1]);
const search = control("BUTTON", "search"), menu = control("BUTTON", "menu");
const wrapper = { parentElement: null };
menu.parentElement = wrapper;
tap(control("A", "link"));
tap(control("SUMMARY", "row"));
tap(search);
tap(menu);
tick();
document.__reactContainer$1 = {};
search.__reactProps$1 = {};
tick();
tap({ closest: () => null });
eval(process.argv[2]);
console.log(JSON.stringify([log, tick === undefined, listening]));
""",
        script,
        then,
    )

    assert json.loads(output) == [
        ["keep BUTTON", "hold", "keep BUTTON", "hold", *expected],
        True,
        False,
    ]


def test_radix_breakpoints_plugin_runs_after_tailwind():
    """Add the pruning once, and refuse a configuration without Tailwind."""
    tasks = []
    plugin = RadixBreakpointsPlugin()
    plugin.pre_compile(add_modify_task=lambda *task: tasks.append(task))
    [(path, modify)] = tasks
    config = 'export default {\n  plugins: {\n  "@tailwindcss/postcss": {},\n  },\n};'
    pruned = (
        'export default {\n  plugins: {\n  "@tailwindcss/postcss": {},\n'
        '  "./prune-radix-breakpoints.js": {},\n  },\n};'
    )

    assert path == "postcss.config.js"
    assert modify(config) == pruned
    assert modify(pruned) == pruned
    with pytest.raises(
        ValueError, match=r"^List RadixBreakpointsPlugin after the Tailwind plugin$"
    ):
        modify("export default { plugins: {} };")
    [(asset, _source)] = plugin.get_static_assets()
    assert asset == Path("prune-radix-breakpoints.js")


@_needs_node
def test_radix_breakpoints_keep_what_the_app_uses():
    """Keep used values, and a whole breakpoint when a value is not a class."""
    module = plugins._SOURCE_DIR / plugins._PRUNE_BREAKPOINTS
    output = _run_node(
        r"""
const { responsiveValues, pruneBreakpoints } = await import(process.argv[1]);
const values = responsiveValues([
  'jsx(Grid,{columns:({ ["initial"] : "1", ["sm"] : "2" }),className:"xs:flex lg:flex"})',
  "jsx(Grid,{gap:{ md: size, xl: '10px' }})",
  // A memo receives breakpoints from a page that imports nothing from Radix.
  'jsx(Memo,{width:({ ["lg"] : "auto" })})',
]);
const rule = (selector, parent) => ({
  selector,
  nodes: [{ value: /-(w|m)$/.test(selector) ? `var(--size-${selector.slice(1, 3)})` : "0" }],
  get selectors() { return this.selector.split(", "); },
  set selectors(items) { this.selector = items.join(", "); },
  parent,
  remove() { parent.nodes.splice(parent.nodes.indexOf(this), 1); },
});
const root = { type: "root", nodes: [] };
const media = (...selectors) => {
  const node = { type: "atrule", parent: root, nodes: [] };
  node.nodes.push(...selectors.map((item) => rule(item, node)));
  node.remove = () => root.nodes.splice(root.nodes.indexOf(node), 1);
  root.nodes.push(node);
};
media(".xs\\:rt-r-m-2");
media(".sm\\:rt-r-m-2", ".sm\\:rt-r-m-3", ".sm\\:-rt-r-m-3, .sm\\:-rt-r-m-2", ".rt-Grid");
media(".md\\:rt-r-m-9");
media(".lg\\:rt-r-m-3", ".lg\\:rt-r-mt-auto", ".lg\\:rt-r-w");
media(".xs\\:rt-r-w");
media(".xl\\:rt-r-w");
// A margin is set by the first rule and applied by the second one.
media(".lg\\:rt-r-m", ".lg\\:rt-r-m, .lg\\:rt-r-m-1");
root.walkRules = (visit) =>
  root.nodes.flatMap((node) => node.nodes).forEach((node) => visit(node));
pruneBreakpoints(root, values);
console.log(JSON.stringify([
  [...values].map(([name, used]) => [name, [...used]]),
  root.nodes.map((node) => node.nodes.map((item) => item.selector)),
]));
""",
        module.as_uri(),
    )

    assert json.loads(output) == [
        [["sm", ["2"]], ["md", [None]], ["xl", ["10px"]], ["lg", ["auto"]]],
        [
            [".sm\\:rt-r-m-2", ".sm\\:-rt-r-m-2", ".rt-Grid"],
            [".md\\:rt-r-m-9"],
            [".lg\\:rt-r-mt-auto", ".lg\\:rt-r-w"],
            [".xl\\:rt-r-w"],
            [".lg\\:rt-r-m", ".lg\\:rt-r-m"],
        ],
    ]


@_needs_node
def test_assets_are_scanned_when_a_wrapper_imports_radix():
    """Breakpoints can pass through local components on their way to Radix."""
    module = plugins._SOURCE_DIR / plugins._PRUNE_BREAKPOINTS
    output = _run_node(
        """
const { radixSources } = await import(process.argv[1]);
console.log(JSON.stringify(radixSources([
  ["public/Page.jsx", 'import { Card } from "./Card";'],
  ["public/Card.jsx", 'import { Layout } from "$/public/layout";'],
  ["public/layout/index.jsx", 'import { Box } from "@radix-ui/themes";'],
  ["public/Lazy.jsx", 'const Card = lazy(() => import("./Card.jsx"));'],
  ["public/Button.tsx", 'const sizes = { sm: "px-4" };'],
])));
""",
        module.as_uri(),
    )
    assert json.loads(output) == [
        'import { Box } from "@radix-ui/themes";',
        'import { Layout } from "$/public/layout";',
        'import { Card } from "./Card";',
        'const Card = lazy(() => import("./Card.jsx"));',
    ]
