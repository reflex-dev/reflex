"""Tests for server-side gettext translation of dynamic content."""

import datetime
import decimal
from pathlib import Path

import pytest
from reflex_base.vars.dep_tracking import _implicit_dependency_providers
from reflex_i18n.config import I18nConfig, set_active_i18n_config
from reflex_i18n.runtime import (
    clear_translations_cache,
    current_locale,
    fallback_chain,
    format_currency,
    format_date,
    format_datetime,
    format_decimal,
    format_language,
    format_number,
    format_percent,
    format_time,
    format_weekday,
    get_locale,
    gettext,
    gettext_noop,
    match_locale,
    negotiate_locale,
    ngettext,
    pgettext,
    pgettext_noop,
    pick_translation,
    pick_translation_locale,
    translate,
    use_locale,
)


@pytest.fixture(autouse=True)
def clean_state():
    """Reset the translation cache and active config per test.

    Yields:
        None
    """
    clear_translations_cache()
    set_active_i18n_config(None)
    yield
    clear_translations_cache()
    set_active_i18n_config(None)


def _write_po(
    catalog_dir: Path, locale: str, body: str, plural: str = "(n != 1)"
) -> None:
    """Write a .po file with a two-form plural header.

    Args:
        catalog_dir: The catalog directory, created if missing.
        locale: The file's locale.
        body: The messages after the header.
        plural: The plural expression.
    """
    catalog_dir.mkdir(parents=True, exist_ok=True)
    header = (
        'msgid ""\nmsgstr ""\n'
        '"Content-Type: text/plain; charset=UTF-8\\n"\n'
        f'"Plural-Forms: nplurals=2; plural={plural};\\n"\n\n'
    )
    (catalog_dir / f"{locale}.po").write_text(header + body, encoding="utf-8")


def test_gettext_without_locale_returns_source():
    assert gettext("Hello") == "Hello"


def test_gettext_translates_active_locale(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert gettext("Hello") == "Hallo"
    assert gettext("Hello") == "Hello"


def test_use_locale_rejects_unconfigured_locale():
    set_active_i18n_config(I18nConfig(locales=["en", "de"]))
    with pytest.raises(ValueError) as exc_info, use_locale("fr"):
        pass
    assert str(exc_info.value) == (
        "Locale 'fr' is not configured. Configured locales: ['en', 'de']."
    )
    assert get_locale() is None


def test_get_locale_reports_use_locale():
    assert get_locale() is None
    with use_locale("de"):
        assert get_locale() == "de"
    assert get_locale() is None


def test_current_locale_falls_back_to_the_source_locale():
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="de"))
    assert current_locale() == "de"
    with use_locale("en"):
        assert current_locale() == "en"


def test_gettext_noop_leaves_message_untranslated(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        label = gettext_noop("Hello")
        assert label == "Hello"
        assert gettext(label) == "Hallo"


def test_gettext_reads_catalog_package_translations(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    package_dir = tmp_path / "site" / "mylib"
    package_dir.mkdir(parents=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    _write_po(tmp_path / "locales", "de", 'msgid "Save"\nmsgstr "Sichern"\n')
    _write_po(
        package_dir / "locales",
        "de",
        'msgid "Save"\nmsgstr "Speichern"\n\nmsgid "Cancel"\nmsgstr "Abbrechen"\n',
    )
    set_active_i18n_config(I18nConfig(locales=["en", "de"], catalog_packages=["mylib"]))

    with use_locale("de"):
        assert gettext("Save") == "Sichern"
        assert gettext("Cancel") == "Abbrechen"
        assert gettext("Back") == "Back"


def test_set_active_config_drops_stale_translators(tmp_path: Path, monkeypatch):
    """Re-activating a config (hot reload) picks up edited .po catalogs."""
    monkeypatch.chdir(tmp_path)
    config = I18nConfig(locales=["en", "de"], default_locale="en")
    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')
    set_active_i18n_config(config)
    with use_locale("de"):
        assert gettext("Hello") == "Hallo"

    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Servus"\n')
    set_active_i18n_config(config)
    with use_locale("de"):
        assert gettext("Hello") == "Servus"


def test_gettext_missing_translation_falls_back(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert gettext("Goodbye") == "Goodbye"


def test_ngettext_plural(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_po(
        tmp_path / "locales",
        "de",
        'msgid "{n} item"\nmsgid_plural "{n} items"\n'
        'msgstr[0] "{n} Artikel"\nmsgstr[1] "{n} Artikel"\n',
    )
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert ngettext("{n} item", "{n} items", 1) == "{n} Artikel"
        assert ngettext("{n} item", "{n} items", 3) == "{n} Artikel"


def test_partially_translated_plural_falls_back_to_the_source(
    tmp_path: Path, monkeypatch
):
    """A plural with an empty form stays untranslated, as the browser catalog keeps it."""
    monkeypatch.chdir(tmp_path)
    _write_po(
        tmp_path / "locales",
        "de",
        'msgid "{n} item"\nmsgid_plural "{n} items"\n'
        'msgstr[0] "{n} Artikel"\nmsgstr[1] ""\n',
    )
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert ngettext("{n} item", "{n} items", 1) == "{n} item"
        assert ngettext("{n} item", "{n} items", 3) == "{n} items"


def test_ngettext_without_locale():
    assert ngettext("one", "many", 1) == "one"
    assert ngettext("one", "many", 2) == "many"


@pytest.mark.parametrize("locale", [None, "de"])
def test_untranslated_plural_follows_the_default_locale_rule(
    tmp_path: Path, monkeypatch, locale: str | None
):
    # The source messages are in the default locale, so an untranslated plural
    # picks one by that locale's rule, as the client does: French treats 0 as
    # singular, unlike the English rule gettext falls back to.
    monkeypatch.chdir(tmp_path)
    _write_po(tmp_path / "locales", "de", 'msgid "Hello"\nmsgstr "Hallo"\n')
    set_active_i18n_config(I18nConfig(locales=["fr", "de"], default_locale="fr"))

    with use_locale(locale):
        assert ngettext("{n} article", "{n} articles", 0) == "{n} article"
        assert ngettext("{n} article", "{n} articles", 2) == "{n} articles"


@pytest.mark.parametrize("locale", [None, "en", "de"])
def test_unparsable_plural_rule_falls_back_to_the_generic_one(
    tmp_path: Path, monkeypatch, locale: str | None
):
    # `!==` is JS, not C: gettext cannot parse it, so the generic rule applies,
    # as on the client, rather than every lookup raising.
    monkeypatch.chdir(tmp_path)
    for code in ("en", "de"):
        _write_po(tmp_path / "locales", code, "", plural="(n !== 1)")
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale(locale):
        assert ngettext("{n} item", "{n} items", 1) == "{n} item"
        assert ngettext("{n} item", "{n} items", 2) == "{n} items"


def test_plural_rule_of_a_locale_babel_lacks_comes_from_its_catalog(
    tmp_path: Path, monkeypatch
):
    # Babel writes no Plural-Forms into the .mo for a tag it has no data for;
    # the catalog's own rule still picks the form, as on the client.
    monkeypatch.chdir(tmp_path)
    _write_po(
        tmp_path / "locales",
        "qq-ZZ",
        'msgid "{n} item"\nmsgid_plural "{n} items"\n'
        'msgstr[0] "one"\nmsgstr[1] "other"\n',
        plural="(n > 1)",
    )
    set_active_i18n_config(I18nConfig(locales=["en", "qq-ZZ"], default_locale="en"))

    with use_locale("qq-ZZ"):
        assert ngettext("{n} item", "{n} items", 0) == "one"
        assert ngettext("{n} item", "{n} items", 2) == "other"


def test_pgettext_context(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_po(
        tmp_path / "locales",
        "de",
        'msgctxt "menu"\nmsgid "Open"\nmsgstr "Öffnen"\n',
    )
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert pgettext("menu", "Open") == "Öffnen"


def test_translate_marked_messages(tmp_path: Path, monkeypatch):
    """A message pgettext_noop marks is translated in its context, others as gettext."""
    monkeypatch.chdir(tmp_path)
    _write_po(
        tmp_path / "locales",
        "de",
        'msgid "Open"\nmsgstr "Öffnen"\n\n'
        'msgctxt "status"\nmsgid "Open"\nmsgstr "Geöffnet"\n',
    )
    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))

    with use_locale("de"):
        assert [
            translate(pgettext_noop("status", "Open")),
            translate(gettext_noop("Open")),
            translate(""),
        ] == ["Geöffnet", "Öffnen", ""]


def test_negotiate_locale_exact_match():
    assert negotiate_locale("de-DE,de;q=0.9", ["en", "de"], "en") == "de"


def test_negotiate_locale_language_prefix():
    assert negotiate_locale("de-AT", ["en", "de"], "en") == "de"


def test_negotiate_locale_quality_order():
    assert negotiate_locale("fr;q=0.2,de;q=0.8", ["en", "de", "fr"], "en") == "de"


def test_negotiate_locale_falls_back_to_default():
    assert negotiate_locale("ja,ko", ["en", "de"], "en") == "en"


def test_negotiate_locale_ignores_wildcard():
    assert negotiate_locale("*", ["en", "de"], "en") == "en"


@pytest.mark.parametrize("quality", ["q=2", "q=inf", "q=nan", "q=-1", "q=x"])
def test_negotiate_locale_ignores_malformed_quality(quality: str):
    # A malformed q-value (RFC 7231 allows 0..1) must not promote its tag.
    assert negotiate_locale(f"de;{quality},fr;q=0.5", ["en", "de", "fr"], "en") == "fr"


def test_negotiate_locale_excludes_q0():
    # q=0 means "not acceptable" (RFC 7231): de must not be matched even though
    # it is supported, and negotiation falls back to the default.
    assert negotiate_locale("de;q=0", ["en", "de"], "en") == "en"
    # A q=0 locale is excluded even when it is the only supported candidate.
    assert negotiate_locale("de;q=0,fr;q=0.9", ["en", "de"], "en") == "en"


def test_negotiate_locale_quality_name_is_case_insensitive():
    # RFC 7231 parameter names are case-insensitive.
    assert negotiate_locale("de;Q=0", ["en", "de"], "en") == "en"
    assert negotiate_locale("fr;Q=0.2,de;Q=0.8", ["en", "de", "fr"], "en") == "de"


def test_format_number_localized():
    with use_locale("de"):
        assert format_number(1234567.891, max_fraction_digits=2) == "1.234.567,89"
    with use_locale("en"):
        assert format_number(1234567.891, max_fraction_digits=2) == "1,234,567.89"


def test_format_number_grouping_and_fraction_bounds():
    with use_locale("en"):
        assert format_number(1234.5, grouping=False) == "1234.5"
        assert format_number(1, min_fraction_digits=2) == "1.00"


def test_format_number_compact():
    with use_locale("en"):
        assert format_number(1200000, compact=True) == "1M"
        assert format_number(1200000, compact=True, max_fraction_digits=1) == "1.2M"
        # Decimals are formatted as-is, not via float.
        assert (
            format_number(
                decimal.Decimal("1234567.891"), compact=True, max_fraction_digits=1
            )
            == "1.2M"
        )


def test_format_decimal_is_format_number():
    assert format_decimal is format_number


def test_format_currency_localized():
    with use_locale("de"):
        assert format_currency(1234.5, "EUR") == "1.234,50\xa0€"
    with use_locale("en"):
        assert format_currency(1234.5, "EUR") == "€1,234.50"


def test_format_percent_localized():
    # Locale default digits; de keeps its non-breaking space before "%".
    with use_locale("de"):
        assert format_percent(0.5) == "50\xa0%"
    with use_locale("en"):
        assert format_percent(0.5) == "50%"


def test_format_percent_fraction_digits_preserve_affix():
    # Fraction digits apply without losing the locale's "%" spacing.
    with use_locale("de"):
        assert format_percent(0.1234, max_fraction_digits=1) == "12,3\xa0%"
    with use_locale("en"):
        assert format_percent(0.1234, max_fraction_digits=1) == "12.3%"


def test_format_currency_fraction_digits():
    with use_locale("de"):
        assert format_currency(1234.5, "EUR", max_fraction_digits=1) == "1.234,5\xa0€"
        assert format_currency(1234.5, "EUR", min_fraction_digits=3) == "1.234,500\xa0€"
    with use_locale("en"):
        assert format_currency(1234.5, "USD", min_fraction_digits=3) == "$1,234.500"


def test_format_number_preserves_native_grouping():
    # Indian grouping (lakh/crore) is preserved, not forced to Western groups.
    with use_locale("en-IN"):
        assert format_number(1234567) == "12,34,567"


def test_format_hyphenated_locale():
    # Babel needs 'en_US'; the helper normalizes '-' so BCP-47 tags work.
    with use_locale("en-US"):
        assert format_number(1234.5, max_fraction_digits=1) == "1,234.5"


def test_format_date_localized():
    day = datetime.date(2026, 3, 18)
    with use_locale("de"):
        assert format_date(day, length="long") == "18. März 2026"
    with use_locale("en"):
        assert format_date(day, length="long") == "March 18, 2026"


def test_format_time_localized():
    moment = datetime.datetime(2026, 7, 18, 14, 30)
    with use_locale("de"):
        assert format_time(moment, length="short") == "14:30"


def test_format_datetime_localized():
    moment = datetime.datetime(2026, 7, 18, 14, 30)
    with use_locale("de"):
        assert format_datetime(moment, length="short") == "18.07.26, 14:30"


def test_format_falls_back_to_default_locale_without_active():
    set_active_i18n_config(I18nConfig(locales=["de", "en"], default_locale="de"))
    # No active locale in context -> uses the configured default (de).
    assert format_number(1234.5, max_fraction_digits=1) == "1.234,5"


def test_format_falls_back_to_en_without_config():
    # No active locale and no config -> plain en-US formatting.
    assert format_number(1234.5, max_fraction_digits=1) == "1,234.5"


def test_format_functions_registered_as_locale_dependencies():
    # Importing the runtime registers the format helpers so a computed var
    # using one reformats when the locale changes (like gettext).
    from reflex_base.vars.dep_tracking import _implicit_dependency_providers

    for fn in (
        format_number,
        format_currency,
        format_percent,
        format_date,
        format_time,
        format_datetime,
    ):
        assert fn in _implicit_dependency_providers


async def test_format_computed_var_reformats_on_locale_change():
    """A format_* computed var recomputes and re-emits in the new locale.

    Exercises the full automatic path without a browser: the real module-level
    registration wires the locale dependency, and changing the locale cookie
    dirties the computed var so it is recomputed (in the new locale) and lands
    in the delta.
    """
    from reflex_i18n.state import I18nState

    import reflex as rx
    from reflex.state import State as RootState

    set_active_i18n_config(I18nConfig(locales=["en", "de"], default_locale="en"))
    # Defining a state that depends on I18nState.locale registers a permanent
    # cross-state edge on the shared I18nState class; snapshot and restore it.
    saved_deps = {k: set(v) for k, v in I18nState._var_dependencies.items()}
    saved_dirty = set(I18nState._potentially_dirty_states)
    try:

        class LocalePriceState(rx.State):
            amount: float = 1234.5

            @rx.var
            def price(self) -> str:
                """The amount formatted with at most one fraction digit.

                Returns:
                    The formatted amount.
                """
                return format_number(self.amount, max_fraction_digits=1)

        # The real (non-mocked) registration wired the locale dependency.
        deps = LocalePriceState.computed_vars["price"]._deps(objclass=LocalePriceState)
        assert deps.get(I18nState.get_full_name()) == {"locale"}

        root = RootState(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
        i18n = await root.get_state(I18nState)
        price_state = await root.get_state(LocalePriceState)

        # Cached in the default locale (en), then dirties are cleared.
        assert price_state.price == "1,234.5"
        root._clean()

        # Switching the locale dirties the computed var; it recomputes in the
        # active locale and is re-emitted in the delta.
        i18n.locale_cookie = "de"
        with use_locale("de"):
            delta = await root._get_resolved_delta()

        values = [v for substate in delta.values() for v in substate.values()]
        assert "1.234,5" in values
        assert "1,234.5" not in values
    finally:
        I18nState._var_dependencies = saved_deps
        I18nState._potentially_dirty_states = saved_dirty
        set_active_i18n_config(None)


def test_gettext_computed_var_registers_i18n_state_in_a_fresh_context():
    """A gettext computed var registers I18nState in a context the plugin has not reached.

    A second app in one process (tests, hot reload) defines its states under a
    fresh RegistrationContext before its I18nPlugin is built, while I18nState,
    imported once, is registered only in the first app's context.
    """
    from reflex_base.registry import RegistrationContext
    from reflex_i18n.state import I18nState

    import reflex as rx

    i18n_name = I18nState.get_full_name()
    saved_deps = {k: set(v) for k, v in I18nState._var_dependencies.items()}
    saved_dirty = set(I18nState._potentially_dirty_states)
    try:
        with RegistrationContext.get().fork() as ctx:
            ctx.base_states.pop(i18n_name, None)
            ctx.get_substates(rx.State).discard(I18nState)
            # Drop substate lookups cached under the outer context, as hot reload does.
            rx.State.get_class_substate.cache_clear()

            class FreshContextGreetingState(rx.State):
                @rx.var
                def greeting(self) -> str:
                    """A translated greeting.

                    Returns:
                        The greeting.
                    """
                    return gettext("Welcome")

            assert ctx.base_states[i18n_name] is I18nState
            assert I18nState in ctx.get_substates(rx.State)
            assert FreshContextGreetingState.computed_vars["greeting"]._deps(
                objclass=FreshContextGreetingState
            ) == {i18n_name: {"locale"}}
    finally:
        rx.State.get_class_substate.cache_clear()
        I18nState._var_dependencies = saved_deps
        I18nState._potentially_dirty_states = saved_dirty


def test_negotiate_locale_is_case_insensitive():
    # RFC 5646 language tags are case-insensitive; the configured spelling is
    # returned regardless of the request's casing.
    supported = ["en", "de-DE", "de-AT"]
    assert negotiate_locale("DE-at", supported, "en") == "de-AT"
    assert negotiate_locale("de-de;q=0.9", supported, "en") == "de-DE"


@pytest.mark.parametrize(
    ("requested", "supported", "expected"),
    [
        (["de"], ["en", "de"], "de"),
        (["DE-at"], ["en", "de-AT"], "de-AT"),
        (["de-AT"], ["en", "de"], "de"),
        (["de"], ["en", "de-CH", "de-AT"], "de-CH"),
        (["fr", "de"], ["en", "de"], "de"),
        (["fr"], ["en", "de"], None),
        ([], ["en"], None),
    ],
)
def test_match_locale(requested: list[str], supported: list[str], expected: str | None):
    assert match_locale(requested, supported) == expected


def test_fallback_chain_without_config():
    assert fallback_chain() == ("en",)
    assert fallback_chain("fr") == ("fr",)
    with use_locale("de"):
        assert fallback_chain() == ("de",)


def test_fallback_chain_follows_the_config():
    set_active_i18n_config(
        I18nConfig(
            locales=["de", "en", "fr"], default_locale="de", fallback_locale="en"
        )
    )
    assert fallback_chain("de") == ("de", "en", "fr")
    # Spelled like stored keys, whatever the caller's case.
    assert fallback_chain("EN") == ("en", "de", "fr")
    assert fallback_chain("PT-br") == ("pt-BR", "pt", "de", "en", "fr")
    assert fallback_chain("pt-BR") == ("pt-BR", "pt", "de", "en", "fr")
    assert fallback_chain("de-AT") == ("de-AT", "de", "en", "fr")
    assert fallback_chain() == ("de", "en", "fr")
    with use_locale("fr"):
        assert fallback_chain() == ("fr", "de", "en")


@pytest.mark.parametrize(
    ("translations", "locale", "expected"),
    [
        ({"de": "Hallo", "en": "Hello"}, "en", "en"),
        ({"de": "Hallo", "en": "Hello"}, "fr", "de"),
        ({"en": "Hello", "fr": "Bonjour"}, "it", "en"),
        ({"de-CH": "Grüezi", "en": "Hello"}, "de-AT", "de-CH"),
        ({"de": "  ", "en": "Hello"}, "de", "en"),
        ({"it": "Ciao"}, "de", "it"),
        ({"DE": "Hallo", "en": "Hello"}, "de", "DE"),
        ({}, "de", None),
    ],
)
def test_pick_translation_locale(
    translations: dict[str, str], locale: str, expected: str | None
):
    set_active_i18n_config(
        I18nConfig(
            locales=["de", "en", "fr"], default_locale="de", fallback_locale="en"
        )
    )
    assert pick_translation_locale(translations, locale) == expected
    assert pick_translation(translations, locale) == (
        None if expected is None else translations[expected]
    )


@pytest.mark.parametrize("locale", ["de-AT", "de", "en", "EN", "fr", "it"])
def test_trying_keys_along_the_fallback_chain_matches_the_picker(locale: str):
    """Exact key lookups in chain order (e.g. an SQL COALESCE) pick the same text.

    This holds when the stored keys are languages; a key with a region is found
    by the chain only if the chain names it.
    """
    set_active_i18n_config(I18nConfig(locales=["en", "de", "fr"]))
    texts = {"en": "Hello", "de": "Hallo", "fr": "Bonjour"}
    first_key = next(tag for tag in fallback_chain(locale) if tag in texts)
    assert first_key == pick_translation_locale(texts, locale)


def test_pick_translation_defaults_to_the_active_locale():
    texts = {"de": "Hallo", "en": "Hello"}
    assert pick_translation(texts) == "Hello"
    with use_locale("de"):
        assert pick_translation(texts) == "Hallo"


def test_picking_helpers_imply_the_locale_dependency():
    # Computed vars picking a text refresh when the locale changes, like gettext.
    for helper in (fallback_chain, pick_translation, pick_translation_locale):
        assert helper in _implicit_dependency_providers


def test_format_language_names_a_language_in_the_active_locale():
    assert format_language("de") == "German"
    with use_locale("de"):
        assert [format_language(tag) for tag in ("en", "pt-BR", "zh-Hant")] == [
            "Englisch",
            "Portugiesisch (Brasilien)",
            "Chinesisch (Traditionell)",
        ]
        # A language Babel does not know keeps its tag.
        assert format_language("qq") == "qq"


def test_format_weekday_names_a_weekday_in_the_active_locale():
    assert format_weekday(0) == "Monday"
    assert format_weekday(6, length="short") == "Sun"
    with use_locale("de"):
        assert [
            format_weekday(0, length=length) for length in ("long", "short", "narrow")
        ] == [
            "Montag",
            "Mo",
            "M",
        ]


def test_formatting_helpers_imply_the_locale_dependency():
    for helper in (format_language, format_weekday):
        assert helper in _implicit_dependency_providers
