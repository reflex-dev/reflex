"""Fixtures shared by the reflex_i18n tests."""

from collections.abc import Iterator

import pytest
from reflex_i18n import I18nConfig, active_i18n_config
from reflex_i18n.config import set_active_i18n_config
from reflex_i18n.registry import clear_messages


@pytest.fixture
def clean_registry() -> Iterator[None]:
    """Isolate the message registry per test, with no i18n config active around it.

    Yields:
        None
    """
    clear_messages()
    set_active_i18n_config(None)
    yield
    clear_messages()
    set_active_i18n_config(None)


@pytest.fixture
def en_de_config() -> Iterator[I18nConfig]:
    """Activate an English source with a German translation.

    Yields:
        The active config.
    """
    with active_i18n_config(
        I18nConfig(locales=["en", "de"], default_locale="en")
    ) as config:
        assert config is not None
        yield config
