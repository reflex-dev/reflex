"""Tests for the Vars that call ``reflex``, the API browser code reaches Reflex through."""

from typing import cast

from reflex_base import js
from reflex_base.event import run_script
from reflex_base.registry import RegistrationContext
from reflex_base.utils import serializers
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData

import reflex as rx

REFLEX_VAR_DATA = VarData(imports={"$/utils/reflex": [ImportVar(tag="reflex")]})


class JsState(rx.State):
    """A state whose var the Vars are built with."""

    target: str = "search"


def test_rx_js_is_reflex_base_js():
    """rx.js exposes exactly the public functions of reflex_base.js."""
    assert js.__all__ == ["module", "ref"]
    assert rx.js.module is js.module
    assert rx.js.ref is js.ref


def test_ref():
    """ref() calls reflex.ref, keeps its argument's var data, and reads current."""
    search = js.ref("search")
    assert str(search) == '(reflex.ref("search"))'
    assert search._get_all_var_data() == REFLEX_VAR_DATA
    assert str(search.current.value) == '(reflex.ref("search"))?.["current"]?.["value"]'

    target = cast(Var[str], JsState.target)
    ref = js.ref(target)
    assert str(ref) == f"(reflex.ref({target!s}))"
    assert ref._get_all_var_data() == VarData.merge(
        REFLEX_VAR_DATA, target._get_all_var_data()
    )


def test_run_script_carries_the_import_into_the_page():
    """A script built on reflex carries the reflex import into the page that uses it."""
    literal = LiteralVar.create(run_script(js.ref("search")))
    assert str(literal) == (
        '(ReflexEvent("_call_function", ({ ["function"] : '
        '(() => (reflex.ref("search"))), ["callback"] : null }), ({  })))'
    )
    assert literal._get_all_var_data() == REFLEX_VAR_DATA


def test_ref_in_a_state_held_component_needs_no_optional_library():
    """A component held in state that calls reflex finds it in the default libraries.

    Such a component compiles to a module that reads its imports from
    ``window.__reflex``, which holds only the default libraries before it loads
    the optional ones its first line lists.
    """
    with RegistrationContext():
        code = serializers.serialize(
            rx.el.button(on_click=run_script(js.ref("search").current.value))
        )
    assert code == (
        "//__reflex_evaluate:[]\n"
        "const React = window.__reflex.react;\n"
        "\n"
        "const {reflex} = window.__reflex['$/utils/reflex']\n"
        "const {jsx} = window.__reflex['@emotion/react']\n"
        "const {Fragment,useEffect} = window.__reflex['react']\n"
        "const {addEvents} = window.__reflex['$/utils/context']\n"
        "const {ReflexEvent,applyEventActions,pyOr} = window.__reflex['$/utils/state']\n"
        "\n"
        "export default function MySSRComponent () {\n"
        "  \n"
        "  return (\n"
        '    (jsx("button", ({onClick:((_e) => (addEvents([(ReflexEvent("_call_function", '
        '({ ["function"] : (() => (reflex.ref("search"))?.["current"]?.["value"]), '
        '["callback"] : null }), ({  })))], [_e], ({  }))))})))\n'
        "  )\n"
        "}"
    )
