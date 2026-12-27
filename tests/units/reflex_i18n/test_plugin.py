"""Tests for the I18nPlugin: config activation and catalog emission."""

import gc
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import types
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from babel.messages.catalog import Catalog
from reflex_base.components.memo import MEMOS
from reflex_base.config import get_config
from reflex_base.registry import RegistrationContext
from reflex_components_core.core.upload import Upload
from reflex_i18n import I18nPlugin, PathPrefixRouting, t
from reflex_i18n.config import (
    I18nConfig,
    get_active_i18n_config,
    set_active_i18n_config,
)
from reflex_i18n.format import _SOURCE_FMT_DATE, _SOURCE_FMT_NUMBER
from reflex_i18n.plugin import _RTL_LANGUAGES, _RUNTIME_SOURCE, _set_document_locale
from reflex_i18n.registry import clear_messages
from reflex_i18n.runtime import (
    WeekdayLength,
    clear_translations_cache,
    fallback_chain,
    format_language,
    format_weekday,
    pick_translation_locale,
    use_locale,
)
from reflex_i18n.state import _resolve_locale
from reflex_i18n.vars import _SOURCE_PICK_LOCALE

import reflex as rx
from reflex.compiler import compiler, disk_cache, page_cache
from reflex.utils import compile_daemon
from tests.compiler_project import write_input
from tests.units.reflex_i18n.helpers import logged_warnings, write_po

requires_node = pytest.mark.skipif(shutil.which("node") is None, reason="node missing")

# Stand-ins for the modules the client runtime imports. Effects run during the
# render call; state setters and navigations are recorded for the driver. A
# rendered context provider supplies its value to components rendered after it.
_RUNTIME_STUBS = {
    "react": """
export const createContext = (value) => {
  const context = { value };
  context.Provider = { context };
  return context;
};
export const createElement = (type, props, ...children) => {
  if (type?.context) {
    type.context.value = props.value;
  }
  return { type, props, children };
};
export const Fragment = "Fragment";
export const useCallback = (fn) => fn;
export const useContext = (context) => context.value;
export const useEffect = (effect) => {
  effect();
};
export const useLayoutEffect = (effect) => {
  effect();
};
export const useRef = (current) => ({ current });
export const useState = (initial) => [
  initial,
  (next) => globalThis.stateUpdates.push(next),
];
""",
    "react-router": """
export const useHref = (to) => to;
export const useLocation = () => globalThis.routerLocation;
export const useNavigate = () => (to, options) =>
  globalThis.navigations.push([to, options ?? null]);
""",
}

# Renders one runtime component with browser globals from argv, runs the
# optional action script against the module and the rendered element, and
# prints the navigations, state updates and onLocaleChange calls they made, the
# attributes and visibility set on <html> and on the embed mount element, and
# the action's return value.
_RUNTIME_DRIVER = """
import { pathToFileURL } from "node:url";
const [modulePath, component, env, action] = process.argv.slice(2);
const { pathname, languages, cookie, props, mountTarget } = JSON.parse(env);
globalThis.navigations = [];
globalThis.stateUpdates = [];
const localeChanges = [];
globalThis.routerLocation = { pathname, search: "", hash: "" };
Object.defineProperty(globalThis, "navigator", {
  value: { languages, language: languages[0] },
  configurable: true,
});
// The style is not enumerable, so the recorded attributes leave it out.
const element = () =>
  Object.defineProperty({}, "style", {
    value: {
      removeProperty(name) {
        delete this[name];
      },
    },
  });
const mountElement = element();
globalThis.document = {
  cookie,
  documentElement: element(),
  querySelector: (selector) => (selector === mountTarget ? mountElement : null),
};
// A pending timer would keep node running after the driver is done.
const setTimer = globalThis.setTimeout;
globalThis.setTimeout = (...args) => setTimer(...args).unref();
globalThis.location = { protocol: "http:" };
const mod = await import(pathToFileURL(modulePath).href);
const rendered = mod[component]({
  children: null,
  onLocaleChange: (locale) => localeChanges.push(locale),
  ...props,
});
const result = new Function("mod", "rendered", action)(mod, rendered);
const { documentElement } = globalThis.document;
process.stdout.write(
  JSON.stringify({
    navigations,
    stateUpdates,
    localeChanges,
    documentElement,
    visibility: documentElement.style.visibility ?? "",
    mountElement,
    mountVisibility: mountElement.style.visibility ?? "",
    result,
  }),
);
"""


pytestmark = pytest.mark.usefixtures("clean_registry")


def _render_runtime(
    tmp_path: Path,
    component: str,
    *,
    locales: list[str],
    default_locale: str,
    fallback_locale: str | None = None,
    url_routing: bool = False,
    default_at_root: bool = True,
    localized_paths: dict[str, dict[str, str]] | None = None,
    pathname: str = "/",
    languages: tuple[str, ...] = ("en",),
    cookie: str = "",
    props: dict[str, Any] | None = None,
    mount_target: str | None = None,
    mount_present: bool = True,
    action: str = "",
) -> dict[str, Any]:
    """Render a component of the shipped client runtime against stub modules.

    Args:
        tmp_path: Directory for the runtime, its stubs and the driver.
        component: The exported component to render.
        locales: The configured locales.
        default_locale: The configured default locale.
        fallback_locale: The configured fallback locale (default: the default
            locale).
        url_routing: Whether locales are routed through the URL.
        default_at_root: Whether the default locale is served unprefixed.
        localized_paths: The translated paths of pages, base path ->
            {locale: path}.
        pathname: The router location's path.
        languages: The browser's preferred languages.
        cookie: The page's ``document.cookie``.
        props: Extra props for the component.
        mount_target: The embed mount target selector (EmbedPlugin), if any.
        mount_present: Whether the page has an element matching the mount
            target.
        action: JS run after the render with the runtime module as ``mod``
            and the rendered element as ``rendered``.

    Returns:
        The recorded ``navigations``, ``stateUpdates``, ``localeChanges``,
        ``documentElement`` attributes and ``visibility``, the same for the
        ``mountElement``, and the action's ``result``.
    """
    config = {
        "locales": locales,
        "defaultLocale": default_locale,
        "fallbackLocale": fallback_locale or default_locale,
        "urlRouting": url_routing,
        "defaultAtRoot": default_at_root,
        "localizedPaths": localized_paths or {},
        "cookieName": "reflex_locale",
        "deployUrl": "",
    }
    index = "".join(f"export const {k} = {json.dumps(v)};\n" for k, v in config.items())
    index += (
        "export const defaultPlural = (n) => Number(n != 1);\n"
        "export const loaders = Object.fromEntries(locales.map((locale) => "
        "[locale, async () => ({ messages: new Map() })]));\n"
        "export const defaultCatalog = "
        '{ messages: new Map([["Hello", `Hello (${defaultLocale})`]]) };\n'
    )
    stubs = {
        **_RUNTIME_STUBS,
        "$/i18n/index.js": index,
        "$/env.json": f"export default {json.dumps({'MOUNT_TARGET': mount_target})};\n",
    }
    source = _RUNTIME_SOURCE.read_text(encoding="utf-8")
    for specifier, stub_source in stubs.items():
        stub = tmp_path / (specifier.replace("/", "_").replace("$", "") + ".mjs")
        stub.write_text(stub_source)
        source = source.replace(f'from "{specifier}"', f'from "./{stub.name}"')
    module = tmp_path / "i18n.mjs"
    module.write_text(source)
    driver = tmp_path / "driver.mjs"
    driver.write_text(_RUNTIME_DRIVER)
    env = json.dumps({
        "pathname": pathname,
        "languages": list(languages),
        "cookie": cookie,
        "props": props or {},
        "mountTarget": mount_target if mount_present else None,
    })
    result = subprocess.run(
        ["node", str(driver), str(module), component, env, action],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_plugin_activates_config():
    I18nPlugin(locales=["en", "de"], default_locale="en")
    # rx.t requires an active config; constructing the plugin provides it.
    var = t("Hello")
    assert 't_("Hello"' in str(var)


def test_plugin_activates_its_content_locale():
    I18nPlugin(locales=["en", "de"], default_locale="en", content_locale="de")
    config = get_active_i18n_config()
    assert config is not None
    assert config.content_locale == "de"


def test_plugin_ships_client_runtime():
    plugin = I18nPlugin(locales=["en"])
    assert dict(plugin.get_static_assets()) == {
        Path("utils/i18n.js"): _RUNTIME_SOURCE.read_text(encoding="utf-8")
    }


def test_plugin_emits_index_and_locale_modules(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')

    plugin = I18nPlugin(locales=["en", "de"], default_locale="en")
    t("Hello")

    # The default (source) locale needs no translation entry.
    assert dict(plugin._compile_catalogs()) == {
        "i18n/index.js": (
            "// Generated by Reflex. Do not edit.\n"
            'export const locales = ["en", "de"];\n'
            'export const defaultLocale = "en";\n'
            'export const fallbackLocale = "en";\n'
            'export const cookieName = "reflex_locale";\n'
            "export const urlRouting = false;\n"
            "export const defaultAtRoot = true;\n"
            'export const deployUrl = "";\n'
            "export const defaultPlural = (n) => Number((n != 1));\n"
            "export const localizedPaths = {};\n"
            "export const loaders = {\n"
            '  "en": () => import("$/i18n/en.js"),\n'
            '  "de": () => import("$/i18n/de.js"),\n'
            "};\n"
            'export * as defaultCatalog from "$/i18n/en.js";\n'
        ),
        "i18n/en.js": (
            "// Generated by Reflex. Do not edit.\n"
            "export const plural = (n) => Number(n != 1);\n"
            "export const messages = new Map([\n\n]);\n"
        ),
        "i18n/de.js": (
            "// Generated by Reflex. Do not edit.\n"
            "export const plural = (n) => Number((n != 1));\n"
            "export const messages = new Map([\n"
            '  ["Hello", "Hallo"],\n'
            "]);\n"
        ),
    }


def test_pre_compile_warns_about_messages_built_before_the_plugin(
    tmp_path: Path, monkeypatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.chdir(tmp_path)
    # e.g. a module rxconfig.py imports before it constructs the plugin.
    t("Too early")
    plugin = I18nPlugin(locales=["en", "de"], default_locale="en")
    t("In time")
    save_tasks: list[Any] = []

    plugin.pre_compile(add_save_task=save_tasks.append)  # pyright: ignore[reportCallIssue]

    assert save_tasks == [plugin._compile_catalogs]
    assert logged_warnings(caplog) == [
        (
            "1 rx.t message(s) were built before I18nPlugin was configured and "
            "always render their source text:\n"
            "  'Too early'\n"
            "Build them inside a page or component function instead."
        )
    ]


def test_plugin_missing_catalog_file_still_emits_module(
    tmp_path: Path, monkeypatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.chdir(tmp_path)
    plugin = I18nPlugin(locales=["en", "de"], default_locale="en")
    t("Hello")

    outputs = dict(plugin._compile_catalogs())
    # de.js exists but is empty (falls back to source text at runtime).
    assert outputs["i18n/de.js"] == (
        "// Generated by Reflex. Do not edit.\n"
        "export const plural = (n) => Number(n != 1);\n"
        "export const messages = new Map([\n\n]);\n"
    )
    po_path = tmp_path.resolve() / "locales" / "de.po"
    assert logged_warnings(caplog) == [
        f"No translation catalog found for locale 'de' (expected {po_path}).",
        (
            "1 translation(s) missing for locale 'de' (falling back to the default "
            "locale):\n  'Hello'"
        ),
    ]


def test_plugin_emits_default_plural_in_index(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # French source locale without a catalog: the client fallback rule comes
    # from Babel's CLDR table, not the English (n != 1) default. Only the
    # source locale is configured, so no catalog is missing.
    plugin = I18nPlugin(locales=["fr"], default_locale="fr")
    outputs = dict(plugin._compile_catalogs())
    # Babel's CLDR data spells the rule differently between releases.
    plural = Catalog(locale="fr").plural_expr
    assert outputs["i18n/index.js"] == (
        "// Generated by Reflex. Do not edit.\n"
        'export const locales = ["fr"];\n'
        'export const defaultLocale = "fr";\n'
        'export const fallbackLocale = "fr";\n'
        'export const cookieName = "reflex_locale";\n'
        "export const urlRouting = false;\n"
        "export const defaultAtRoot = true;\n"
        'export const deployUrl = "";\n'
        f"export const defaultPlural = (n) => Number({plural});\n"
        "export const localizedPaths = {};\n"
        "export const loaders = {\n"
        '  "fr": () => import("$/i18n/fr.js"),\n'
        "};\n"
        'export * as defaultCatalog from "$/i18n/fr.js";\n'
    )


@requires_node
@pytest.mark.parametrize(
    ("locales", "default_locale", "fallback_locale", "languages", "expected"),
    [
        (["en-GB", "en-us"], "en-GB", None, ("en-US",), "en-us"),
        (["pt-PT", "pt-br"], "pt-PT", None, ("pt-BR",), "pt-br"),
        (["EN", "de"], "de", None, ("en-US",), "EN"),
        (["en", "de"], "en", None, ("fr-CA", "de-AT"), "de"),
        (["en", "de"], "en", None, ("fr",), "en"),
        (["de", "en"], "de", "en", ("fr",), "en"),
        (["de", "en"], "de", "en", ("fr", "de-AT"), "de"),
    ],
)
def test_client_negotiation_matches_server(
    tmp_path: Path,
    locales: list[str],
    default_locale: str,
    fallback_locale: str | None,
    languages: tuple[str, ...],
    expected: str,
):
    """Without a chosen locale, the browser picks the server's locale."""
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=locales,
        default_locale=default_locale,
        fallback_locale=fallback_locale,
        languages=languages,
    )
    set_active_i18n_config(
        I18nConfig(locales, default_locale, fallback_locale=fallback_locale)
    )
    server = _resolve_locale("", ", ".join(languages))
    assert rendered["stateUpdates"][0] == server == expected


@requires_node
@pytest.mark.parametrize(
    ("server_locale", "url_routing", "expected"),
    [
        # Not hydrated yet: the browser's own pick stands.
        ("", False, ["en"]),
        # A locale the server resolved or a handler chose wins.
        ("de", False, ["en", "de"]),
        ("fr", False, ["en"]),
        # The URL owns the locale.
        ("de", True, []),
    ],
)
def test_provider_follows_the_server_locale(
    tmp_path: Path, server_locale: str, url_routing: bool, expected: list[str]
):
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        url_routing=url_routing,
        props={"serverLocale": server_locale},
    )
    assert rendered["stateUpdates"] == expected
    assert rendered["localeChanges"] == []


@requires_node
@pytest.mark.parametrize(
    ("url_routing", "pathname", "expected"),
    [
        # The default locale's page renders translated before any catalog
        # loaded, as its prerendered HTML does.
        (True, "/", {"locale": "de", "hello": "Hello (de)"}),
        (False, "/", {"locale": "de", "hello": "Hello (de)"}),
        # Another locale's route renders from its own static catalog.
        (True, "/en", {"locale": "en", "hello": None}),
    ],
)
def test_provider_starts_from_the_bundled_default_catalog(
    tmp_path: Path, url_routing: bool, pathname: str, expected: dict[str, Any]
):
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["de", "en"],
        default_locale="de",
        url_routing=url_routing,
        pathname=pathname,
        languages=("de",),
        action=(
            "const { locale, catalog } = rendered.props.value;"
            "return { locale, hello: catalog?.messages.get('Hello') ?? null };"
        ),
    )
    assert rendered["result"] == expected


@requires_node
@pytest.mark.parametrize(
    ("languages", "url_routing", "expected"),
    [
        # The first render shows the default locale, not the visitor's.
        (("de",), False, "hidden"),
        # The first render already is in the visitor's locale.
        (("en",), False, ""),
        # The URL's locale is rendered from the start.
        (("de",), True, ""),
    ],
)
def test_provider_hides_the_page_until_the_visitors_locale_rendered(
    tmp_path: Path, languages: tuple[str, ...], url_routing: bool, expected: str
):
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        url_routing=url_routing,
        languages=languages,
    )
    assert rendered["visibility"] == expected


@requires_node
def test_embedded_provider_leaves_the_host_page_alone(tmp_path: Path):
    """An embedded app hides and localizes its mount element, not the host's <html>."""
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        languages=("de",),
        mount_target="#widget",
    )
    assert rendered["documentElement"] == {}
    assert rendered["visibility"] == ""
    assert rendered["mountElement"] == {"lang": "en", "dir": "ltr"}
    assert rendered["mountVisibility"] == "hidden"


@requires_node
def test_embedded_provider_without_its_mount_element_leaves_the_host_page_alone(
    tmp_path: Path,
):
    """An embedded app whose mount element is gone changes nothing on the host page."""
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        languages=("de",),
        mount_target="#widget",
        mount_present=False,
    )
    assert rendered["documentElement"] == {}
    assert rendered["visibility"] == ""


@requires_node
@pytest.mark.parametrize(
    ("cookie", "visibility"),
    [
        # the cookie's locale is the default one, rendered at once
        ("reflex_locale=en", ""),
        # no usable cookie: the browser's German, held until its catalog renders
        ("reflex_locale=%", "hidden"),
    ],
)
def test_provider_takes_a_malformed_locale_cookie_as_none(
    tmp_path: Path, cookie: str, visibility: str
):
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        languages=("de",),
        cookie=cookie,
    )
    assert rendered["visibility"] == visibility


_PICK_CASES = [
    ({"de": "Hallo", "en": "Hello"}, "en"),
    ({"de": "Hallo", "en": "Hello"}, "fr"),
    ({"en": "Hello", "fr": "Bonjour"}, "it"),
    ({"de-CH": "Grüezi", "en": "Hello"}, "de-AT"),
    ({"de": "  ", "en": "Hello"}, "de"),
    ({"it": "Ciao"}, "de"),
    ({"DE": "Hallo", "en": "Hello"}, "de"),
    ({"en-GB": "Colour", "de": "Farbe"}, "en"),
    ({}, "de"),
]


@requires_node
def test_client_picks_translations_like_the_server(tmp_path: Path):
    """The runtime and the plugin-less inline picker match pick_translation_locale."""
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["de", "en", "fr"],
        default_locale="de",
        fallback_locale="en",
        action=(
            f"const cases = {json.dumps(_PICK_CASES)};"
            f"const inline = {_SOURCE_PICK_LOCALE!s};"
            "return {"
            "runtime: cases.map(([t, l]) => mod.pickTranslationLocale(t, l)),"
            "inline: cases.map(([t, l]) => inline(t, l)),"
            "chains: cases.map(([, l]) => mod.fallbackChain(l)),"
            "unset: [mod.pickTranslationLocale(cases[0][0]), inline(cases[0][0], '')]};"
        ),
    )
    set_active_i18n_config(I18nConfig(["de", "en", "fr"], "de", fallback_locale="en"))
    configured = [pick_translation_locale(t, wanted) or "" for t, wanted in _PICK_CASES]
    chains = [list(fallback_chain(wanted)) for _, wanted in _PICK_CASES]
    configured_unset = pick_translation_locale(_PICK_CASES[0][0])
    set_active_i18n_config(None)
    unconfigured = [
        pick_translation_locale(t, wanted) or "" for t, wanted in _PICK_CASES
    ]
    unconfigured_unset = pick_translation_locale(_PICK_CASES[0][0], "")
    assert rendered["result"] == {
        "runtime": configured,
        "inline": unconfigured,
        "chains": chains,
        # A missing or empty locale means the default one in the browser, as
        # outside an event on the server.
        "unset": [configured_unset, unconfigured_unset],
    }
    assert configured == ["en", "de", "en", "de-CH", "en", "it", "DE", "en-GB", ""]


@requires_node
@pytest.mark.parametrize("locale", ["de", "en"])
def test_client_names_languages_and_weekdays_like_the_server(
    tmp_path: Path, locale: str
):
    """Intl in the browser and Babel on the server agree on these names."""
    tags = ["en", "de", "fr", "it", "nl", "pt-BR", "zh-Hant", "lt"]
    lengths: list[WeekdayLength] = ["long", "short", "narrow"]
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=[locale],
        default_locale=locale,
        action=(
            "const [fmtNumber, fmtDate, fmtLanguage] = mod.useFormat();"
            f"const tags = {json.dumps(tags)};"
            f"const lengths = {json.dumps(lengths)};"
            "return {"
            "languages: tags.map((tag) => fmtLanguage(tag)),"
            "weekdays: lengths.map((weekday) => [0, 1, 2, 3, 4, 5, 6].map("
            "(day) => fmtDate(new Date(2024, 0, 1 + day), { weekday })))};"
        ),
    )
    with use_locale(locale):
        server = {
            "languages": [format_language(tag) for tag in tags],
            "weekdays": [
                [format_weekday(day, length=length) for day in range(7)]
                for length in lengths
            ],
        }
    assert rendered["result"] == server


@requires_node
def test_source_formatters_match_the_runtime(tmp_path: Path):
    """Without the plugin, values format as the runtime formats them in ``en``."""
    # A missing value or a date that does not parse formats as empty text.
    numbers = [[1234.5, {}], [0.19, {"style": "percent"}], [None, {}]]
    dates = [
        None,
        "not a date",
        0,
        "2026-07-18",
        "2026-07-18 14:30:00.123456",
        "2026-07-18T14:30:00+02:00",
        "14:30:00",
    ]
    date_options = {"timeZone": "UTC", "dateStyle": "medium", "timeStyle": "long"}
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en"],
        default_locale="en",
        action=(
            "const [fmtNumber, fmtDate] = mod.useFormat();"
            f"const sourceNumber = {_SOURCE_FMT_NUMBER!s};"
            f"const sourceDate = {_SOURCE_FMT_DATE!s};"
            f"const numbers = {json.dumps(numbers)};"
            f"const dates = {json.dumps(dates)};"
            f"const dateOptions = {json.dumps(date_options)};"
            "const format = (number, date) => ["
            "...numbers.map(([value, options]) => number(value, options)),"
            "...dates.map((value) => date(value, dateOptions))];"
            "return {"
            "runtime: format(fmtNumber, fmtDate),"
            "source: format(sourceNumber, sourceDate)};"
        ),
    )
    runtime = rendered["result"]["runtime"]
    assert len(runtime) == len(numbers) + len(dates)
    assert [runtime[2], runtime[3], runtime[4]] == ["", "", ""]
    assert rendered["result"]["source"] == runtime


@requires_node
@pytest.mark.parametrize(
    ("pathname", "expected"),
    [
        ("/pricing", {"lang": "en", "dir": "ltr"}),
        ("/ar/pricing", {"lang": "ar", "dir": "rtl"}),
        ("/AR/pricing", {"lang": "ar", "dir": "rtl"}),
    ],
)
def test_routing_wrap_sets_the_document_locale_of_every_page(
    tmp_path: Path, pathname: str, expected: dict[str, str]
):
    """Leaving a right-to-left page for an unprefixed one restores ltr.

    The routing wrap is the one piece on every routed page: ``LocaleRoute`` and
    the provider are absent from unprefixed default-locale pages of an app
    translating only server-side.
    """
    rendered = _render_runtime(
        tmp_path,
        "HreflangLinks",
        locales=["en", "ar"],
        default_locale="en",
        url_routing=True,
        pathname=pathname,
    )
    assert rendered["documentElement"] == expected


@requires_node
@pytest.mark.parametrize(
    ("locale", "direction"), [("AR", "rtl"), ("Ar-EG", "rtl"), ("EN", "ltr")]
)
def test_provider_sets_direction_case_insensitively(
    tmp_path: Path, locale: str, direction: str
):
    """Configured tags are case-insensitive, so the RTL check is too."""
    rendered = _render_runtime(
        tmp_path, "I18nProvider", locales=[locale], default_locale=locale
    )
    assert rendered["documentElement"] == {"lang": locale, "dir": direction}


@requires_node
@pytest.mark.parametrize(
    ("default_at_root", "pathname", "expected"),
    [
        (False, "/pricing", [["/en/pricing", {"replace": True}]]),
        (False, "/de/pricing", []),
        (False, "//de/pricing", []),
        (True, "/pricing", []),
    ],
)
def test_routing_wrap_redirects_unprefixed_path(
    tmp_path: Path, default_at_root: bool, pathname: str, expected: list
):
    """The redirect to a prefixed URL runs without client translation in use.

    ``HreflangLinks`` is on every page with URL routing; the provider is only
    pulled in by client translation, so it must not redirect a second time.
    """
    options: dict[str, Any] = {
        "locales": ["en", "de"],
        "default_locale": "en",
        "url_routing": True,
        "default_at_root": default_at_root,
        "pathname": pathname,
    }
    assert _render_runtime(tmp_path, "HreflangLinks", **options)["navigations"] == (
        expected
    )
    assert _render_runtime(tmp_path, "I18nProvider", **options)["navigations"] == []


@requires_node
@pytest.mark.parametrize(
    ("pathname", "locale", "expected"),
    [
        ("/pricing", "de", [["/de/pricing", None]]),
        ("/de/pricing", "en", [["/pricing", None]]),
        ("/pricing", "fr", []),
        ("/de//evil.example", "en", [["/evil.example", None]]),
        ("/DE/pricing", "en", [["/pricing", None]]),
        ("/DE/pricing", "de", [["/de/pricing", None]]),
    ],
)
def test_routing_wrap_drives_switch_locale(
    tmp_path: Path, pathname: str, locale: str, expected: list
):
    """``rx.i18n.set_locale`` navigates through the routing wrap alone.

    Regression: without client translation neither the provider nor
    ``LocaleRoute`` (absent from unprefixed default-locale pages) is mounted,
    so the switch did nothing.
    """
    rendered = _render_runtime(
        tmp_path,
        "HreflangLinks",
        locales=["en", "de"],
        default_locale="en",
        url_routing=True,
        pathname=pathname,
        action=f"mod.switchLocale({locale!r}, {{ notifyServer: false }})",
    )
    assert rendered["navigations"] == expected


@requires_node
def test_language_switcher_names_each_language_in_itself(tmp_path: Path):
    rendered = _render_runtime(
        tmp_path,
        "LanguageSwitcher",
        locales=["en", "de", "fr", "pt-BR"],
        default_locale="en",
        action=(
            "return rendered.children.map("
            "(link) => [link.props.lang, link.children[0]]);"
        ),
    )
    assert rendered["result"] == [
        ["en", "English"],
        ["de", "Deutsch"],
        ["fr", "français"],
        ["pt-BR", "português (Brasil)"],
    ]


@requires_node
@pytest.mark.parametrize(
    ("url_routing", "pathname", "expected"),
    [
        (True, "/de//evil.example", ["/evil.example", "/de/evil.example"]),
        (True, "//evil.example", ["/evil.example", "/de/evil.example"]),
        (False, "//evil.example", ["/evil.example", "/evil.example"]),
    ],
)
def test_language_switcher_links_stay_on_site(
    tmp_path: Path, url_routing: bool, pathname: str, expected: list[str]
):
    """A path with an empty leading segment yields no protocol-relative link."""
    rendered = _render_runtime(
        tmp_path,
        "LanguageSwitcher",
        locales=["en", "de"],
        default_locale="en",
        url_routing=url_routing,
        pathname=pathname,
        action="return rendered.children.map((link) => link.props.href);",
    )
    assert rendered["result"] == expected


@requires_node
@pytest.mark.parametrize(
    ("pathname", "expected"),
    [
        (
            "/en/news",
            ["/neuigkeiten", "/en/news", "/neuigkeiten", "/en/news"],
        ),
        (
            "/neuigkeiten/",
            ["/neuigkeiten", "/en/news", "/neuigkeiten", "/neuigkeiten"],
        ),
        # The German path under /en has no page of its own to translate.
        (
            "/en/neuigkeiten",
            ["/neuigkeiten", "/en/news", "/neuigkeiten", "/en/news"],
        ),
        # The router matches paths case-insensitively.
        (
            "/EN/NEWS",
            ["/neuigkeiten", "/en/news", "/neuigkeiten", "/en/news"],
        ),
        # Links to the page itself keep the path it was asked for.
        (
            "/NEUIGKEITEN",
            ["/NEUIGKEITEN", "/en/news", "/NEUIGKEITEN", "/NEUIGKEITEN"],
        ),
    ],
)
def test_client_follows_a_pages_translated_paths(
    tmp_path: Path, pathname: str, expected: list[str]
):
    """Alternates, canonical and switcher links use each locale's own path."""
    rendered = _render_runtime(
        tmp_path,
        "HreflangLinks",
        locales=["de", "en"],
        default_locale="de",
        url_routing=True,
        localized_paths={"/neuigkeiten": {"en": "/news"}},
        pathname=pathname,
        action=(
            "return [rendered.children.slice(0, -1).map((link) => link.props.href),"
            " Object.values(mod.useAlternateUrls())];"
        ),
    )
    assert rendered["result"] == [expected, expected[:2]]
    # The server names the same alternates, e.g. in the sitemap.
    plugin = I18nPlugin(
        locales=["de", "en"], default_locale="de", routing=PathPrefixRouting()
    )
    plugin._add_page_paths("/neuigkeiten", {"en": "/news"})
    assert list(plugin._alternates(pathname).values()) == expected[:3]


@requires_node
@pytest.mark.parametrize(
    ("default_locale", "localized_paths", "pathname", "expected"),
    [
        # The router decodes escapes, which a browser may send for any character.
        (
            "en",
            {"/news": {"de": "/neuigkeiten"}},
            "/de/neuigkeite%6E",
            ["/news", "/de/neuigkeiten", "/news", "/de/neuigkeiten"],
        ),
        (
            "en",
            {"/news": {"de": "/neuigkeiten"}},
            "/de/NEUIGKEITE%6E",
            ["/news", "/de/neuigkeiten", "/news", "/de/neuigkeiten"],
        ),
        (
            "de",
            {"/neuigkeiten": {"en": "/news"}},
            "/neuigkeite%6E",
            ["/neuigkeite%6E", "/en/news", "/neuigkeite%6E", "/neuigkeite%6E"],
        ),
        # An escaped slash belongs to its segment.
        (
            "en",
            {"/a/b": {"de": "/x"}},
            "/a%2Fb",
            ["/a%2Fb", "/de/a%2Fb", "/a%2Fb", "/a%2Fb"],
        ),
        # The router takes a path that does not decode as given, escapes and all.
        (
            "en",
            {"/news": {"de": "/neuigkeiten"}},
            "/de/neuigkeite%6E%",
            [
                "/neuigkeite%6E%",
                "/de/neuigkeite%6E%",
                "/neuigkeite%6E%",
                "/de/neuigkeite%6E%",
            ],
        ),
        (
            "en",
            {"/news": {"de": "/neuigkeiten"}},
            "/de/neuigkeite%6E%FF",
            [
                "/neuigkeite%6E%FF",
                "/de/neuigkeite%6E%FF",
                "/neuigkeite%6E%FF",
                "/de/neuigkeite%6E%FF",
            ],
        ),
    ],
)
def test_client_follows_encoded_translated_paths(
    tmp_path: Path,
    default_locale: str,
    localized_paths: dict[str, dict[str, str]],
    pathname: str,
    expected: list[str],
):
    """A translated path is found however the browser encodes it."""
    locales = [default_locale, "de" if default_locale == "en" else "en"]
    rendered = _render_runtime(
        tmp_path,
        "HreflangLinks",
        locales=locales,
        default_locale=default_locale,
        url_routing=True,
        localized_paths=localized_paths,
        pathname=pathname,
        action="return rendered.children.slice(0, -1).map((link) => link.props.href);",
    )
    assert rendered["result"] == expected
    plugin = I18nPlugin(
        locales=locales, default_locale=default_locale, routing=PathPrefixRouting()
    )
    for base_path, paths in localized_paths.items():
        plugin._add_page_paths(base_path, paths)
    assert list(plugin._alternates(pathname).values()) == expected[:3]


@requires_node
@pytest.mark.parametrize(
    ("url_routing", "expected"),
    [
        (True, {"en": "/help/terminal", "de": "/de/help/terminal"}),
        (False, {"en": "/de/help/terminal", "de": "/de/help/terminal"}),
    ],
)
def test_alternate_urls_name_the_current_page_in_each_locale(
    tmp_path: Path, url_routing: bool, expected: dict[str, str]
):
    """The hook behind rx.i18n.alternate_url gives the switcher's link targets."""
    rendered = _render_runtime(
        tmp_path,
        "useAlternateUrls",
        locales=["en", "de"],
        default_locale="en",
        url_routing=url_routing,
        pathname="/de/help/terminal/",
        action=(
            "return [rendered, mod.LanguageSwitcher({}).children"
            ".map((link) => link.props.href)];"
        ),
    )
    assert rendered["result"] == [expected, list(expected.values())]


@requires_node
@pytest.mark.parametrize(
    ("pathname", "expected"),
    [
        ("/de/pricing", ["/pricing", "/de/pricing", "/pricing", "/de/pricing"]),
        ("/DE/pricing", ["/pricing", "/de/pricing", "/pricing", "/de/pricing"]),
        ("//de/pricing", ["/pricing", "/de/pricing", "/pricing", "/de/pricing"]),
        ("///de", ["/", "/de", "/", "/de"]),
        # Prerendering renders a nested page at its path with a trailing slash.
        (
            "/de/help/terminal/",
            [
                "/help/terminal",
                "/de/help/terminal",
                "/help/terminal",
                "/de/help/terminal",
            ],
        ),
        (
            "/help/terminal/",
            ["/help/terminal", "/de/help/terminal", "/help/terminal", "/help/terminal"],
        ),
        ("/de/", ["/", "/de", "/", "/de"]),
        (
            "/de//evil.example",
            ["/evil.example", "/de/evil.example", "/evil.example", "/de/evil.example"],
        ),
        (
            "//evil.example",
            ["/evil.example", "/de/evil.example", "/evil.example", "/evil.example"],
        ),
    ],
)
def test_hreflang_links_match_server_routing(
    tmp_path: Path, pathname: str, expected: list[str]
):
    """The client reads a path's locale and base as ``PathPrefixRouting`` does."""
    locales = ["en", "de"]
    rendered = _render_runtime(
        tmp_path,
        "HreflangLinks",
        locales=locales,
        default_locale="en",
        url_routing=True,
        pathname=pathname,
        action="return rendered.children.slice(0, -1).map((link) => link.props.href);",
    )
    routing = PathPrefixRouting()
    alternates = I18nPlugin(
        locales=locales, default_locale="en", routing=routing
    )._alternates(pathname)
    server = [
        *alternates.values(),
        alternates[routing.locale_of(pathname, locales, "en")],
    ]
    assert rendered["result"] == server == expected


@requires_node
@pytest.mark.parametrize(
    ("action", "url_routing", "expected"),
    [
        ("mod.I18nContext.value.setLocale('de')", False, ["de"]),
        (
            (
                "mod.LanguageSwitcher({}).children"
                ".find((link) => link.props.hrefLang === 'de')"
                ".props.onClick({ preventDefault() {} })"
            ),
            False,
            ["de"],
        ),
        # rx.i18n.set_locale sends the server event itself and opts out.
        (
            "mod.switchLocale('de', { notifyServer: false }); mod.switchLocale('en')",
            False,
            ["en"],
        ),
        # The URL owns the locale: switching navigates and reports nothing.
        ("mod.I18nContext.value.setLocale('de')", True, []),
    ],
    ids=["set_locale", "switcher_click", "switch_locale_opt_out", "url_routing"],
)
def test_provider_reports_locale_switch_to_server(
    tmp_path: Path, action: str, url_routing: bool, expected: list[str]
):
    """A cookie-mode switch through the provider calls onLocaleChange once."""
    rendered = _render_runtime(
        tmp_path,
        "I18nProvider",
        locales=["en", "de"],
        default_locale="en",
        url_routing=url_routing,
        action=action,
    )
    assert rendered["localeChanges"] == expected
    if url_routing:
        assert rendered["navigations"] == [["/de", None]]
    else:
        # The client switched as well.
        assert rendered["stateUpdates"][-1] == expected[-1]


_PRERENDERED = '<!DOCTYPE html><html lang="en"><head></head><body></body></html>'
_HTML_TAG_RE = re.compile(r"<html[^>]*>")


def _html_tag(page: Path) -> str:
    """Return the ``<html>`` opening tag of a page.

    Args:
        page: The HTML file.

    Returns:
        The tag.
    """
    match = _HTML_TAG_RE.search(page.read_text(encoding="utf-8"))
    assert match is not None
    return match[0]


@pytest.mark.parametrize("frontend_path", ["", "/app"])
def test_post_build_sets_the_document_locale_of_prerendered_locale_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, frontend_path: str
):
    """Pages under a locale prefix carry its language; unprefixed ones the app's."""
    monkeypatch.setattr(get_config(), "frontend_path", frontend_path)
    pages_dir = tmp_path / frontend_path.strip("/")
    pages = [
        "index.html",
        "pricing.html",
        "pricing/index.html",
        "__spa-fallback.html",
        "de.html",
        "de/index.html",
        "de/pricing.html",
        "de/pricing/index.html",
        "ar/pricing/index.html",
    ]
    for page in pages:
        (pages_dir / page).parent.mkdir(parents=True, exist_ok=True)
        (pages_dir / page).write_text(_PRERENDERED, encoding="utf-8")

    plugin = I18nPlugin(locales=["en", "de", "ar"], routing=PathPrefixRouting())
    plugin.post_build(static_dir=tmp_path)

    unchanged = '<html lang="en">'
    german = '<html lang="de" dir="ltr">'
    arabic = '<html lang="ar" dir="rtl">'
    assert {page: _html_tag(pages_dir / page) for page in pages} == {
        "index.html": unchanged,
        "pricing.html": unchanged,
        "pricing/index.html": unchanged,
        "__spa-fallback.html": unchanged,
        "de.html": german,
        "de/index.html": german,
        "de/pricing.html": german,
        "de/pricing/index.html": german,
        "ar/pricing/index.html": arabic,
    }


def test_post_build_prefixes_the_default_locale_without_default_at_root(
    tmp_path: Path,
):
    """Without default-at-root, the default locale has a prefix of its own."""
    page = tmp_path / "en" / "index.html"
    page.parent.mkdir()
    page.write_text(_PRERENDERED.replace('lang="en"', 'lang="de"'), encoding="utf-8")

    plugin = I18nPlugin(
        locales=["en", "de"], routing=PathPrefixRouting(default_at_root=False)
    )
    plugin.post_build(static_dir=tmp_path)

    assert page.read_text(encoding="utf-8") == _PRERENDERED.replace(
        '<html lang="en">', '<html lang="en" dir="ltr">'
    )


def test_plugin_names_the_default_locale_as_document_language():
    """Pages are prerendered in the default locale, before any catalog loads."""
    assert I18nPlugin(locales=["en", "de"], default_locale="de").get_html_lang() == "de"


def test_post_build_leaves_cookie_mode_pages_alone(tmp_path: Path):
    """Cookie mode has one URL per page, so no page has a locale of its own."""
    page = tmp_path / "de" / "index.html"
    page.parent.mkdir()
    page.write_text(_PRERENDERED, encoding="utf-8")

    I18nPlugin(locales=["en", "de"]).post_build(static_dir=tmp_path)

    assert page.read_text(encoding="utf-8") == _PRERENDERED


@pytest.mark.parametrize("url_routing", [True, False], ids=["prefixed", "cookie"])
def test_post_build_gives_pages_a_right_to_left_default_locale_direction(
    tmp_path: Path, url_routing: bool
):
    """Pages in an Arabic default locale lay out right to left before hydration.

    A root whose language or direction the app set otherwise keeps it.
    """
    tags = {
        "index.html": '<html lang="ar">',
        "pricing/index.html": '<html lang="ar">',
        "en/index.html": '<html lang="ar">',
        "regional.html": '<html lang="ar-EG">',
        "own-dir.html": '<html lang="ar" dir="ltr">',
        "own-lang.html": '<html lang="en">',
    }
    for page, tag in tags.items():
        (tmp_path / page).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / page).write_text(
            _PRERENDERED.replace('<html lang="en">', tag), encoding="utf-8"
        )

    I18nPlugin(
        locales=["ar", "en"],
        default_locale="ar",
        routing=PathPrefixRouting() if url_routing else None,
    ).post_build(static_dir=tmp_path)

    right_to_left = '<html lang="ar" dir="rtl">'
    assert {page: _html_tag(tmp_path / page) for page in tags} == {
        "index.html": right_to_left,
        "pricing/index.html": right_to_left,
        "en/index.html": '<html lang="en" dir="ltr">' if url_routing else right_to_left,
        "regional.html": '<html lang="ar-EG" dir="rtl">',
        "own-dir.html": '<html lang="ar" dir="ltr">',
        "own-lang.html": '<html lang="en">',
    }


@pytest.mark.parametrize(
    ("document", "locale", "expected"),
    [
        (
            '<html lang="en" dir="ltr" class="dark"><body></body></html>',
            "ar-EG",
            '<html lang="ar-EG" dir="rtl" class="dark"><body></body></html>',
        ),
        (
            '<html data-lang="en"><body lang="en"></body></html>',
            "de",
            '<html data-lang="en" lang="de" dir="ltr"><body lang="en"></body></html>',
        ),
        ("<p>no document root</p>", "de", "<p>no document root</p>"),
    ],
    ids=["replaces", "adds", "no_root"],
)
def test_set_document_locale_rewrites_only_the_root_attributes(
    document: str, locale: str, expected: str
):
    """Other attributes and elements keep their values."""
    assert _set_document_locale(document, locale) == expected


def test_server_and_client_agree_on_right_to_left_languages():
    """The prerendered direction matches what the client applies on hydration."""
    match = re.search(
        r"const RTL_LANGUAGES = new Set\(\[(.*?)\]\);",
        _RUNTIME_SOURCE.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match is not None
    assert set(re.findall(r'"([a-z]+)"', match[1])) == _RTL_LANGUAGES


_CACHED_APP = """import reflex as rx
from reflex_i18n import gettext, t

calls = []


def index():
    calls.append("index")
    return rx.el.div(rx.el.p(t("Hello")), rx.el.p(gettext("World")))


def about():
    calls.append("about")
    return rx.el.p(t("Bye"))


app = rx.App()
app.add_page(index, route="/", title="Home")
app.add_page(about, route="/about", title="About")
"""

_CACHED_CATALOG = """msgid "Hello"
msgstr "Hallo"

msgid "Bye"
msgstr "Tschuess"

msgid "World"
msgstr "Welt"

msgid "Home"
msgstr "Start"

msgid "About"
msgstr "Ueber"
"""


@pytest.fixture
def log_rebuilds(caplog: pytest.LogCaptureFixture):
    """Show in a failure's log why a build did not reuse the cached pages.

    Args:
        caplog: The log capture.
    """
    caplog.set_level(logging.INFO, logger="reflex.compiler.rebuild")


@pytest.fixture
def freeze_garbage():
    """Keep the garbage collector away from what earlier tests left behind.

    Yields:
        None.
    """
    # Collecting a TemporaryDirectory deletes it, which a build records as a read.
    gc.freeze()
    yield
    gc.unfreeze()


def _cached_app_builder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    routing: PathPrefixRouting | None,
    catalog_packages: Sequence[str] = (),
) -> Callable[[Path], list[str]]:
    """Build the app in tmp_path as a fresh process would, compile cache on.

    Args:
        tmp_path: The project directory, with the app module and catalogs.
        monkeypatch: Isolates the config, environment and app module.
        routing: The plugin's routing.
        catalog_packages: The packages whose catalogs the app uses.

    Returns:
        A function building into a frontend directory and returning the pages
        it evaluated.
    """
    monkeypatch.chdir(tmp_path)
    configs: list[rx.Config] = []
    monkeypatch.setattr("reflex_base.config._get_config", lambda *a, **kw: configs[-1])
    monkeypatch.setattr(rx.App, "_should_compile", lambda *a, **kw: True)
    monkeypatch.setattr(rx.App, "_get_frontend_packages", lambda *a, **kw: None)
    monkeypatch.setattr(
        compile_daemon, "compiled_in_predicting_child", lambda *a, **kw: False
    )
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    source = tmp_path / "cached.py"

    def build(web: Path) -> list[str]:
        web.mkdir(exist_ok=True)
        clear_messages()
        clear_translations_cache()
        monkeypatch.setattr(Upload, "is_used", False)
        monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(web))
        page_cache.clear_import_graph()
        page_cache.forget_module_reads()
        with RegistrationContext(), pytest.MonkeyPatch.context() as modules:
            # Each build loads its config before importing the app, as a fresh
            # process loads rxconfig.py. A compile changes the config it uses.
            configs.append(
                rx.Config(
                    app_name="cached",
                    plugins=[
                        I18nPlugin(
                            locales=["en", "de"],
                            default_locale="en",
                            routing=routing,
                            catalog_packages=catalog_packages,
                        )
                    ],
                )
            )
            name = configs[-1].module
            for key in tuple(MEMOS):
                if key[1] == name:
                    del MEMOS[key]
            module = types.ModuleType(name)
            module.__file__ = str(source)
            modules.setitem(sys.modules, name, module)
            page_cache.enable_read_tracking()
            with page_cache.record_app_import():
                exec(compile(source.read_bytes(), str(source), "exec"), vars(module))
            assert compiler.compile_app(module.app, use_rich=False)
            return module.calls

    return build


def _outputs(web: Path) -> dict[Path, bytes]:
    """Read every file a build wrote, but the compile cache's manifest.

    Args:
        web: The frontend directory.

    Returns:
        Each file's contents, by its path in the directory.
    """
    return {
        path.relative_to(web): path.read_bytes()
        for path in web.rglob("*")
        if path.is_file() and path.name != disk_cache._MANIFEST_FILE
    }


_GERMAN = PathPrefixRouting()
_MORE_MESSAGES = {"cached.py": {'rx.el.p(t("Bye"))': 'rx.el.p(t("Bye"), t("Hello"))'}}


@pytest.mark.usefixtures("preserve_memo_registries", "log_rebuilds", "freeze_garbage")
@pytest.mark.parametrize(
    ("routing", "edits", "evaluated"),
    [
        # Every page is evaluated for its own route and its German copy's.
        (
            _GERMAN,
            {"cached.py": {'gettext("World"))': 'gettext("World"), "!")'}},
            ["index", "index"],
        ),
        # Built with the catalog: the German home page translates a text, the
        # German about page its title.
        (
            _GERMAN,
            {"locales/de.po": {'"Welt"': '"Erde"', '"Ueber"': '"Info"'}},
            ["index", "about"],
        ),
        (_GERMAN, _MORE_MESSAGES, ["about", "about"]),
        (None, _MORE_MESSAGES, ["about"]),
        # Without routing no page is translated while it is built.
        (None, {"locales/de.po": {'"Welt"': '"Erde"'}}, []),
    ],
    ids=["page", "catalog", "message", "cookie-message", "cookie-catalog"],
)
def test_compile_cache_reuses_no_page_or_catalog_a_change_affects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    routing: PathPrefixRouting | None,
    edits: dict[str, dict[str, str]],
    evaluated: list[str],
):
    """An incremental build writes what a full build of the changed app does.

    A page's copy in a locale is rebuilt with the page, a page built with a
    catalog when it changes, and the catalog modules keep the translations of
    the pages reused without being evaluated.
    """
    write_input(tmp_path / "cached.py", _CACHED_APP)
    catalog = write_po(tmp_path / "locales", "de", _CACHED_CATALOG)
    # Written before the first build, like the app.
    os.utime(catalog, (1_600_000_000, 1_600_000_000))
    build = _cached_app_builder(tmp_path, monkeypatch, routing)
    cached = tmp_path / ".web"
    pages = ["index", "about"]
    assert build(cached) == (pages if routing is None else pages * 2)
    assert build(cached) == []

    for name, replacements in edits.items():
        text = (tmp_path / name).read_text()
        for old, new in replacements.items():
            assert text.count(old) == 1
            text = text.replace(old, new)
        write_input(tmp_path / name, text)
    assert build(cached) == evaluated
    clean = tmp_path / "clean"
    build(clean)
    assert _outputs(cached) == _outputs(clean)


_FOOTER_APP = """import reflex as rx
from reflex_i18n import gettext, memo_per_locale

calls = []


@memo_per_locale
def footer():
    return rx.el.footer(gettext("Bye"))


def index():
    calls.append("index")
    return rx.el.div(rx.el.p("Hello"), footer())


def about():
    calls.append("about")
    return rx.el.div(rx.el.p("About"), footer())


app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
"""


@pytest.mark.usefixtures("preserve_memo_registries", "log_rebuilds", "freeze_garbage")
@pytest.mark.parametrize(
    ("routing", "evaluated"),
    [(_GERMAN, ["index", "about"] * 2), (None, ["index", "about"])],
    ids=["routing", "cookie"],
)
def test_compile_cache_rebuilds_the_app_when_a_memo_per_locale_catalog_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    routing: PathPrefixRouting | None,
    evaluated: list[str],
):
    """A change to a catalog a memo is built with recompiles the whole app.

    The compile cache rewrites a memo only with the modules defining it.
    """
    write_input(tmp_path / "cached.py", _FOOTER_APP)
    catalog = write_po(tmp_path / "locales", "de", _CACHED_CATALOG)
    os.utime(catalog, (1_600_000_000, 1_600_000_000))
    build = _cached_app_builder(tmp_path, monkeypatch, routing)
    cached = tmp_path / ".web"
    assert build(cached) == evaluated
    assert build(cached) == []

    text = catalog.read_text()
    write_input(catalog, text.replace('"Tschuess"', '"Ciao"'))
    assert build(cached) == evaluated
    clean = tmp_path / "clean"
    build(clean)
    assert _outputs(cached) == _outputs(clean)


@pytest.mark.usefixtures("preserve_memo_registries", "log_rebuilds", "freeze_garbage")
@pytest.mark.parametrize("package", [False, True], ids=["app", "package"])
@pytest.mark.parametrize("exists", [False, True], ids=["added", "changed"])
@pytest.mark.parametrize(
    ("source", "evaluated"),
    [(_CACHED_APP, ["index", "about"]), (_FOOTER_APP, ["index", "about"] * 2)],
    ids=["page", "memo"],
)
def test_compile_cache_tracks_every_catalog_a_page_is_built_with(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    evaluated: list[str],
    exists: bool,
    package: bool,
):
    """A new or changed catalog recompiles what is built with it, wherever it is.

    A package installed in editable mode has its catalogs outside the app.
    """
    app = tmp_path / "app"
    app.mkdir()
    library = tmp_path / "lib" / "mylib"
    library.mkdir(parents=True)
    write_input(library / "__init__.py", "")
    monkeypatch.syspath_prepend(library.parent)
    write_input(app / "cached.py", source)
    catalog = (library if package else app) / "locales" / "de.po"
    if exists:
        write_po(catalog.parent, "de", _CACHED_CATALOG)
        os.utime(catalog, (1_600_000_000, 1_600_000_000))
    build = _cached_app_builder(app, monkeypatch, _GERMAN, ["mylib"])
    cached = app / ".web"
    assert build(cached) == ["index", "about"] * 2
    assert build(cached) == []

    edited = _CACHED_CATALOG.replace('"Tschuess"', '"Ciao"').replace('"Welt"', '"Erde"')
    write_po(catalog.parent, "de", edited)
    os.utime(catalog, (1_600_000_001, 1_600_000_001))
    assert build(cached) == evaluated
    clean = app / "clean"
    build(clean)
    assert _outputs(cached) == _outputs(clean)
