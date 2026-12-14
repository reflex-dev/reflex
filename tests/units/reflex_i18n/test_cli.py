"""Tests for the reflex i18n CLI helpers and command discovery."""

import asyncio
import dataclasses
import logging
import sys
import types
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import click
import pytest
from babel.messages.catalog import Catalog
from babel.messages.pofile import read_po, write_po
from reflex_base.config import get_config
from reflex_base.utils import log
from reflex_base.utils.exceptions import ConfigError
from reflex_i18n import I18nPlugin
from reflex_i18n.cli import (
    DraftStats,
    LocaleStats,
    _app_source_dir,
    _catalog_stats,
    _incomplete_messages,
    _report,
    _resolve_plugin,
    _write_catalog,
    check_command,
    draft_translations,
    extract_catalog,
    extract_command,
    i18n_cli,
    init_command,
    merge_into_locale,
    scan_sources,
    translate_command,
)
from reflex_i18n.config import set_active_i18n_config
from reflex_i18n.machine_translation import (
    MachineTranslationError,
    PrefixTranslationProvider,
)
from reflex_i18n.registry import MessageKey


def _write_app_source(app_dir: Path) -> None:
    """Write an app module with a gettext and an ngettext call.

    Args:
        app_dir: The app directory, created if missing.
    """
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "app.py").write_text(
        "from reflex_i18n import gettext as _\n"
        'x = _("Server hello")\n'
        'y = ngettext("{n} file", "{n} files", 2)\n',
        encoding="utf-8",
    )


def test_extract_catalog_unions_both_sources(tmp_path: Path):
    app_dir = tmp_path / "myapp"
    _write_app_source(app_dir)
    used = (
        MessageKey("Static hello"),
        MessageKey("{count} item", plural="{count} items"),
        MessageKey("Open", context="menu"),
    )

    catalog = extract_catalog(app_dir, used)
    ids = [m.id for m in catalog if m.id]

    # From gettext source extraction.
    assert "Server hello" in ids
    assert ("{n} file", "{n} files") in ids
    # From the rx.t registry.
    assert "Static hello" in ids
    assert ("{count} item", "{count} items") in ids
    # Context-qualified message is keyed by (id, context).
    assert catalog.get("Open", context="menu") is not None


@pytest.mark.parametrize("layout", ["myapp", "src/myapp"])
def test_extract_catalog_records_gettext_locations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str
):
    # Locations resolve from the project root the CLI runs in, src layouts too.
    monkeypatch.chdir(tmp_path)
    app_dir = tmp_path / layout
    _write_app_source(app_dir)

    catalog = extract_catalog(app_dir, ())
    message = catalog.get("Server hello")
    assert message is not None
    assert message.locations == [(f"{layout}/app.py", 2)]


def test_extract_catalog_picks_up_noop_markers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    app_dir = tmp_path / "myapp"
    app_dir.mkdir()
    (app_dir / "labels.py").write_text(
        "from reflex_i18n import N_, gettext_noop, pgettext_noop\n"
        'LABELS = {1: N_("Refill"), 2: gettext_noop("Removal")}\n'
        'TITLE = pgettext_noop("page title", "Refill")\n',
        encoding="utf-8",
    )

    catalog = extract_catalog(app_dir, ())

    assert [(m.id, m.context, m.locations) for m in catalog if m.id] == [
        ("Refill", None, [("myapp/labels.py", 2)]),
        ("Removal", None, [("myapp/labels.py", 2)]),
        ("Refill", "page title", [("myapp/labels.py", 3)]),
    ]


def test_merge_preserves_existing_translation(tmp_path: Path):
    app_dir = tmp_path / "myapp"
    _write_app_source(app_dir)
    po_path = tmp_path / "locales" / "de.po"

    # First extraction seeds the catalog untranslated.
    template = extract_catalog(app_dir, (MessageKey("Static hello"),))
    merge_into_locale(template, po_path, "de")

    # Translate one message, then re-merge.
    with po_path.open("rb") as f:
        catalog = read_po(f)
    message = catalog.get("Static hello")
    assert message is not None
    message.string = "Statisch hallo"
    with po_path.open("wb") as f:
        write_po(f, catalog)

    stats = merge_into_locale(template, po_path, "de")
    with po_path.open("rb") as f:
        merged = read_po(f)
    # Translation survived the re-merge.
    merged_message = merged.get("Static hello")
    assert merged_message is not None
    assert merged_message.string == "Statisch hallo"
    # "Server hello" and the plural remain untranslated.
    assert stats.missing == 2


@pytest.mark.parametrize(
    ("locale", "babel_locale"), [("pt-BR", "pt_BR"), ("zh-Hant", "zh_Hant")]
)
def test_merge_into_locale_accepts_region_and_script_tags(
    tmp_path: Path, locale: str, babel_locale: str
):
    # Configured tags are hyphenated; Babel only parses its underscore form,
    # both for a new catalog and for reading an existing one back.
    template = extract_catalog(tmp_path, (MessageKey("Static hello"),))
    po_path = tmp_path / "locales" / f"{locale}.po"

    merge_into_locale(template, po_path, locale)
    stats = merge_into_locale(template, po_path, locale)

    assert stats.missing == 1
    # The locale's own plural rule, not the generic English one.
    plural_forms = Catalog(locale=babel_locale).plural_forms
    assert plural_forms != Catalog(locale="en").plural_forms
    with po_path.open("rb") as f:
        assert read_po(f).plural_forms == plural_forms


def test_merge_into_locale_accepts_a_tag_babel_cannot_parse(tmp_path: Path):
    # A valid tag with an extension: Babel has no CLDR data for it, and both a
    # new catalog and reading it back go without.
    template = extract_catalog(tmp_path, (MessageKey("Static hello"),))
    po_path = tmp_path / "locales" / "en-u-ca-gregory.po"

    merge_into_locale(template, po_path, "en-u-ca-gregory")
    stats = merge_into_locale(template, po_path, "en-u-ca-gregory")

    assert stats == LocaleStats(locale="en-u-ca-gregory", missing=1)
    with po_path.open("rb") as po_file:
        catalog = read_po(po_file)
    assert (catalog.locale_identifier, catalog.plural_forms) == (
        None,
        "nplurals=2; plural=(n != 1);",
    )
    assert [(m.id, m.string) for m in catalog if m.id] == [("Static hello", "")]


def test_merge_into_locale_keeps_a_catalog_in_its_declared_charset(tmp_path: Path):
    template = extract_catalog(tmp_path, (MessageKey("Close"),))
    po_path = tmp_path / "locales" / "de.po"
    po_path.parent.mkdir()
    po_path.write_bytes(
        b'msgid ""\nmsgstr ""\n'
        b'"Content-Type: text/plain; charset=ISO-8859-1\\n"\n\n'
        b'msgid "Close"\nmsgstr "Schlie\xdfen"\n'
    )

    stats = merge_into_locale(template, po_path, "de")

    assert stats == LocaleStats(locale="de")
    with po_path.open("rb") as po_file:
        catalog = read_po(po_file)
    assert [(m.id, m.string) for m in catalog if m.id] == [("Close", "Schließen")]


def test_catalog_stats_counts_missing_and_obsolete(tmp_path: Path):
    app_dir = tmp_path / "myapp"
    _write_app_source(app_dir)
    po_path = tmp_path / "de.po"
    # An earlier extraction still had a message the app no longer uses.
    merge_into_locale(
        extract_catalog(app_dir, (MessageKey("Removed message"),)), po_path, "de"
    )
    merge_into_locale(extract_catalog(app_dir, ()), po_path, "de")
    with po_path.open("rb") as f:
        catalog = read_po(f, locale="de")

    stats = _catalog_stats(catalog, "de")
    assert stats.missing == 2  # both extracted messages untranslated
    assert stats.obsolete == 1
    assert stats.locale == "de"


def test_read_only_entries_are_left_untranslated_through_an_extraction(
    tmp_path: Path,
):
    """Extracting keeps the flag, and the stats count those entries apart."""
    app_dir = tmp_path / "myapp"
    _write_app_source(app_dir)
    po_path = tmp_path / "de.po"
    template = extract_catalog(app_dir, (MessageKey("Imprint"),))
    merge_into_locale(template, po_path, "de")
    with po_path.open("rb") as f:
        catalog = read_po(f, locale="de")
    catalog.get("Imprint").flags.add("read-only")  # pyright: ignore[reportOptionalMemberAccess]
    with po_path.open("wb") as f:
        write_po(f, catalog)

    stats = merge_into_locale(template, po_path, "de")

    # The app's gettext and ngettext messages are still missing.
    assert stats == LocaleStats("de", missing=2, left_untranslated=1)
    with po_path.open("rb") as f:
        assert read_po(f).get("Imprint").flags == {"read-only"}  # pyright: ignore[reportOptionalMemberAccess]


@pytest.mark.parametrize(
    ("stats", "expected"),
    [
        (
            LocaleStats("en", obsolete=1, left_untranslated=3),
            (log.SUCCESS, "  en: complete (3 left untranslated, 1 obsolete)"),
        ),
        (
            LocaleStats("en", missing=2, left_untranslated=3),
            (
                logging.WARNING,
                "  en: 2 missing, 0 fuzzy, 3 left untranslated, 0 obsolete",
            ),
        ),
        (
            LocaleStats("en", missing=2, fuzzy=1),
            (logging.WARNING, "  en: 2 missing, 1 fuzzy, 0 obsolete"),
        ),
    ],
)
def test_report_counts_messages_left_untranslated_apart(
    caplog: pytest.LogCaptureFixture, stats: LocaleStats, expected: tuple[int, str]
):
    caplog.set_level(logging.DEBUG)
    _report(stats)
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [expected]


def test_init_rejects_a_locale_that_is_not_a_language_tag():
    from click.testing import CliRunner

    # The argument becomes a catalog filename, so it is validated before any
    # path is built from it (and before the app is compiled).
    result = CliRunner().invoke(i18n_cli, ["init", "../../escape"])
    assert result.exit_code != 0
    assert "Invalid locale" in result.output


def test_report_marks_the_default_locale_as_the_source_catalog(
    caplog: pytest.LogCaptureFixture,
):
    # The default locale's empty msgstr entries are the source text, not a
    # translation gap, so they must not be reported as missing.
    caplog.set_level(logging.INFO)
    _report(LocaleStats("en", missing=7), is_source=True)
    output = caplog.text
    assert "source catalog" in output
    assert "missing" not in output


def test_locale_stats_incomplete():
    assert LocaleStats("de", missing=1).incomplete
    assert LocaleStats("de", fuzzy=1).incomplete
    assert not LocaleStats("de", obsolete=3).incomplete


def test_cli_group_registered():
    # The command group and its subcommands are wired up.
    assert set(i18n_cli.commands) == {"extract", "init", "translate", "check"}


def test_cli_group_discovered_by_reflex():
    import click

    from reflex.reflex import _LazyCommand, cli

    ctx = click.Context(cli)
    command = cli.get_command(ctx, "i18n")
    assert isinstance(command, _LazyCommand)
    assert command._resolve() is i18n_cli
    assert "i18n" in cli.list_commands(ctx)


@pytest.mark.parametrize(
    "command", [extract_command, init_command, translate_command, check_command]
)
def test_commands_are_click_commands(command):
    import click

    assert isinstance(command, click.Command)


def test_app_source_dir_resolves_from_imported_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # An app_module_import / src layout scans the imported package, not
    # <cwd>/<app_name>.
    pkg_dir = tmp_path / "src" / "mypkg"
    pkg_dir.mkdir(parents=True)
    module = types.ModuleType("mypkg")
    module.__path__ = [str(pkg_dir)]
    monkeypatch.setitem(sys.modules, "mypkg", module)
    monkeypatch.setattr(
        "reflex_i18n.cli.get_config",
        lambda: SimpleNamespace(module="mypkg.app", app_name="otherdir"),
    )
    assert _app_source_dir() == pkg_dir


@pytest.mark.parametrize(
    ("app_module", "expected"),
    [
        # A module in a subpackage scans that subpackage, not its parent.
        ("shop.web.app", "shop/web"),
        # An app module that is a package scans itself.
        ("shop.web", "shop/web"),
    ],
)
def test_app_source_dir_is_the_package_holding_the_app_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, app_module: str, expected: str
):
    for name in ("shop", "shop.web"):
        package = types.ModuleType(name)
        package.__path__ = [str(tmp_path / name.replace(".", "/"))]
        monkeypatch.setitem(sys.modules, name, package)
    app = types.ModuleType("shop.web.app")
    app.__file__ = str(tmp_path / "shop" / "web" / "app.py")
    monkeypatch.setitem(sys.modules, "shop.web.app", app)
    monkeypatch.setattr(
        "reflex_i18n.cli.get_config",
        lambda: SimpleNamespace(module=app_module, app_name="shop"),
    )
    assert _app_source_dir() == tmp_path / expected


def test_app_source_dir_falls_back_to_app_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "missingmod", raising=False)
    monkeypatch.setattr(
        "reflex_i18n.cli.get_config",
        lambda: SimpleNamespace(module="missingmod.app", app_name="myapp"),
    )
    assert _app_source_dir() == tmp_path / "myapp"


def test_scan_sources_finds_literal_rx_t_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = tmp_path / "mylib"
    lib.mkdir()
    (lib / "ui.py").write_text(
        "import reflex as rx\n"
        "import reflex_i18n\n"
        "from reflex.i18n import t as tr\n"
        "from reflex_i18n import gettext as _\n"
        'a = rx.t("Save")\n'
        'b = rx.i18n.t("{count} row", plural="{count} rows", count=n)\n'
        'c = tr("Open", context="menu")\n'
        'd = reflex_i18n.t("{count} file", plural="{count} files", count=n, context="disk")\n'
        "e = rx.t(label)\n"
        'f = rx.t("Copy", plural=plural, count=n)\n'
        'g = other.t("Not reflex")\n'
        'h = _("Server")\n',
        encoding="utf-8",
    )

    catalog = scan_sources(lib)

    # gettext calls first, then the rx.t calls of the same file; computed
    # messages, plurals and foreign `.t` calls are skipped.
    assert [(m.id, m.context, m.locations) for m in catalog if m.id] == [
        ("Server", None, [("mylib/ui.py", 12)]),
        ("Save", None, [("mylib/ui.py", 5)]),
        (("{count} row", "{count} rows"), None, [("mylib/ui.py", 6)]),
        ("Open", "menu", [("mylib/ui.py", 7)]),
        (("{count} file", "{count} files"), "disk", [("mylib/ui.py", 8)]),
    ]


@pytest.mark.parametrize(
    ("imports", "call"),
    [
        ("import reflex as rx", "rx.t"),
        ("import reflex as rx", "rx.i18n.t"),
        ("import reflex", "reflex.t"),
        ("import reflex.i18n", "reflex.i18n.t"),
        ("import reflex.i18n as i18n", "i18n.t"),
        ("from reflex import i18n", "i18n.t"),
        ("from reflex import t", "t"),
        ("from reflex.i18n import t as tr", "tr"),
        ("import reflex_i18n", "reflex_i18n.t"),
        ("import reflex_i18n.vars", "reflex_i18n.vars.t"),
        ("import reflex_i18n.vars as v", "v.t"),
        ("from reflex_i18n import vars as v", "v.t"),
        ("from reflex_i18n.vars import t", "t"),
    ],
)
def test_scan_sources_finds_rx_t_under_every_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, imports: str, call: str
):
    monkeypatch.chdir(tmp_path)
    lib = tmp_path / "mylib"
    lib.mkdir()
    (lib / "ui.py").write_text(
        f'{imports}\nlabel = {call}("Save")\nother = t2("Not reflex")\n',
        encoding="utf-8",
    )

    catalog = scan_sources(lib)

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Save", [("mylib/ui.py", 2)])
    ]


def test_scan_sources_records_absolute_locations_across_drives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Windows: relpath raises for a directory on another drive than the cwd.
    def relpath(path: str, start: str | None = None) -> str:
        """Fail like os.path.relpath on Windows for paths on different drives.

        Args:
            path: The path to make relative.
            start: The directory to make it relative to.

        Raises:
            ValueError: Always.
        """
        msg = "path is on mount 'C:', start on mount 'D:'"
        raise ValueError(msg)

    # Only the CLI's own binding: Babel also calls os.path.relpath per file.
    monkeypatch.setattr(
        "reflex_i18n.cli.os", SimpleNamespace(path=SimpleNamespace(relpath=relpath))
    )
    lib = tmp_path / "mylib"
    lib.mkdir()
    (lib / "ui.py").write_text(
        'from reflex_i18n import N_\nLABEL = N_("Refill")\n', encoding="utf-8"
    )

    catalog = scan_sources(lib)

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Refill", [((lib / "ui.py").as_posix(), 2)])
    ]


def test_extract_catalog_leaves_package_messages_to_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    app_dir = tmp_path / "myapp"
    app_dir.mkdir()
    (app_dir / "app.py").write_text(
        "import reflex as rx\n"
        "from reflex_i18n import gettext as _\n"
        'x = _("App text")\n'
        'y = rx.t("Save")\n',
        encoding="utf-8",
    )
    lib = tmp_path / "mylib"
    lib.mkdir()
    (lib / "ui.py").write_text(
        "import reflex as rx\n"
        "from reflex_i18n import N_\n"
        'LABEL = N_("Refill")\n'
        'save = rx.t("Save")\n',
        encoding="utf-8",
    )
    # The registry also holds the library's rx.t messages and a label the
    # library built from the app's data.
    used = (MessageKey("Save"), MessageKey("Refill"), MessageKey("Machine name"))

    catalog = extract_catalog(app_dir, used, [lib])

    # "Save" stays: the app's own code uses it too.
    assert [m.id for m in catalog if m.id] == ["App text", "Save", "Machine name"]


def _write_module(path: Path, *messages: str) -> None:
    """Write a module marking messages with N_.

    Args:
        path: The module's path; its directory is created if missing.
        messages: The messages it marks.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "from reflex_i18n import N_\n"
        + "".join(f"m{i} = N_({message!r})\n" for i, message in enumerate(messages)),
        encoding="utf-8",
    )


def test_extract_catalog_leaves_a_nested_catalog_package_to_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The package's directory is left out, not every message it spells."""
    monkeypatch.chdir(tmp_path)
    app_dir = tmp_path / "myapp"
    _write_module(app_dir / "app.py", "Status")
    _write_module(app_dir / "website" / "page.py", "Status", "Website only")
    used = (MessageKey("Website only"), MessageKey("Computed"))

    catalog = extract_catalog(app_dir, used, [app_dir / "website"])

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Status", [("myapp/app.py", 2)]),
        ("Computed", []),
    ]


def test_extract_catalog_of_an_app_nested_in_a_catalog_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An app inside a package with catalogs scans only its own directory."""
    monkeypatch.chdir(tmp_path)
    lib = tmp_path / "mylib"
    _write_module(lib / "ui.py", "Library text")
    _write_module(lib / "site" / "app.py", "Site text")
    used = (MessageKey("Library text"), MessageKey("Site text"))

    catalog = extract_catalog(lib / "site", used, [lib])

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Site text", [("mylib/site/app.py", 2)]),
    ]


def _write_package(site: Path, source: str) -> Path:
    """Write a mylib package with the given source.

    Args:
        site: The directory to create the package in.
        source: The source of the package's __init__.py.

    Returns:
        The package directory.
    """
    package_dir = site / "mylib"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text(source, encoding="utf-8")
    return package_dir


def _po_strings(po_path: Path) -> dict[object, object]:
    """Read the translations of a .po file.

    Args:
        po_path: The .po file.

    Returns:
        The translation of every message by its msgid.
    """
    with po_path.open("rb") as f:
        return {m.id: m.string for m in read_po(f) if m.id}


def test_package_mode_manages_the_catalogs_a_package_ships(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from click.testing import CliRunner

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    package_dir = _write_package(
        tmp_path / "src", 'from reflex_i18n import N_\nLABEL = N_("Refill")\n'
    ).resolve()
    catalog_dir = package_dir / "locales"
    runner = CliRunner()

    result = runner.invoke(i18n_cli, ["check", "--package", "mylib"])
    assert result.exit_code == 1
    assert result.output == f"Error: 'mylib' ships no catalogs in {catalog_dir}.\n"

    result = runner.invoke(i18n_cli, ["init", "de", "--package", "mylib"])
    assert result.exit_code == 0, result.output
    assert _po_strings(catalog_dir / "de.po") == {"Refill": ""}
    assert runner.invoke(i18n_cli, ["check", "--package", "mylib"]).exit_code == 1

    (catalog_dir / "de.po").write_text(
        (catalog_dir / "de.po")
        .read_text(encoding="utf-8")
        .replace(
            'msgid "Refill"\nmsgstr ""', 'msgid "Refill"\nmsgstr "Bef\u00fcllung"'
        ),
        encoding="utf-8",
    )
    assert runner.invoke(i18n_cli, ["check", "--package", "mylib"]).exit_code == 0

    _write_package(
        tmp_path / "src",
        'from reflex_i18n import N_\nLABEL = N_("Refill")\nOTHER = N_("Removal")\n',
    )
    result = runner.invoke(i18n_cli, ["extract", "--package", "mylib"])
    assert result.exit_code == 0, result.output
    assert _po_strings(catalog_dir / "de.po") == {
        "Refill": "Bef\u00fcllung",
        "Removal": "",
    }
    assert _po_strings(catalog_dir / "messages.pot") == {"Refill": "", "Removal": ""}
    assert runner.invoke(i18n_cli, ["check", "--package", "mylib"]).exit_code == 1


def test_package_mode_rejects_an_uninstalled_package():
    from click.testing import CliRunner

    result = CliRunner().invoke(
        i18n_cli, ["extract", "--package", "no_such_i18n_package"]
    )
    assert result.exit_code == 1
    assert result.output == (
        "Error: Cannot find the package 'no_such_i18n_package': it is not installed.\n"
    )


def test_resolve_plugin_requires_exactly_one_i18n_plugin(
    monkeypatch: pytest.MonkeyPatch,
):
    # The commands manage one plugin's catalogs, so a duplicate fails as it
    # does for get_plugin() everywhere else rather than picking the first.
    plugin = I18nPlugin(locales=["en"])
    try:
        monkeypatch.setattr(get_config(), "plugins", [plugin])
        assert _resolve_plugin() is plugin

        duplicate = I18nPlugin(locales=["de"], default_locale="de")
        monkeypatch.setattr(get_config(), "plugins", [plugin, duplicate])
        with pytest.raises(ConfigError) as config_error:
            _resolve_plugin()
        assert str(config_error.value) == (
            "Multiple I18nPlugin instances are configured, but get_plugin() "
            "requires an unambiguous match. Request a more specific type or "
            "remove duplicate entries from the rxconfig plugins list."
        )

        monkeypatch.setattr(get_config(), "plugins", [])
        with pytest.raises(click.ClickException) as click_error:
            _resolve_plugin()
        assert click_error.value.message == (
            "No I18nPlugin configured. Add I18nPlugin(locales=[...]) to "
            "rx.Config(plugins=[...]) in rxconfig.py."
        )
    finally:
        set_active_i18n_config(None)


_LONG_MESSAGE = (
    "A paragraph long enough that a catalog wrapped at the usual width would "
    "split it over several lines"
)


@pytest.mark.parametrize(
    ("width", "locations", "expected"),
    [
        (
            76,
            "line",
            (
                "#: myapp/app.py:2\n"
                'msgid ""\n'
                '"A paragraph long enough that a catalog wrapped at the usual '
                'width would "\n'
                '"split it over several lines"\n'
                'msgstr ""\n\n'
            ),
        ),
        (
            0,
            "file",
            f'#: myapp/app.py\nmsgid "{_LONG_MESSAGE}"\nmsgstr ""\n\n',
        ),
        (0, "none", f'msgid "{_LONG_MESSAGE}"\nmsgstr ""\n\n'),
    ],
    ids=["line", "file", "none"],
)
def test_catalogs_are_written_in_the_configured_format(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    locations: str,
    expected: str,
):
    """Without wrapping and line numbers, editing a message touches only its entry."""
    app_dir = tmp_path / "myapp"
    app_dir.mkdir()
    (app_dir / "app.py").write_text(
        f'from reflex_i18n import gettext as _\nx = _("{_LONG_MESSAGE}")\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    plugin = I18nPlugin(
        locales=["en", "de"],
        catalog_width=width,
        catalog_locations=locations,  # pyright: ignore[reportArgumentType]
    )
    monkeypatch.setattr(get_config(), "plugins", [plugin])
    po_path = tmp_path / "de.po"
    try:
        merge_into_locale(extract_catalog(app_dir, ()), po_path, "de")
    finally:
        set_active_i18n_config(None)

    # The header ends with the first blank line.
    assert po_path.read_text(encoding="utf-8").split("\n\n", 1)[1] == expected


def test_plugin_rejects_unknown_catalog_locations():
    with pytest.raises(ValueError) as error:
        I18nPlugin(locales=["en"], catalog_locations="lines")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        "I18nPlugin.catalog_locations must be one of ('line', 'file', 'none'); "
        "got 'lines'."
    )


def test_extraction_keeps_a_catalogs_header(tmp_path: Path):
    """Only the template records when it was extracted.

    A translation tool stamps the revision date on the line below, so a header
    changed by both an extraction and a translator conflicts on every merge.
    """
    import datetime

    app_dir = tmp_path / "myapp"
    _write_app_source(app_dir)
    po_path = tmp_path / "de.po"

    def extract(day: int) -> str:
        """Extract into the catalog on a given day.

        Args:
            day: The day of November 2026 the extraction runs on.

        Returns:
            The catalog's creation date header.
        """
        template = extract_catalog(app_dir, ())
        template.creation_date = datetime.datetime(2026, 11, day, tzinfo=datetime.UTC)
        merge_into_locale(template, po_path, "de")
        [header] = [
            line
            for line in po_path.read_text(encoding="utf-8").splitlines()
            if line.startswith('"POT-Creation-Date')
        ]
        return header

    first = extract(1)
    assert extract(2) == first
    (app_dir / "app.py").write_text('x = _("Server hello again")\n', encoding="utf-8")
    assert extract(3) == first
    with po_path.open("rb") as f:
        assert [message.id for message in read_po(f) if message.id] == [
            "Server hello again"
        ]


def test_catalog_write_ignores_only_the_header_creation_date(tmp_path: Path):
    """A message line reading like the date header is a change of its own."""
    po_path = tmp_path / "de.po"
    for build in (1, 2):
        catalog = Catalog(locale="de")
        catalog.add(f"Built\nPOT-Creation-Date: {build}")
        _write_catalog(catalog, po_path)
    assert '"POT-Creation-Date: 2"' in po_path.read_text(encoding="utf-8")


@dataclasses.dataclass
class _AnsweringProvider:
    """Translates by a fixed table and records what it was asked."""

    answers: dict[str, str]
    calls: list[tuple[list[str], str, str]] = dataclasses.field(default_factory=list)

    async def translate(
        self, texts: Sequence[str], *, source: str, target: str
    ) -> list[str]:
        self.calls.append((list(texts), source, target))
        return [self.answers[text] for text in texts]


async def test_draft_translations_fills_only_missing_entries_flagged_fuzzy():
    from babel.messages.catalog import Catalog

    catalog = Catalog(locale="de")
    catalog.add("Refill")
    catalog.add("Removal", "Entnahme")
    catalog.add("Show your ID", "Ausweis zeigen", flags=["fuzzy"])
    catalog.add("Imprint", "", flags=["read-only"])
    catalog.add(("{count} item", "{count} items"), ("", ""))
    catalog.add(("{count} slot", "{count} slots"), ("{count} Fach", ""))

    stats = await draft_translations(
        catalog, PrefixTranslationProvider(), source="en", locale="de"
    )

    assert stats == DraftStats("de", drafted=3)
    strings = {
        message.id: (message.string, message.fuzzy) for message in catalog if message.id
    }
    assert strings == {
        "Refill": ("[de] Refill", True),
        "Removal": ("Entnahme", False),
        "Show your ID": ("Ausweis zeigen", True),
        "Imprint": ("", False),
        ("{count} item", "{count} items"): (
            ("[de] {count} item", "[de] {count} items"),
            True,
        ),
        ("{count} slot", "{count} slots"): (
            ("{count} Fach", "[de] {count} slots"),
            True,
        ),
    }


async def test_draft_translations_asks_once_per_text():
    from babel.messages.catalog import Catalog

    catalog = Catalog(locale="de")
    catalog.add("Save")
    catalog.add("Save", context="verb")
    provider = _AnsweringProvider({"Save": "Speichern"})

    await draft_translations(catalog, provider, source="en", locale="de")

    assert provider.calls == [(["Save"], "en", "de")]
    assert [message.string for message in catalog if message.id] == [
        "Speichern",
        "Speichern",
    ]


async def test_draft_translations_fills_a_single_plural_form_from_the_plural():
    from babel.messages.catalog import Catalog

    catalog = Catalog(locale="zh_Hant")
    catalog.add(("{count} item", "{count} items"), ("",))

    await draft_translations(
        catalog, PrefixTranslationProvider(), source="en", locale="zh-Hant"
    )

    assert catalog.get("{count} item").string == ("[zh-Hant] {count} items",)  # pyright: ignore[reportOptionalMemberAccess]


async def test_draft_translations_leaves_out_a_draft_that_changes_a_placeholder():
    from babel.messages.catalog import Catalog

    catalog = Catalog(locale="de")
    catalog.add("Hello, {name}!")
    catalog.add("{count} left")
    provider = _AnsweringProvider({
        "Hello, {name}!": "Hallo, {Name}!",
        "{count} left": "{count} übrig",
    })

    stats = await draft_translations(catalog, provider, source="en", locale="de")

    assert stats == DraftStats("de", drafted=1, rejected=["Hello, {name}!"])
    hello = catalog.get("Hello, {name}!")
    assert hello is not None
    assert (hello.string, hello.fuzzy) == (None, False)


async def test_draft_translations_rejects_a_wrong_number_of_translations():
    from babel.messages.catalog import Catalog

    class _Short:
        async def translate(
            self, texts: Sequence[str], *, source: str, target: str
        ) -> list[str]:
            return []

    catalog = Catalog(locale="de")
    catalog.add("Refill")

    with pytest.raises(MachineTranslationError):
        await draft_translations(catalog, _Short(), source="en", locale="de")


def test_translate_drafts_and_check_lists_what_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    from click.testing import CliRunner

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    package_dir = _write_package(
        tmp_path / "src",
        'from reflex_i18n import N_\nA = N_("Refill")\nB = N_("Removal")\n',
    ).resolve()
    po_path = package_dir / "locales" / "de.po"
    runner = CliRunner()
    assert runner.invoke(i18n_cli, ["init", "de", "--package", "mylib"]).exit_code == 0

    result = runner.invoke(i18n_cli, ["translate", "--package", "mylib"])
    assert result.exit_code == 1
    assert result.output == (
        "Error: No machine translation configured. Add a provider as "
        "I18nPlugin(machine_translation=...) in rxconfig.py.\n"
    )

    plugin = I18nPlugin(
        locales=["en", "de"], machine_translation=PrefixTranslationProvider()
    )
    monkeypatch.setattr(get_config(), "plugins", [plugin])
    try:
        result = runner.invoke(
            i18n_cli, ["translate", "--package", "mylib", "--locale", "fr"]
        )
        assert result.exit_code == 1
        assert result.output == (
            f"Error: No catalog for 'fr' in {package_dir / 'locales'}.\n"
        )

        result = runner.invoke(i18n_cli, ["translate", "--package", "mylib"])
        assert result.exit_code == 0, result.output
        with po_path.open("rb") as f:
            drafts = {m.id: (m.string, m.fuzzy) for m in read_po(f) if m.id}
        assert drafts == {
            "Refill": ("[de] Refill", True),
            "Removal": ("[de] Removal", True),
        }

        po_path.write_text(
            po_path.read_text(encoding="utf-8").replace(
                '#, fuzzy\nmsgid "Removal"', 'msgid "Removal"'
            ),
            encoding="utf-8",
        )
        caplog.set_level(logging.INFO)
        result = runner.invoke(i18n_cli, ["check", "--package", "mylib"])
    finally:
        set_active_i18n_config(None)

    assert result.exit_code == 1
    assert result.output == (
        "Error: Some locales have untranslated or fuzzy messages: translate "
        "them, and remove a fuzzy entry's flag once its translation is right. "
        "`reflex i18n translate` drafts the missing ones.\n"
    )
    assert "    fuzzy: 'Refill'" in caplog.messages
    assert "    fuzzy: 'Removal'" not in caplog.messages


@dataclasses.dataclass
class _LoopRecordingProvider:
    """Prefixes like the stand-in and records the event loop of every call."""

    loops: set[asyncio.AbstractEventLoop] = dataclasses.field(default_factory=set)

    async def translate(
        self, texts: Sequence[str], *, source: str, target: str
    ) -> list[str]:
        self.loops.add(asyncio.get_running_loop())
        return [f"[{target}] {text}" for text in texts]


def test_translate_drafts_every_locale_in_one_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A provider keeping an async client needs the loop it was first used in."""
    from click.testing import CliRunner

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    package_dir = _write_package(
        tmp_path / "src", 'from reflex_i18n import N_\nA = N_("Refill")\n'
    ).resolve()
    runner = CliRunner()
    for locale in ("de", "fr"):
        result = runner.invoke(i18n_cli, ["init", locale, "--package", "mylib"])
        assert result.exit_code == 0, result.output
    provider = _LoopRecordingProvider()
    plugin = I18nPlugin(locales=["en", "de", "fr"], machine_translation=provider)
    monkeypatch.setattr(get_config(), "plugins", [plugin])
    try:
        result = runner.invoke(i18n_cli, ["translate", "--package", "mylib"])
    finally:
        set_active_i18n_config(None)

    assert result.exit_code == 0, result.output
    assert len(provider.loops) == 1
    drafts = {}
    for locale in ("de", "fr"):
        with (package_dir / "locales" / f"{locale}.po").open("rb") as f:
            drafts[locale] = [(m.id, m.string) for m in read_po(f) if m.id]
    assert drafts == {
        "de": [("Refill", "[de] Refill")],
        "fr": [("Refill", "[fr] Refill")],
    }


def test_check_lists_at_most_ten_messages():
    from babel.messages.catalog import Catalog

    catalog = Catalog(locale="de")
    for index in range(12):
        catalog.add(f"Message {index}")
    catalog.add("Save", "Speichern", flags=["fuzzy"], context="verb")

    lines = _incomplete_messages(catalog)

    assert lines[:2] == ["    missing: 'Message 0'", "    missing: 'Message 1'"]
    assert lines[10:] == ["    ... and 3 more"]
