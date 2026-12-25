"""Compiler plugins for sites built with ``reflex-site-shared``."""

from __future__ import annotations

import dataclasses
import re
import shutil
from pathlib import Path
from typing import Any

from reflex_base.config import get_config
from reflex_base.plugins import Plugin

from reflex.constants import Dirs
from reflex_site_shared.docs import DocsPage, DocsSiteConfig, discover_docs
from reflex_site_shared.docs.markdown import strip_doc_tests

_SOURCE_DIR = Path(__file__).parent / "styles" / "assets"
_OUTPUT_DIR = Path("styles") / "reflex-site-shared"
_BASE_STYLESHEETS = ("custom-colors.css", "tailwind-theme.css")
_FONT_STYLESHEET = "fonts.css"
_UNUSED_SOURCES = "unused-sources.css"
_PRUNE_BREAKPOINTS = "prune-radix-breakpoints.js"
# Favicons are supplied by each consuming app to preserve its branding.
_PUBLIC_ASSETS = (
    "components/AlgoliaSearch.tsx",
    "components/DeferredDemo.jsx",
    "components/GradientButton.tsx",
    "icons/search.svg",
    "components/marketing-date.jsx",
    "homepage/lib/use-isomorphic-layout-effect.ts",
)

_MODULE_PRELOAD = '<link rel="modulepreload"'
_HELD_PRELOAD = '<link rel="x-modulepreload"'
_ENTRY_SCRIPT = re.compile(
    r'<script type="module" async="">(?=import "[^"]+/manifest-)'
)
_HELD_ENTRY = '<script type="x-module" async="">'
# Restores the page exactly as the framework rendered it, itself included, before
# React hydrates it. The timer covers a page that never reports its first paint.
# A button does nothing until React has its props, so an early press of one is held
# from the page, and the last one is made then. React takes an element after its
# children, so a button below one that it has is ready too, such as one in raw HTML.
# Once React has the document, it handles presses by itself, so a newer one replaces
# the held one. After 30 seconds the app is taken to have failed, and nothing is held.
_START_AFTER_PAINT = """<script>(() => {
  document.currentScript.remove();
  const owned = (node, key) => Object.keys(node).some((name) => name.startsWith(key));
  let pressed, timer;
  const release = () => {
    clearInterval(timer);
    document.removeEventListener("click", press, true);
  };
  const press = (event) => {
    const control = event.target.closest("a, button, input, label, select, summary, textarea");
    if (control && owned(document, "__reactContainer$")) return release();
    if (control?.tagName !== "BUTTON") return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!pressed) {
      const deadline = performance.now() + 30000;
      timer = setInterval(() => {
        if (performance.now() > deadline) return release();
        let node = pressed;
        while (node && !owned(node, "__reactProps$")) node = node.parentElement;
        if (pressed.isConnected && !node) return;
        release();
        pressed.click();
      }, 50);
    }
    pressed = control;
  };
  document.addEventListener("click", press, true);
  let started = false;
  const start = () => {
    if (started) return;
    started = true;
    for (const link of document.querySelectorAll('link[rel="x-modulepreload"]')) link.rel = "modulepreload";
    const held = document.querySelector('script[type="x-module"]');
    const entry = document.createElement("script");
    entry.type = "module";
    entry.async = true;
    entry.textContent = held.textContent;
    held.replaceWith(entry);
  };
  const reportsPaint = window.PerformanceObserver?.supportedEntryTypes?.includes("paint");
  if (document.visibilityState !== "visible" || !reportsPaint) return start();
  new PerformanceObserver((list, observer) => {
    if (!list.getEntriesByName("first-contentful-paint").length) return;
    observer.disconnect();
    start();
  }).observe({ type: "paint", buffered: true });
  setTimeout(start, 2000);
})();</script>"""


# React Router's own note in the page that serves unmatched routes.
_SPA_FALLBACK_MARKER = '"isSpaMode":true'


def _start_after_paint(html: str) -> str:
    """Hold the app's modules of one prerendered page until its first paint.

    Args:
        html: The page as the frontend build wrote it.

    Returns:
        The page with its modules held, or the page as it was when it has no
        module entry to hold.
    """
    html, held = _ENTRY_SCRIPT.subn(_HELD_ENTRY, html, count=1)
    if not held:
        return html
    entry_end = html.index("</script>", html.index(_HELD_ENTRY)) + len("</script>")
    return (
        html[:entry_end].replace(_MODULE_PRELOAD, _HELD_PRELOAD)
        + _START_AFTER_PAINT
        + html[entry_end:]
    )


def _markdown_asset_path(page: DocsPage) -> Path:
    """Return the public Markdown path corresponding to a docs route.

    Args:
        page: Discovered documentation page.

    Returns:
        The route-relative Markdown asset path.
    """
    route = page.route.strip("/")
    if page.relative_path.stem.lower() == "index":
        return Path(route) / "index.md" if route else Path("index.md")
    return Path(f"{route}.md")


def _trailing_slash_markdown_path(page: DocsPage) -> Path:
    """Return the asset path serving a route's trailing-slash Markdown URL.

    Args:
        page: Discovered documentation page.

    Returns:
        The route-relative ``.md`` alias path.
    """
    route = page.route.strip("/")
    return Path(route) / ".md" if route else Path(".md")


@dataclasses.dataclass(frozen=True, slots=True)
class DocsMarkdownPlugin(Plugin):
    """Publish discovered documentation pages as Markdown assets.

    The generated files mirror the official Reflex docs behavior: ``page.md``
    and ``page/.md`` contain the same source Markdown, without its
    ``python test`` blocks. An index page is also available as ``index.md``.

    Args:
        docs: Content discovery configuration shared with ``register_docs``.
    """

    docs: DocsSiteConfig

    def get_static_assets(self, **context: Any) -> tuple[tuple[Path, str], ...]:
        """Emit route-level Markdown files under the configured frontend path.

        Args:
            context: Compiler plugin context.

        Returns:
            Output paths paired with their source Markdown.
        """
        root = Path(Dirs.PUBLIC)
        if frontend_path := get_config().frontend_path:
            root /= frontend_path.lstrip("/")

        assets: list[tuple[Path, str]] = []
        for page in discover_docs(self.docs):
            content = strip_doc_tests(page.source_path.read_text(encoding="utf-8"))
            assets.extend((
                (root / _markdown_asset_path(page), content),
                (root / _trailing_slash_markdown_path(page), content),
            ))
        return tuple(assets)

    def post_build(self, **context: Any) -> None:
        """Stage Markdown for the framework's frontend-path relocation.

        Args:
            context: Post-build plugin context containing ``static_dir``.
        """
        frontend_path = get_config().frontend_path.strip("/")
        if not frontend_path:
            return

        static_dir = Path(context["static_dir"])
        source_root = static_dir / frontend_path
        for page in discover_docs(self.docs):
            for asset_path in (
                _markdown_asset_path(page),
                _trailing_slash_markdown_path(page),
            ):
                destination = static_dir / asset_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_root / asset_path, destination)


@dataclasses.dataclass(frozen=True, slots=True)
class SharedSiteStylesPlugin(Plugin):
    """Inject the shared global CSS and optional Fontsource declarations.

    Args:
        include_fonts: Whether to emit the shared Fontsource declarations.
            Consumers install the referenced Fontsource packages through
            ``rx.Config.frontend_packages``. Existing sites with their own
            font CSS can disable this while retaining the shared theme CSS.
        unused_modules: Dotted names of modules whose memos the site imports
            but never renders. Tailwind then skips the classes that only they use.
    """

    include_fonts: bool = True
    unused_modules: tuple[str, ...] = ()

    def get_static_assets(self, **context: Any) -> tuple[tuple[Path, str], ...]:
        """Emit package-owned CSS into the generated web styles directory.

        Args:
            context: Compiler plugin context.

        Returns:
            Output paths paired with their CSS source.
        """
        stylesheets = (
            *_BASE_STYLESHEETS,
            *((_FONT_STYLESHEET,) if self.include_fonts else ()),
        )
        stylesheet_assets = tuple(
            (
                _OUTPUT_DIR / stylesheet,
                (_SOURCE_DIR / stylesheet).read_text(encoding="utf-8"),
            )
            for stylesheet in stylesheets
        )
        public_assets = tuple(
            (
                Path("public") / asset,
                (_SOURCE_DIR / asset).read_text(encoding="utf-8"),
            )
            for asset in _PUBLIC_ASSETS
        )
        return (*stylesheet_assets, *self._unused_sources(), *public_assets)

    def _unused_sources(self) -> tuple[tuple[Path, str], ...]:
        """Tell Tailwind which compiled modules to leave out of its scan.

        Returns:
            The stylesheet that excludes them, or nothing when there are none.
        """
        if not self.unused_modules:
            return ()
        # Vite inlines this file into the root stylesheet before Tailwind resolves
        # the paths, so they start from the styles directory.
        components = Path("..") / Dirs.APP_COMPONENTS
        rules = "".join(
            f'@source not "{components.joinpath(*module.split(".")).as_posix()}.jsx";\n'
            for module in self.unused_modules
        )
        return ((_OUTPUT_DIR / _UNUSED_SOURCES, rules),)

    def get_stylesheet_paths(self, **context: Any) -> tuple[str, ...]:
        """Return imports for Fontsource and generated shared CSS.

        Args:
            context: Compiler plugin context.

        Returns:
            Stylesheet imports in dependency order.
        """
        shared_stylesheets = (
            *_BASE_STYLESHEETS,
            *((_FONT_STYLESHEET,) if self.include_fonts else ()),
            *((_UNUSED_SOURCES,) if self.unused_modules else ()),
        )
        return tuple(f"./reflex-site-shared/{name}" for name in shared_stylesheets)


@dataclasses.dataclass(frozen=True, slots=True)
class PaintFirstPlugin(Plugin):
    """Show a prerendered page before the browser downloads its JavaScript.

    A prerendered page is readable as soon as its stylesheet arrives, but its
    modules are requested at the same time, and on a slow connection they take
    most of the bandwidth. This holds them until the first paint.
    """

    def post_build(self, **context: Any) -> None:
        """Rewrite each prerendered page of the static build, but not its fallback.

        Args:
            context: Post-build plugin context containing ``static_dir``.
        """
        for path in Path(context["static_dir"]).rglob("*.html"):
            html = path.read_text(encoding="utf-8")
            # It is blank until its modules run, so there is no paint to wait for.
            # A site below a path has it at index.html, which becomes 404.html.
            if _SPA_FALLBACK_MARKER in html:
                continue
            if (page := _start_after_paint(html)) != html:
                path.write_text(page, encoding="utf-8")


def _add_breakpoint_pruning(postcss_config: str) -> str:
    """Run the pruning after Tailwind has inlined the Radix Themes stylesheet.

    Args:
        postcss_config: The generated PostCSS configuration.

    Returns:
        The configuration with the pruning plugin after Tailwind.

    Raises:
        ValueError: If Tailwind is not configured before this plugin.
    """
    entry = f'  "./{_PRUNE_BREAKPOINTS}": {{}},\n'
    if entry in postcss_config:
        return postcss_config
    config, tailwind = re.subn(
        r'^ *"@tailwindcss/postcss": .*\n',
        lambda match: match[0] + entry,
        postcss_config,
        flags=re.MULTILINE,
    )
    if not tailwind:
        msg = "List RadixBreakpointsPlugin after the Tailwind plugin"
        raise ValueError(msg)
    return config


@dataclasses.dataclass(frozen=True, slots=True)
class RadixBreakpointsPlugin(Plugin):
    """Ship only the responsive Radix Themes classes that the app uses.

    Production builds read the compiled pages, so a responsive prop keeps
    working whether its value is literal or a ``Var``. The build does not see an
    object of breakpoints that exists only in state, or one inside an installed
    npm package. Leave this plugin out of a site that relies on either.
    """

    def get_static_assets(self, **context: Any) -> tuple[tuple[Path, str], ...]:
        """Emit the PostCSS plugin next to its configuration.

        Args:
            context: Compiler plugin context.

        Returns:
            The output path paired with the plugin source.
        """
        source = (_SOURCE_DIR / _PRUNE_BREAKPOINTS).read_text(encoding="utf-8")
        return ((Path(_PRUNE_BREAKPOINTS), source),)

    def pre_compile(self, **context: Any) -> None:
        """Register the PostCSS plugin.

        Args:
            context: Pre-compile plugin context containing ``add_modify_task``.
        """
        context["add_modify_task"](Dirs.POSTCSS_JS, _add_breakpoint_pruning)


__all__ = [
    "DocsMarkdownPlugin",
    "PaintFirstPlugin",
    "RadixBreakpointsPlugin",
    "SharedSiteStylesPlugin",
]
