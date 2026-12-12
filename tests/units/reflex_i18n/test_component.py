"""Tests for the i18n client components."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_base.components.memo import MemoComponent, MemoComponentDefinition
from reflex_base.registry import RegistrationContext
from reflex_base.utils.format import format_event_handler
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import VarData
from reflex_base.vars.function import FunctionStringVar, ReflexCallable
from reflex_i18n import (
    I18nConfig,
    I18nPlugin,
    PathPrefixRouting,
    gettext,
    language_switcher,
    memo_per_locale,
    t,
    use_locale,
)
from reflex_i18n.component import (
    _PROVIDER_PRIORITY,
    I18nProvider,
    _provider,
    hook_value,
    hook_var_data,
    runtime_or_source,
)
from reflex_i18n.config import active_i18n_config, set_active_i18n_config
from reflex_i18n.plugin import _reset_provider
from reflex_i18n.registry import clear_messages
from reflex_i18n.state import I18nState

import reflex as rx
from reflex.compiler import compiler
from reflex.state import State

CompileApp = Callable[[PathPrefixRouting | None], tuple[str, str]]


@pytest.fixture(autouse=True)
def clean_i18n() -> Iterator[None]:
    """Keep the test's plugin, messages and provider from leaking into others.

    Yields:
        None
    """
    yield
    _reset_provider()
    clear_messages()
    set_active_i18n_config(None)


@pytest.fixture
def compile_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
) -> CompileApp:
    """Compile an app translating client-side and showing the language switcher.

    Args:
        tmp_path: The app directory.
        monkeypatch: Fixture for changing the app directory.
        mocker: Fixture for configuring the app and capturing compiled code.

    Returns:
        A function compiling the app with the given plugin routing (None for
        cookie mode), returning the compiled memo modules and app root, and
        the wire name of ``I18nState.set_locale``.
    """
    monkeypatch.chdir(tmp_path)
    memos = mocker.spy(compiler, "_compile_memo_components")
    root = mocker.spy(compiler, "compile_app_root")

    def compile_(routing: PathPrefixRouting | None) -> tuple[str, str]:
        """Compile an app with a translated text and a language switcher.

        Args:
            routing: The URL routing, if any.

        Returns:
            The compiled memo and root code, and the set_locale handler name.
        """
        with RegistrationContext():
            plugin = I18nPlugin(locales=["en", "de"], routing=routing)
            config = rx.Config(app_name="i18n_test", plugins=[plugin])
            mocker.patch("reflex_base.config._get_config", return_value=config)
            app = rx.App()
            app.add_page(lambda: rx.el.div(t("Hello"), language_switcher()), route="/")
            compiler.compile_app(app, dry_run=True, use_rich=False)
            handler = format_event_handler(I18nState.event_handlers["set_locale"])
        memo_files, _, _ = memos.spy_return
        code = "".join(code for _, code in (*memo_files, root.spy_return))
        return code, handler

    return compile_


def test_cookie_mode_provider_reports_switch_to_server(compile_app: CompileApp):
    code, handler = compile_app(None)
    assert "onLocaleChange" in code
    assert f'ReflexEvent("{handler}"' in code


def test_url_routing_provider_reports_nothing(compile_app: CompileApp):
    code, _ = compile_app(PathPrefixRouting())
    assert "I18nProvider" in code
    assert "onLocaleChange" not in code


def test_provider_follows_a_newly_configured_plugin(compile_app: CompileApp):
    # An earlier app in this process (e.g. another test harness) left its
    # cookie-mode provider cached.
    compile_app(None)
    code, _ = compile_app(PathPrefixRouting())
    assert "onLocaleChange" not in code


def _provider_for(
    mocker: MockerFixture, routing: PathPrefixRouting | None
) -> I18nProvider:
    """The I18nProvider of an app with en and de and the given routing.

    Args:
        mocker: The mocker patching the config.
        routing: The URL routing, if any.

    Returns:
        The provider.
    """
    with RegistrationContext():
        plugin = I18nPlugin(locales=["en", "de"], routing=routing)
        config = rx.Config(app_name="i18n_test", plugins=[plugin])
        mocker.patch("reflex_base.config._get_config", return_value=config)
        return _provider()


def test_cookie_mode_provider_follows_the_server_locale(mocker: MockerFixture):
    assert str(_provider_for(mocker, None).server_locale) == (
        f'({State.is_hydrated!s} ? {I18nState.locale!s} : "")'
    )


def test_url_routing_provider_ignores_the_server_locale(mocker: MockerFixture):
    assert _provider_for(mocker, PathPrefixRouting()).server_locale is None


def _memo_definition(component: rx.Component) -> MemoComponentDefinition:
    """The definition of the memo a component renders.

    Args:
        component: A memo's component.

    Returns:
        The memo's definition.
    """
    assert isinstance(component, MemoComponent)
    assert component._memo_definition is not None
    return component._memo_definition


@pytest.mark.usefixtures("preserve_memo_registries")
def test_memo_per_locale_builds_one_memo_in_each_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "locales").mkdir()
    (tmp_path / "locales" / "en.po").write_text(
        'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        'msgid "Impressum"\nmsgstr "Imprint"\n',
        encoding="utf-8",
    )
    I18nPlugin(locales=["en", "de"], default_locale="de")

    @memo_per_locale
    def _site_footer() -> rx.Component:
        return rx.text(gettext("Impressum"))

    # outside a page it is the source locale's
    assert _memo_definition(_site_footer()).python_name == "site_footer_de"
    with use_locale("en"):
        footer = _site_footer()
    definition = _memo_definition(footer)
    assert definition.python_name == "site_footer_en"
    assert definition.source_module == __name__
    assert '"Imprint"' in str(definition.component.render())


@pytest.mark.usefixtures("preserve_memo_registries")
def test_memo_per_locale_needs_the_plugin_configured_first():
    def _early_footer() -> rx.Component:
        return rx.text("Impressum")

    with active_i18n_config(None), pytest.raises(RuntimeError, match="_early_footer"):
        memo_per_locale(_early_footer)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_memo_per_locale_refuses_a_locale_configured_after_it():
    I18nPlugin(locales=["de"], default_locale="de")

    @memo_per_locale
    def _late_footer() -> rx.Component:
        return rx.text("Impressum")

    I18nPlugin(locales=["en", "de"], default_locale="de")
    with use_locale("en"), pytest.raises(RuntimeError, match="'en'"):
        _late_footer()


def test_hook_var_data_calls_the_hook_inside_the_provider():
    assert hook_var_data("useLocale", "i18nLocale") == VarData(
        imports={"$/utils/i18n": [ImportVar(tag="useLocale")]},
        hooks={"const i18nLocale = useLocale()": None},
        app_wraps=((_PROVIDER_PRIORITY, _provider()),),
    )


def test_hook_value_reads_what_the_hook_binds():
    var = hook_value("i18nLocale", "useLocale", "i18nLocale")
    assert str(var) == "i18nLocale"
    assert var._get_all_var_data() == hook_var_data("useLocale", "i18nLocale")


def test_runtime_or_source_picks_the_runtime_only_with_a_plugin():
    source = FunctionStringVar.create("((tag) => tag)")
    args = ("fmtLanguage", ReflexCallable[[str], str], "useFormat", "[ fmtLanguage ]")
    with active_i18n_config(None):
        assert runtime_or_source(*args, source) is source
    with active_i18n_config(I18nConfig(locales=["en", "de"])):
        function = runtime_or_source(*args, source)
    assert str(function) == "fmtLanguage"
    assert function._get_all_var_data() == hook_var_data("useFormat", "[ fmtLanguage ]")
