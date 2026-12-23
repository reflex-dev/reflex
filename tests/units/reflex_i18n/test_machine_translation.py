"""The machine translation provider interface."""

import pytest
from reflex_i18n import (
    I18nPlugin,
    MachineTranslationProvider,
    PrefixTranslationProvider,
)
from reflex_i18n.config import set_active_i18n_config
from reflex_i18n.machine_translation import keeps_placeholders


def test_the_stand_in_satisfies_the_protocol():
    assert isinstance(PrefixTranslationProvider(), MachineTranslationProvider)


async def test_the_stand_in_prefixes_the_target_language():
    assert await PrefixTranslationProvider().translate(
        ["Apple", "Pear"], source="en", target="de"
    ) == ["[de] Apple", "[de] Pear"]


def test_the_plugin_takes_a_provider():
    provider = PrefixTranslationProvider()
    try:
        assert I18nPlugin(locales=["en"]).machine_translation is None
        plugin = I18nPlugin(locales=["en", "de"], machine_translation=provider)
        assert plugin.machine_translation is provider
    finally:
        set_active_i18n_config(None)


@pytest.mark.parametrize(
    ("text", "translation", "kept"),
    [
        ("Hello, {name}!", "Hallo, {name}!", True),
        ("{count} of {total}", "{total}: {count}", True),
        ("Hello, {name}!", "Hallo, {Name}!", False),
        ("Hello, {name}!", "Hallo!", False),
        ("{n} and {n}", "{n}", False),
        ("Hello, %(name)s!", "Hallo, %(name)s!", True),
        ("Hello, %(name)s!", "Hallo, %(Name)s!", False),
        ("50 % off", "50 % Rabatt", True),
        ("Plain", "Einfach", True),
        ("{count:,} items", "{count:,} Artikel", True),
        ("{count:,} items", "{count} Artikel", False),
        ("Hello, {name!r}!", "Hallo, {name}!", False),
        ("{} of {}", "{} von {}", True),
        ("{{literal}} {name}", "{{wörtlich}} {name}", True),
        ("Hello, {name}! }", "Hallo, {name}! }", True),
        ("Hello, {name}! }", "Hallo! }", False),
        ("Hello, {name}!", "Hallo, {name}! }", False),
        ("%(share).1f%% done", "%(share).1f%% fertig", True),
        ("%(share).1f%% done", "%(share)s%% fertig", False),
        ("%(count)5d items", "%(count)d Artikel", False),
    ],
)
def test_keeps_placeholders(text: str, translation: str, kept: bool):
    assert keeps_placeholders(text, translation) is kept
