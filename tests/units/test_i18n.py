"""Tests for the reflex.i18n public API module."""

import subprocess
import sys

import pytest

import reflex as rx


def test_reflex_i18n_defers_state_registration():
    # Importing reflex.i18n must not import reflex_i18n.state (which registers
    # I18nState as a global substate); accessing the deferred names does.
    # Subprocess: the check needs a fresh interpreter with no i18n modules
    # imported yet.
    code = (
        "import sys\n"
        "import reflex.i18n\n"
        "assert 'reflex_i18n.state' not in sys.modules, 'state imported eagerly'\n"
        "assert reflex.i18n.I18nState is not None\n"
        "assert 'reflex_i18n.state' in sys.modules\n"
        "assert callable(reflex.i18n.set_locale)\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_i18n_names_leave_star_import_without_reflex_i18n():
    # reflex-i18n is optional: without it, `from reflex import *` must not
    # resolve its names, while explicit access still reports the missing package.
    code = (
        "import sys\n"
        "sys.modules['reflex_i18n'] = None\n"
        "import reflex as rx\n"
        "names = {'i18n', 't', 'gettext', 'I18nPlugin', 'set_locale'}\n"
        "assert names.isdisjoint(rx.__all__), names & set(rx.__all__)\n"
        "try:\n"
        "    rx.t\n"
        "except ImportError as e:\n"
        "    assert 'reflex-i18n' in str(e), e\n"
        "else:\n"
        "    raise AssertionError('rx.t resolved without reflex-i18n')\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_import_reflex_does_not_look_for_reflex_i18n():
    # Whether reflex-i18n is installed only matters to __all__, and finding out
    # searches sys.path, so a plain `import reflex` must not pay for it.
    code = (
        "import importlib.util\n"
        "looked_up = []\n"
        "find_spec = importlib.util.find_spec\n"
        "def spy(name, *args):\n"
        "    looked_up.append(name)\n"
        "    return find_spec(name, *args)\n"
        "importlib.util.find_spec = spy\n"
        "import reflex as rx\n"
        "assert 'reflex_i18n' not in looked_up, looked_up\n"
        "assert 't' in rx.__all__\n"
        "assert looked_up.count('reflex_i18n') == 1, looked_up\n"
        "assert 't' in rx.__all__\n"
        "assert looked_up.count('reflex_i18n') == 1, looked_up\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_i18n_names_exported_with_reflex_i18n():
    # The generated stub re-exports rx.t and rx.i18n through __all__.
    assert {"i18n", "t", "gettext", "I18nPlugin", "set_locale"} <= set(rx.__all__)


def test_reflex_i18n_exposes_server_side_helpers():
    import reflex_i18n.runtime

    import reflex.i18n

    assert reflex.i18n.use_locale is reflex_i18n.runtime.use_locale
    assert reflex.i18n.get_locale is reflex_i18n.runtime.get_locale
    assert (
        reflex.i18n.N_ is reflex.i18n.gettext_noop is reflex_i18n.runtime.gettext_noop
    )
    assert reflex.i18n.pgettext_noop is reflex_i18n.runtime.pgettext_noop
    assert reflex.i18n.translate is reflex_i18n.runtime.translate


def test_reflex_i18n_exposes_the_page_paths_key():
    import reflex.i18n

    assert reflex.i18n.PAGE_PATHS_KEY == "i18n_paths"


def test_reflex_i18n_forwards_only_the_api():
    # A forwarded __path__ would make reflex.i18n a package whose submodules
    # load reflex_i18n's a second time, registering a second I18nState.
    import reflex_i18n

    assert not hasattr(rx.i18n, "__path__")
    assert {*reflex_i18n.__all__, "_", "date", "datetime", "locale", "time"} <= set(
        dir(rx.i18n)
    )
    with pytest.raises(AttributeError) as exc_info:
        rx.i18n.does_not_exist
    assert str(exc_info.value) == (
        "module 'reflex.i18n' has no attribute 'does_not_exist'"
    )
