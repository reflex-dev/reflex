"""Tests for implicit computed-var dependencies (dep_tracking registry)."""

from collections.abc import Callable

import pytest
import reflex_i18n
from reflex_base.vars.base import Var
from reflex_base.vars.dep_tracking import (
    _implicit_dependency_providers,
    register_implicit_dependency,
)


@pytest.fixture(autouse=True)
def isolated_dependencies():
    """Isolate the implicit-dependency registry and framework dep edges.

    Defining a state whose computed var depends on ``I18nState.locale``
    registers a permanent cross-state edge on the shared ``I18nState`` class.
    Snapshot and restore those edges so throwaway test states do not pollute
    later tests.

    Yields:
        The registrations made on import, for tests that need the real ones.
    """
    from reflex_i18n.state import I18nState

    saved = dict(_implicit_dependency_providers)
    _implicit_dependency_providers.clear()
    saved_deps = {k: set(v) for k, v in I18nState._var_dependencies.items()}
    saved_dirty = set(I18nState._potentially_dirty_states)
    yield saved
    _implicit_dependency_providers.clear()
    _implicit_dependency_providers.update(saved)
    I18nState._var_dependencies = saved_deps
    I18nState._potentially_dirty_states = saved_dirty


def test_gettext_computed_var_gains_locale_dependency():
    from reflex_i18n import gettext as _
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((_,), lambda: I18nState.locale)
    i18n_name = I18nState.get_full_name()

    class TranslatedState(rx.State):
        name: str = ""

        @rx.var
        def greeting(self) -> str:
            """A translated greeting.

            Returns:
                The greeting.
            """
            return _("Hello")

        @rx.var
        def greeting_named(self) -> str:
            """A translated greeting followed by the name.

            Returns:
                The greeting.
            """
            return _("Hi ") + self.name

    greeting_deps = TranslatedState.computed_vars["greeting"]._deps(
        objclass=TranslatedState
    )
    assert greeting_deps.get(i18n_name) == {"locale"}

    named_deps = TranslatedState.computed_vars["greeting_named"]._deps(
        objclass=TranslatedState
    )
    assert named_deps.get(i18n_name) == {"locale"}
    assert "name" in named_deps[TranslatedState.get_full_name()]


def test_format_computed_var_gains_locale_dependency():
    from reflex_i18n import format_number
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((format_number,), lambda: I18nState.locale)
    i18n_name = I18nState.get_full_name()

    class PriceState(rx.State):
        amount: float = 0.0

        @rx.var
        def label(self) -> str:
            """The amount formatted for the active locale.

            Returns:
                The formatted amount.
            """
            return format_number(self.amount)

    deps = PriceState.computed_vars["label"]._deps(objclass=PriceState)
    assert deps.get(i18n_name) == {"locale"}
    assert "amount" in deps[PriceState.get_full_name()]


def test_get_locale_computed_var_gains_locale_dependency(
    isolated_dependencies: dict[object, Callable[[], Var | None]],
):
    # Through reflex-i18n's own registration: a getter branching on the
    # locale must recompute when it changes, like one calling gettext.
    from reflex_i18n import get_locale
    from reflex_i18n.state import I18nState

    import reflex as rx

    _implicit_dependency_providers.update(isolated_dependencies)

    class LocaleBranchState(rx.State):
        @rx.var
        def greeting(self) -> str:
            """A greeting picked by the active locale.

            Returns:
                The greeting.
            """
            return "Hallo" if get_locale() == "de" else "Hello"

    deps = LocaleBranchState.computed_vars["greeting"]._deps(objclass=LocaleBranchState)
    assert deps.get(I18nState.get_full_name()) == {"locale"}


def test_current_locale_computed_var_gains_locale_dependency(
    isolated_dependencies: dict[object, Callable[[], Var | None]],
):
    from reflex_i18n import current_locale
    from reflex_i18n.state import I18nState

    import reflex as rx

    _implicit_dependency_providers.update(isolated_dependencies)

    class CurrentLocaleBranchState(rx.State):
        @rx.var
        def greeting(self) -> str:
            """A greeting picked by the locale gettext translates into.

            Returns:
                The greeting.
            """
            return "Hallo" if current_locale() == "de" else "Hello"

    deps = CurrentLocaleBranchState.computed_vars["greeting"]._deps(
        objclass=CurrentLocaleBranchState
    )
    assert deps.get(I18nState.get_full_name()) == {"locale"}


def test_translate_computed_var_gains_locale_dependency(
    isolated_dependencies: dict[object, Callable[[], Var | None]],
):
    # A message marked with pgettext_noop and translated in a cached getter
    # must follow a locale switch, like one calling gettext.
    from reflex_i18n import pgettext_noop, translate
    from reflex_i18n.state import I18nState

    import reflex as rx

    _implicit_dependency_providers.update(isolated_dependencies)
    label = pgettext_noop("button", "Open")

    class MarkedLabelState(rx.State):
        @rx.var
        def label(self) -> str:
            """The marked label in the active locale.

            Returns:
                The label.
            """
            return translate(label)

    deps = MarkedLabelState.computed_vars["label"]._deps(objclass=MarkedLabelState)
    assert deps.get(I18nState.get_full_name()) == {"locale"}


def test_no_registration_no_extra_dependency():
    import reflex as rx

    class PlainState(rx.State):
        n: int = 0

        @rx.var
        def doubled(self) -> int:
            """Twice n.

            Returns:
                The doubled value.
            """
            return self.n * 2

    deps = PlainState.computed_vars["doubled"]._deps(objclass=PlainState)
    assert deps == {PlainState.get_full_name(): {"n"}}


def test_provider_returning_none_adds_nothing():
    import reflex as rx

    def marker() -> str:
        """A function registered with a provider that adds no dependency.

        Returns:
            A constant.
        """
        return "x"

    register_implicit_dependency((marker,), lambda: None)

    class UsesMarker(rx.State):
        @rx.var
        def value(self) -> str:
            """The marker's value.

            Returns:
                The value.
            """
            return marker()

    deps = UsesMarker.computed_vars["value"]._deps(objclass=UsesMarker)
    assert deps == {}


def test_helper_method_recursion_detects_dependency():
    from reflex_i18n import gettext as _
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((_,), lambda: I18nState.locale)
    i18n_name = I18nState.get_full_name()

    class HelperState(rx.State):
        @rx.var
        def label(self) -> str:
            """A translation from a private helper method.

            Returns:
                The translated label.
            """
            return self._translated()

        def _translated(self) -> str:
            """A translation.

            Returns:
                The translated label.
            """
            return _("Save")

    deps = HelperState.computed_vars["label"]._deps(objclass=HelperState)
    assert deps.get(i18n_name) == {"locale"}


def test_inline_imported_helper_gains_locale_dependency():
    from reflex_i18n import gettext
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((gettext,), lambda: I18nState.locale)

    class InlineImportState(rx.State):
        @rx.var
        def greeting(self) -> str:
            """A translated greeting.

            Returns:
                The greeting.
            """
            from reflex_i18n import gettext as _

            return _("Hello")

    deps = InlineImportState.computed_vars["greeting"]._deps(objclass=InlineImportState)
    assert deps.get(I18nState.get_full_name()) == {"locale"}


def test_helper_after_an_inline_import_gains_locale_dependency():
    from reflex_i18n import gettext as _
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((_,), lambda: I18nState.locale)

    class ImportThenTranslateState(rx.State):
        @rx.var
        def today(self) -> str:
            """Today's date in a translated sentence.

            Returns:
                The sentence.
            """
            import datetime

            return _("Today: {day}").format(day=datetime.date.today())

        @rx.var
        def code(self) -> str:
            """A translation followed by two imported constants.

            Returns:
                The code.
            """
            from string import ascii_letters as letters
            from string import digits

            return reflex_i18n.gettext("Code") + letters[0] + digits[0]

    for name in ("today", "code"):
        deps = ImportThenTranslateState.computed_vars[name]._deps(
            objclass=ImportThenTranslateState
        )
        assert deps.get(I18nState.get_full_name()) == {"locale"}, name


def test_combined_load_helper_gains_locale_dependency():
    # Python 3.13+ fuses consecutive LOAD_FASTs; a helper passed as a value
    # next to `self` (or any local) arrives in a combined opcode.
    from reflex_i18n import gettext
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((gettext,), lambda: I18nState.locale)

    class CombinedLoadState(rx.State):
        tags: list[str] = []

        @rx.var
        def translated_tags(self) -> str:
            """Every tag translated.

            Returns:
                The translated tags.
            """
            from reflex_i18n import gettext as _

            return ", ".join(map(_, self.tags))

        @rx.var
        def translated_first(self) -> str:
            """The first tag translated.

            Returns:
                The translated tag.
            """
            from reflex_i18n import gettext as _

            items = self.tags
            return next(map(_, items), "")

    i18n_name = I18nState.get_full_name()
    own_name = CombinedLoadState.get_full_name()

    deps = CombinedLoadState.computed_vars["translated_tags"]._deps(
        objclass=CombinedLoadState
    )
    assert deps.get(i18n_name) == {"locale"}
    assert "tags" in deps[own_name]

    # The helper fused with an untracked plain local (not `self`).
    first_deps = CombinedLoadState.computed_vars["translated_first"]._deps(
        objclass=CombinedLoadState
    )
    assert first_deps.get(i18n_name) == {"locale"}


def test_module_qualified_helper_gains_locale_dependency():
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((reflex_i18n.format_number,), lambda: I18nState.locale)

    class QualifiedState(rx.State):
        amount: float = 0.0

        @rx.var
        def via_global_module(self) -> str:
            """The amount formatted through a module global.

            Returns:
                The formatted amount.
            """
            return reflex_i18n.format_number(self.amount)

        @rx.var
        def via_closure_module_chain(self) -> str:
            """The amount formatted through a submodule of a closure variable.

            Returns:
                The formatted amount.
            """
            return rx.i18n.format_number(self.amount)

        @rx.var
        def via_inline_import(self) -> str:
            """The amount formatted through an inline import.

            Returns:
                The formatted amount.
            """
            import reflex_i18n as i18n

            return i18n.format_number(self.amount)

    i18n_name = I18nState.get_full_name()
    for name in ("via_global_module", "via_closure_module_chain", "via_inline_import"):
        deps = QualifiedState.computed_vars[name]._deps(objclass=QualifiedState)
        assert deps.get(i18n_name) == {"locale"}, name
        assert "amount" in deps[QualifiedState.get_full_name()], name


def test_nested_function_helper_gains_locale_dependency():
    from reflex_i18n import gettext as _
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((_,), lambda: I18nState.locale)

    class NestedState(rx.State):
        tags: list[str] = []

        @rx.var
        def via_lambda_closure(self) -> str:
            """Every tag translated by a lambda reaching gettext through the closure.

            Returns:
                The translated tags.
            """
            return ", ".join(map(lambda tag: _(tag), self.tags))  # noqa: C417

        @rx.var
        def via_lambda_global(self) -> str:
            """Every tag translated by a lambda reaching gettext through its globals.

            Returns:
                The translated tags.
            """
            return ", ".join(map(lambda tag: reflex_i18n.gettext(tag), self.tags))  # noqa: C417

    i18n_name = I18nState.get_full_name()
    for name in ("via_lambda_closure", "via_lambda_global"):
        deps = NestedState.computed_vars[name]._deps(objclass=NestedState)
        assert deps.get(i18n_name) == {"locale"}, name
        assert "tags" in deps[NestedState.get_full_name()], name


def _translated_label(text: str) -> str:
    """Translate a label, as an app's own helper function would.

    Args:
        text: The source text.

    Returns:
        The translated label.
    """
    return reflex_i18n.gettext(text)


def _labelled(text: str) -> str:
    """Translate a label through another helper.

    Args:
        text: The source text.

    Returns:
        The translated label, prefixed.
    """
    return "> " + _translated_label(text)


def _countdown(text: str, n: int) -> str:
    """Translate a label from a helper that calls itself.

    Args:
        text: The source text.
        n: How many more times to recurse.

    Returns:
        The translated label.
    """
    return _countdown(text, n - 1) if n else reflex_i18n.gettext(text)


def _unscannable(text: str) -> str:
    """A helper whose relative import the dependency scan cannot resolve.

    Args:
        text: The source text.

    Returns:
        The text.
    """
    from .helpers import write_po  # noqa: F401

    return text


def _make_label(translate: Callable[[str], str]) -> Callable[[str], str]:
    """Build a label helper around a translation function.

    Args:
        translate: Turns the source text into the label.

    Returns:
        The helper, a closure over ``translate``.
    """

    def label(text: str) -> str:
        return translate(text)

    return label


# One factory's closures share their code, but only the second translates.
_plain_label = _make_label(str)
_gettext_label = _make_label(reflex_i18n.gettext)


def test_module_level_helper_function_gains_locale_dependency():
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((reflex_i18n.gettext,), lambda: I18nState.locale)

    class FunctionHelperState(rx.State):
        raw: str = "Welcome"

        @rx.var
        def via_helper(self) -> str:
            """A translation from a module-level helper function.

            Returns:
                The translated text.
            """
            return _translated_label(self.raw)

        @rx.var
        def via_helper_chain(self) -> str:
            """A translation from a helper that calls another helper.

            Returns:
                The translated text.
            """
            return _labelled(self.raw)

        @rx.var
        def via_recursive_helper(self) -> str:
            """A translation from a helper that calls itself.

            Returns:
                The translated text.
            """
            return _countdown(self.raw, 2)

        @rx.var
        def via_unscannable_helper(self) -> str:
            """Text from a helper the scan cannot read, which implies no locale.

            Returns:
                The text.
            """
            return _unscannable(self.raw)

        @rx.var
        def via_closures_of_one_factory(self) -> str:
            """A translation from the second of two closures sharing their code.

            Returns:
                The plain and the translated text.
            """
            return _plain_label(self.raw) + _gettext_label(self.raw)

    i18n_name = I18nState.get_full_name()
    state_name = FunctionHelperState.get_full_name()
    translated = {i18n_name: {"locale"}, state_name: {"raw"}}
    deps = {
        name: FunctionHelperState.computed_vars[name]._deps(
            objclass=FunctionHelperState
        )
        for name in (
            "via_helper",
            "via_helper_chain",
            "via_recursive_helper",
            "via_unscannable_helper",
            "via_closures_of_one_factory",
        )
    }
    assert deps == {
        "via_helper": translated,
        "via_helper_chain": translated,
        "via_recursive_helper": translated,
        "via_unscannable_helper": {state_name: {"raw"}},
        "via_closures_of_one_factory": translated,
    }


def _render_label(state: object, text: str) -> str:
    """A helper that takes the state as a value and does not translate.

    Args:
        state: The state.
        text: The text.

    Returns:
        The text.
    """
    return text


def test_helper_after_the_state_as_a_value_gains_locale_dependency():
    from reflex_i18n import gettext
    from reflex_i18n.state import I18nState

    import reflex as rx

    register_implicit_dependency((gettext,), lambda: I18nState.locale)

    class StateArgumentState(rx.State):
        raw: str = "Welcome"

        @rx.var
        def via_closure(self) -> str:
            """A translation passed on next to the state.

            Returns:
                The translated text.
            """
            return _render_label(self, gettext("Hello"))

        @rx.var
        def via_module(self) -> str:
            """A translation through a module, passed on next to the state.

            Returns:
                The translated text.
            """
            return _render_label(self, reflex_i18n.gettext("Hello"))

        @rx.var
        def via_module_then_attribute(self) -> str:
            """A translation passed on next to the state, then one of its vars.

            Returns:
                The translated text and the var.
            """
            return _render_label(self, reflex_i18n.gettext("Hello")) + self.raw

    i18n_name = I18nState.get_full_name()
    for name in ("via_closure", "via_module"):
        deps = StateArgumentState.computed_vars[name]._deps(objclass=StateArgumentState)
        assert deps.get(i18n_name) == {"locale"}, name
    deps = StateArgumentState.computed_vars["via_module_then_attribute"]._deps(
        objclass=StateArgumentState
    )
    assert deps == {
        i18n_name: {"locale"},
        StateArgumentState.get_full_name(): {"raw"},
    }
