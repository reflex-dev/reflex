"""The ``reflex i18n`` command group: extract, init, translate and check catalogs.

Registered lazily as ``reflex i18n`` by ``reflex.reflex`` when this package is
installed.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import io
import logging
import os
import re
import sys
from collections.abc import Collection, Iterator, Sequence
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Literal

import click
from reflex_base.config import get_config
from reflex_base.plugins.base import get_plugin
from reflex_base.utils import log

from .catalog import is_left_untranslated, is_translated, new_catalog, read_po_file
from .config import PACKAGE_CATALOG_DIR, find_package_dir, validate_locale
from .extraction import (
    CONTEXT_KEYWORD,
    MESSAGE_KEYWORD,
    ExtractKeyword,
    KeywordResult,
    KeywordScan,
)
from .machine_translation import (
    MachineTranslationError,
    MachineTranslationProvider,
    keeps_placeholders,
)
from .plugin import I18nPlugin
from .registry import MessageKey, capped_lines, collected_messages

if TYPE_CHECKING:
    from babel.messages.catalog import Catalog, Message
    from babel.messages.extract import _ExtractionResult

logger = logging.getLogger(__name__)

# Call names extracted for server-side (dynamic) translation, and the markers
# for text translated later. Matched syntactically by Babel, so the
# conventional ``gettext as _`` and ``gettext_noop as N_`` aliases work.
_GETTEXT_KEYWORDS = {
    "_": None,
    "N_": None,
    "gettext": None,
    "gettext_noop": None,
    "ngettext": (1, 2),
    "pgettext": ((1, "c"), 2),
    "pgettext_noop": ((1, "c"), 2),
}

# Babel keyword specs for the rx.t and extraction keyword messages
# _extract_python reports: a message, or a message and its plural.
_KEYWORDS = {
    **_GETTEXT_KEYWORDS,
    MESSAGE_KEYWORD: {1: (1,), 2: (1, 2)},
    CONTEXT_KEYWORD: {2: ((1, "c"), 2), 3: ((1, "c"), 2, 3)},
}

# The Babel option handing _extract_python the scan of the directory.
_SCAN_OPTION = "reflex_i18n_scan"

_POT_FILENAME = "messages.pot"

# Babel stamps each extraction's catalogs with the time it ran.
_CREATION_DATE_RE = re.compile(rb'^"POT-Creation-Date: [^"]*"$', re.MULTILINE)

_PACKAGE_OPTION = click.option(
    "--package",
    default=None,
    help=(
        "Manage the catalogs an installed package ships in its "
        f"{PACKAGE_CATALOG_DIR}/ directory instead of the app's."
    ),
)


@dataclasses.dataclass
class LocaleStats:
    """Per-locale translation completeness, for reporting and ``check``."""

    locale: str
    missing: int = 0
    fuzzy: int = 0
    obsolete: int = 0
    # Untranslated on purpose: flagged read-only, so not missing.
    left_untranslated: int = 0

    @property
    def incomplete(self) -> bool:
        """Whether the locale has untranslated or fuzzy messages.

        Returns:
            True if any message is missing or fuzzy.
        """
        return bool(self.missing or self.fuzzy)


def _resolve_plugin() -> I18nPlugin:
    """Find the active I18nPlugin in the loaded config.

    Returns:
        The configured plugin.

    Raises:
        click.ClickException: If no I18nPlugin is configured.
    """
    plugin = get_plugin(I18nPlugin)
    if plugin is None:
        msg = (
            "No I18nPlugin configured. Add I18nPlugin(locales=[...]) to "
            "rx.Config(plugins=[...]) in rxconfig.py."
        )
        raise click.ClickException(msg)
    return plugin


def _extract_template() -> Catalog:
    """Dry-compile the app and extract every message into a template catalog.

    Returns:
        The extracted template.
    """
    from reflex.utils import prerequisites

    prerequisites.get_compiled_app(dry_run=True, use_rich=False)
    plugin = _resolve_plugin()
    return extract_catalog(
        _app_source_dir(),
        collected_messages(),
        [_package_dir(package) for package in plugin.catalog_packages],
        plugin.extract_keywords,
    )


def _package_dir(package: str) -> Path:
    """Locate an installed package for the CLI.

    Args:
        package: The importable package name.

    Returns:
        The package directory.

    Raises:
        click.ClickException: If the package is not installed.
    """
    try:
        return find_package_dir(package)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


def _line(result: _ExtractionResult | KeywordResult) -> int:
    """The line an extraction result was found on.

    Args:
        result: A Babel extraction result.

    Returns:
        Its line number.
    """
    return result[0]


def _extract_python(
    fileobj: IO[bytes],
    keywords: Collection[str],
    comment_tags: Collection[str],
    options: dict[str, Any],
) -> Iterator[_ExtractionResult | KeywordResult]:
    """Babel extraction method: gettext-family, rx.t and keyword calls.

    Args:
        fileobj: The source file.
        keywords: The gettext-family call names to extract.
        comment_tags: Comment tags to collect as translator comments.
        options: Babel extraction options, with the scan of the directory.

    Yields:
        Babel extraction results, in source order.
    """
    from babel.messages.extract import extract_python

    # Babel hands a method the keyword names only; the specs apply afterwards.
    results: list[_ExtractionResult | KeywordResult] = list(
        extract_python(fileobj, dict.fromkeys(keywords), comment_tags, {})
    )
    fileobj.seek(0)
    try:
        tree = ast.parse(fileobj.read())
    except (SyntaxError, ValueError):
        # Babel tokenizes what it can; a module Python cannot parse has no
        # rx.t or keyword calls to add.
        yield from results
        return
    scan: KeywordScan = options[_SCAN_OPTION]
    # Babel opens each file by its path.
    results.extend(scan.calls(Path(fileobj.name), tree))
    # A catalog lists a file's messages in the order extracted. The sort is
    # stable, so the calls of one line keep Babel's order before the others.
    yield from sorted(results, key=_line)


def scan_sources(
    source_dir: Path,
    exclude: Collection[Path] = (),
    keywords: Sequence[ExtractKeyword] = (),
) -> Catalog:
    """Extract a source tree's messages: gettext, N_, rx.t and keyword calls.

    Args:
        source_dir: The directory to scan. Source locations are recorded
            relative to the working directory, the project root.
        exclude: Directories below it to leave out, e.g. nested packages with
            catalogs of their own.
        keywords: The app's extraction keywords, whose calls' literal
            arguments are messages too.

    Returns:
        A catalog holding every message found (untranslated template).
    """
    from babel.messages.catalog import Catalog
    from babel.messages.extract import extract_from_dir

    excluded = {path.resolve() for path in exclude}

    def directory_filter(dirpath: str) -> bool:
        """Whether to scan a directory.

        Args:
            dirpath: The directory's path.

        Returns:
            False for an excluded one, and as Babel does by default, for a dot
            or underscore one (``.venv``, ``__pycache__``).
        """
        path = Path(dirpath)
        return not path.name.startswith((".", "_")) and path.resolve() not in excluded

    catalog = Catalog()
    try:
        location_root = Path(os.path.relpath(source_dir))
    except ValueError:
        # On Windows a directory on another drive than the project (a temp
        # dir, an installed package) has no relative path.
        location_root = source_dir
    for filename, lineno, message, _comments, context in extract_from_dir(
        source_dir,
        method_map=[("**.py", f"{__name__}:{_extract_python.__name__}")],
        options_map={"**.py": {_SCAN_OPTION: KeywordScan(source_dir, keywords)}},
        keywords=_KEYWORDS,
        directory_filter=directory_filter,
    ):
        catalog.add(
            message,
            locations=[((location_root / filename).as_posix(), lineno)],
            context=context,
        )
    return catalog


def extract_catalog(
    app_dir: Path,
    used_messages: tuple[MessageKey, ...],
    package_dirs: Sequence[Path] = (),
    keywords: Sequence[ExtractKeyword] = (),
) -> Catalog:
    """Build the app's message template from its sources and its rx.t registry.

    Each source file belongs to the innermost of these directories holding it,
    so a catalog package nested in the app's package (or the app's package in
    a catalog package) keeps its own messages, even ones spelled like the
    app's.

    Args:
        app_dir: The app source directory to scan.
        used_messages: Static ``rx.t`` messages from the compile registry,
            including computed ones the source scan cannot see.
        package_dirs: Catalog packages' directories; the messages they mark
            are translated by the packages' own catalogs, not the app's.
        keywords: The app's extraction keywords, whose calls' literal
            arguments are messages too.

    Returns:
        A catalog holding every message the app translates (untranslated
        template).
    """
    roots = [path.resolve() for path in (app_dir, *package_dirs)]

    def scan(root: Path) -> Catalog:
        """Scan a directory, leaving out the other directories nested in it.

        Args:
            root: The directory.

        Returns:
            Its messages.
        """
        nested = [
            other for other in roots if other != root and other.is_relative_to(root)
        ]
        return scan_sources(root, exclude=nested, keywords=keywords)

    catalog = scan(roots[0])
    package_messages = {
        (_singular(message.id), message.context)
        for root in roots[1:]
        if root != roots[0]
        for message in scan(root)
        if message.id
    }
    for key in used_messages:
        # A package's rx.t text registers when its components are built; it is
        # the app's only where the app's own sources use it too.
        owned = (key.message, key.context) in package_messages
        if not owned or catalog.get(key.message, key.context) is not None:
            catalog.add(key.msgid, context=key.context)
    return catalog


def _singular(message_id: str | Sequence[str]) -> str:
    """The singular form of a catalog message id.

    Args:
        message_id: A message id, or a plural message's (singular, plural).

    Returns:
        The singular form.
    """
    return message_id if isinstance(message_id, str) else message_id[0]


def _read_catalog(po_path: Path, locale: str) -> Catalog:
    """A locale's catalog as its ``.po`` file holds it, or an empty one.

    Args:
        po_path: The locale's ``.po`` file path, which need not exist yet.
        locale: The locale identifier.

    Returns:
        The catalog.
    """
    return read_po_file(po_path, locale) if po_path.exists() else new_catalog(locale)


def _merged_catalog(template: Catalog, po_path: Path, locale: str) -> Catalog:
    """A locale's catalog with the template merged in, its translations kept.

    The header keeps its creation date, as ``pybabel update
    --ignore-pot-creation-date`` does: only the template records the
    extraction, so a new message touches no header line a translation tool,
    which stamps the revision date next to it, edits as well.

    Args:
        template: The freshly extracted message template.
        po_path: The locale's ``.po`` file path, which need not exist yet.
        locale: The locale identifier.

    Returns:
        The merged catalog.
    """
    catalog = _read_catalog(po_path, locale)
    catalog.update(template, update_creation_date=False)
    return catalog


def _write_catalog(catalog: Catalog, path: Path) -> None:
    """Write a catalog to a ``.po``/``.pot`` file, formatted as the app configures.

    A file the catalog would only restamp with a new creation date is left
    alone, so an extraction that changes no message changes no file.

    Args:
        catalog: The catalog to write.
        path: The destination path.
    """
    from babel.messages.pofile import write_po

    # Without a plugin, e.g. for a package's catalogs, its defaults apply.
    plugin = get_plugin(I18nPlugin) or I18nPlugin
    buffer = io.BytesIO()
    write_po(
        buffer,
        catalog,
        width=plugin.catalog_width,
        no_location=plugin.catalog_locations == "none",
        include_lineno=plugin.catalog_locations == "line",
    )
    content = buffer.getvalue()
    # The header's date is the first: a message's own line may read like one.
    if path.exists() and _CREATION_DATE_RE.sub(b"", path.read_bytes(), count=1) == (
        _CREATION_DATE_RE.sub(b"", content, count=1)
    ):
        # Nothing but the date would change.
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def merge_into_locale(template: Catalog, po_path: Path, locale: str) -> LocaleStats:
    """Merge the template into a locale catalog, preserving translations.

    Args:
        template: The freshly extracted message template.
        po_path: The locale's ``.po`` file path.
        locale: The locale identifier.

    Returns:
        Stats describing the merged catalog.
    """
    catalog = _merged_catalog(template, po_path, locale)
    _write_catalog(catalog, po_path)
    return _catalog_stats(catalog, locale)


def _catalog_stats(catalog: Catalog, locale: str) -> LocaleStats:
    """Count untranslated, fuzzy, and obsolete messages in a catalog.

    Args:
        catalog: The catalog to inspect.
        locale: The locale identifier.

    Returns:
        The computed stats.
    """
    stats = LocaleStats(locale=locale, obsolete=len(catalog.obsolete))
    for message in catalog:
        if not message.id:  # the header entry
            continue
        status = _message_status(message)
        if status == "fuzzy":
            stats.fuzzy += 1
        elif status == "left_untranslated":
            stats.left_untranslated += 1
        elif status == "missing":
            stats.missing += 1
    return stats


MessageStatus = Literal["translated", "missing", "fuzzy", "left_untranslated"]


def _message_status(message: Message) -> MessageStatus:
    """Whether a catalog entry is translated, and if not, why.

    Args:
        message: The catalog entry.

    Returns:
        ``fuzzy`` for an entry flagged for review, ``left_untranslated`` for
        one flagged read-only, ``missing`` for one lacking a form, else
        ``translated``.
    """
    if message.fuzzy:
        return "fuzzy"
    if is_left_untranslated(message):
        return "left_untranslated"
    if not is_translated(message):
        return "missing"
    return "translated"


def _incomplete_messages(catalog: Catalog) -> list[str]:
    """List a catalog's missing and fuzzy messages for the console, at most ten.

    Args:
        catalog: The catalog to inspect.

    Returns:
        One indented line per message, then a count of the ones left out.
    """
    return capped_lines(
        [
            f"    {status}: {_singular(message.id)!r}"
            + (f" (context {message.context!r})" if message.context else "")
            for message in catalog
            if message.id
            and (status := _message_status(message)) in ("missing", "fuzzy")
        ],
        "    ",
    )


def _report(stats: LocaleStats, *, is_source: bool = False) -> None:
    """Print a one-line summary for a locale.

    Args:
        stats: The locale stats to report.
        is_source: Whether this is the default locale, whose catalog holds the
            source text and is expected to have empty ``msgstr`` entries.
    """
    rest = f"{stats.obsolete} obsolete"
    if stats.left_untranslated:
        rest = f"{stats.left_untranslated} left untranslated, {rest}"
    if is_source:
        logger.info(f"  {stats.locale}: source catalog ({stats.obsolete} obsolete)")
    elif stats.incomplete:
        logger.warning(
            f"  {stats.locale}: {stats.missing} missing, {stats.fuzzy} fuzzy, {rest}"
        )
    else:
        logger.log(log.SUCCESS, f"  {stats.locale}: complete ({rest})")


def _app_source_dir() -> Path:
    """The app's Python source directory: the package holding the app module.

    Resolved from the imported app module (the dry compile imported it), so
    ``app_module_import`` and src layouts scan the real package, and an app
    whose module sits in a subpackage of a larger one (``site.web.app``)
    scans that subpackage only; falls back to ``<cwd>/<app_name>`` when the
    module cannot be found.

    Returns:
        The directory scanned for gettext calls.
    """
    config = get_config()
    module = sys.modules.get(config.module)
    if not hasattr(module, "__path__"):
        # A plain module: its package, if it has one.
        package, _, _ = config.module.rpartition(".")
        module = sys.modules.get(package) if package else module
    pkg_paths = getattr(module, "__path__", None)
    if pkg_paths:
        return Path(next(iter(pkg_paths)))
    module_file = getattr(module, "__file__", None)
    if module_file:
        return Path(module_file).parent
    return Path.cwd() / config.app_name


def _catalog_set(package: str | None) -> tuple[Path, tuple[str, ...], str | None]:
    """Where a command's catalogs are: the app's, or a package's own.

    Args:
        package: The package whose catalogs to manage, or None for the app's.

    Returns:
        The catalog directory, the locales it holds catalogs for, and the
        source locale (the app's default; a package has no source catalog).

    Raises:
        click.ClickException: If a package catalog is not named after a locale.
    """
    if package is None:
        plugin = _resolve_plugin()
        catalog_dir = Path.cwd() / plugin.catalog_dir
        return catalog_dir, tuple(plugin.locales), plugin.default_locale
    catalog_dir = _package_dir(package) / PACKAGE_CATALOG_DIR
    locales = tuple(sorted(path.stem for path in catalog_dir.glob("*.po")))
    for locale in locales:
        try:
            validate_locale(locale)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
    return catalog_dir, locales, None


def _managed_catalogs(
    package: str | None,
) -> tuple[Catalog, Path, tuple[str, ...], str | None]:
    """The catalogs a command manages, with the message template they follow.

    Args:
        package: The package whose catalogs to manage, or None for the app's.

    Returns:
        The message template, then what :func:`_catalog_set` returns.
    """
    if package is None:
        template = _extract_template()
    else:
        # Without a plugin, e.g. in the package's own repository, there are
        # no extraction keywords.
        plugin = get_plugin(I18nPlugin) or I18nPlugin
        template = scan_sources(_package_dir(package), keywords=plugin.extract_keywords)
    return template, *_catalog_set(package)


@click.group()
def i18n_cli():
    """Manage translation catalogs for the app."""


@i18n_cli.command(name="extract")
@_PACKAGE_OPTION
def extract_command(package: str | None):
    """Extract messages and update every locale's ``.po`` catalog.

    Args:
        package: The package whose catalogs to update, or None for the app's.
    """
    template, catalog_dir, locales, source_locale = _managed_catalogs(package)

    _write_catalog(template, catalog_dir / _POT_FILENAME)
    logger.info(f"Extracted {len(template)} messages.")
    if not locales:
        logger.info(
            f"No catalogs yet: create one with `reflex i18n init <locale> "
            f"--package {package}`."
        )
        return
    for locale in locales:
        _report(
            merge_into_locale(template, catalog_dir / f"{locale}.po", locale),
            is_source=locale == source_locale,
        )
    logger.log(log.SUCCESS, "Catalogs updated.")


@i18n_cli.command(name="init")
@click.argument("locale")
@_PACKAGE_OPTION
def init_command(locale: str, package: str | None):
    """Create a new ``.po`` catalog for LOCALE.

    Args:
        locale: The locale to initialize (e.g. ``de``).
        package: The package to create the catalog in, or None for the app.

    Raises:
        ClickException: If the locale is not a language tag, or the catalog
            already exists.
    """
    try:
        validate_locale(locale)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    template, catalog_dir, locales, _ = _managed_catalogs(package)
    po_path = catalog_dir / f"{locale}.po"
    if po_path.exists():
        msg = f"Catalog already exists: {po_path}. Use `reflex i18n extract`."
        raise click.ClickException(msg)

    stats = merge_into_locale(template, po_path, locale)
    logger.log(
        log.SUCCESS, f"Created {po_path} with {stats.missing} messages to translate."
    )
    if package is None and locale not in locales:
        logger.info(
            f"Add {locale!r} to I18nPlugin(locales=[...]) in rxconfig.py to ship it."
        )


@i18n_cli.command(name="check")
@_PACKAGE_OPTION
def check_command(package: str | None):
    """Fail if any non-default locale has untranslated or fuzzy messages.

    Args:
        package: The package whose catalogs to check, or None for the app's.

    Raises:
        ClickException: If a catalog is incomplete, or the package ships none.
    """
    template, catalog_dir, locales, source_locale = _managed_catalogs(package)
    if not locales:
        msg = f"{package!r} ships no catalogs in {catalog_dir}."
        raise click.ClickException(msg)

    incomplete = False
    for locale in locales:
        if locale == source_locale:
            continue
        catalog = _merged_catalog(template, catalog_dir / f"{locale}.po", locale)
        stats = _catalog_stats(catalog, locale)
        _report(stats)
        if stats.incomplete:
            incomplete = True
            for line in _incomplete_messages(catalog):
                logger.warning(line)

    if incomplete:
        msg = (
            "Some locales have untranslated or fuzzy messages: translate them, "
            "and remove a fuzzy entry's flag once its translation is right."
        )
        plugin = get_plugin(I18nPlugin)
        if plugin is not None and plugin.machine_translation is not None:
            msg += " `reflex i18n translate` drafts the missing ones."
        raise click.ClickException(msg)
    logger.log(log.SUCCESS, "All locales are complete.")


def _forms(message: Message) -> tuple[str, ...]:
    """A message's source texts: its id, and its plural if it has one.

    Args:
        message: The catalog entry.

    Returns:
        The singular, then the plural.
    """
    return (message.id,) if isinstance(message.id, str) else tuple(message.id)


@dataclasses.dataclass
class DraftStats:
    """What ``reflex i18n translate`` did to a locale's catalog."""

    locale: str
    drafted: int = 0
    # Drafts that changed a placeholder, so were left out.
    rejected: list[str] = dataclasses.field(default_factory=list)


async def draft_translations(
    catalog: Catalog,
    provider: MachineTranslationProvider,
    *,
    source: str,
    locale: str,
) -> DraftStats:
    """Fill a catalog's missing translations with machine drafts, flagged fuzzy.

    A fuzzy entry is someone's to review already and one flagged read-only is
    untranslated on purpose, so both stay as they are. A plural fills its
    first form from the singular and the others from the plural (its only
    form, in a language with one). A draft that loses or invents a placeholder
    is left out.

    Args:
        catalog: The locale's catalog, changed in place.
        provider: The machine translation provider.
        source: The language the message ids are written in.
        locale: The catalog's locale, the language to translate into.

    Returns:
        The number of drafts, and the messages whose drafts were left out.

    Raises:
        MachineTranslationError: When the provider fails, or answers with
            another number of translations than it was asked for.
    """
    entries = [
        message
        for message in catalog
        if message.id and _message_status(message) == "missing"
    ]
    texts = list(dict.fromkeys(text for message in entries for text in _forms(message)))
    stats = DraftStats(locale=locale)
    if not texts:
        return stats
    translations = await provider.translate(texts, source=source, target=locale)
    if len(translations) != len(texts):
        msg = f"Asked for {len(texts)} translations, got {len(translations)}."
        raise MachineTranslationError(msg)
    drafts = dict(zip(texts, translations, strict=True))
    for message in entries:
        forms = _forms(message)
        if not all(keeps_placeholders(text, drafts[text]) for text in forms):
            stats.rejected.append(forms[0])
            continue
        if len(forms) == 1:
            message.string = drafts[forms[0]]
        else:
            singular, plural = forms
            existing = list(message.string) if message.string else []
            existing += [""] * (catalog.num_plurals - len(existing))
            message.string = tuple(
                string
                or drafts[singular if index == 0 and len(existing) > 1 else plural]
                for index, string in enumerate(existing)
            )
        message.flags.add("fuzzy")
        stats.drafted += 1
    return stats


@i18n_cli.command(name="translate")
@click.option(
    "--locale",
    "only_locales",
    multiple=True,
    help="Draft only this locale's catalog; repeat for several. Default: all.",
)
@click.option(
    "--source",
    default=None,
    help=(
        "The language the message ids are written in. Default: the "
        "I18nPlugin's default_locale."
    ),
)
@_PACKAGE_OPTION
def translate_command(
    only_locales: tuple[str, ...], source: str | None, package: str | None
):
    """Draft the missing translations with the configured machine translation.

    Run it after ``reflex i18n extract``. The drafts are flagged fuzzy, so
    ``reflex i18n check`` fails until someone reviewed each one and removed
    its flag.

    Args:
        only_locales: The locales to draft, or all of them.
        source: The language of the message ids, or the plugin's default.
        package: The package whose catalogs to draft, or None for the app's.

    Raises:
        ClickException: If no provider is configured, a locale has no
            catalog, or the provider fails.
    """
    catalog_dir, locales, _ = _catalog_set(package)
    plugin = get_plugin(I18nPlugin)
    if plugin is None or plugin.machine_translation is None:
        msg = (
            "No machine translation configured. Add a provider as "
            "I18nPlugin(machine_translation=...) in rxconfig.py."
        )
        raise click.ClickException(msg)
    provider = plugin.machine_translation
    source = source or plugin.default_locale
    for locale in only_locales:
        if locale not in locales:
            msg = f"No catalog for {locale!r} in {catalog_dir}."
            raise click.ClickException(msg)

    targets = [locale for locale in only_locales or locales if locale != source]
    # One event loop for every locale, so a provider may keep its async client.
    if asyncio.run(_draft_catalogs(provider, catalog_dir, targets, source)):
        logger.log(
            log.SUCCESS,
            "Drafts written, flagged fuzzy: review them and remove the flag.",
        )


async def _draft_catalogs(
    provider: MachineTranslationProvider,
    catalog_dir: Path,
    locales: Sequence[str],
    source: str,
) -> int:
    """Draft and write the missing translations of each locale's catalog.

    Args:
        provider: The machine translation provider.
        catalog_dir: The directory holding the ``{locale}.po`` catalogs.
        locales: The locales to draft.
        source: The language the message ids are written in.

    Returns:
        The number of drafts written.

    Raises:
        ClickException: If the provider fails.
    """
    drafted = 0
    for locale in locales:
        po_path = catalog_dir / f"{locale}.po"
        catalog = _read_catalog(po_path, locale)
        try:
            stats = await draft_translations(
                catalog, provider, source=source, locale=locale
            )
        except MachineTranslationError as exc:
            msg = f"Machine translation into {locale!r} failed: {exc}"
            raise click.ClickException(msg) from exc
        if stats.drafted:
            _write_catalog(catalog, po_path)
        drafted += stats.drafted
        logger.info(f"  {locale}: {stats.drafted} drafted")
        for message in stats.rejected:
            logger.warning(f"    left out, it changed a placeholder: {message!r}")
    return drafted
