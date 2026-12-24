"""Tests for reusing the unchanged items of a loop (reflex_base.compiler.foreach_cache)."""

from __future__ import annotations

import pytest
from reflex_base.compiler.foreach_cache import (
    LoopScope,
    cache_loops,
    loop_scope,
    render_loop,
    render_loop_hooks,
)
from reflex_base.compiler.templates import _RenderUtils

STATE = 'const state = useStateContext("state", ["rows", "color"])'


@pytest.mark.parametrize(
    ("signature", "hooks", "body", "expected"),
    [
        pytest.param("", [], "jsx(Row,{},item.name)", [], id="item-only"),
        pytest.param("", [STATE], "state.color+item", ["state.color"], id="field"),
        pytest.param(
            "",
            [STATE],
            "state.color+state.rows.length+state.color",
            ["state.color", "state.rows"],
            id="fields",
        ),
        pytest.param("", [STATE], 'state?.["color"]', ["state"], id="whole-state"),
        pytest.param("", [STATE], "my_state.color", [], id="longer-name"),
        pytest.param(
            "{items:itemsRxMemo, color:colorRxMemo, ...rest}, ref",
            [],
            "jsx(Row,{color:colorRxMemo,items:1,...rest,ref:ref})",
            ["colorRxMemo", "ref", "rest"],
            id="props",
        ),
        pytest.param(
            "{color = 1}", [], "jsx(Row,{},color)", None, id="props-with-default"
        ),
        pytest.param(
            "",
            ["const [addEvents, errors] = useContext(EventLoopContext);"],
            "()=>addEvents([item])",
            ["addEvents"],
            id="list-pattern",
        ),
        pytest.param(
            "",
            ["const { mode: colorMode, toggle } = useContext(Mode)"],
            "colorMode+toggle+mode",
            ["colorMode", "toggle"],
            id="object-pattern",
        ),
        pytest.param(
            "", ["const a = 1, b = useThing()"], "item+b", None, id="second-declaration"
        ),
        pytest.param("", ["let a = 1"], "item+a", None, id="reassignable"),
        pytest.param("", ["let a; var b"], "item+b", None, id="unassigned"),
        pytest.param(
            "",
            ["const {a: {b}} = useThing()"],
            "item+b",
            None,
            id="nested-pattern",
        ),
        pytest.param(
            "",
            ["const run = useCallback((e) => { const local = e; }, [])"],
            "((local)=>run(local))(item)",
            None,
            id="name-of-inner-scope",
        ),
        pytest.param(
            "",
            ["const run = useCallback((e) => { const local = e; }, [])"],
            "run(item)",
            ["run"],
            id="inner-scope-unused",
        ),
    ],
)
def test_dependencies(
    signature: str, hooks: list[str], body: str, expected: list[str] | None
) -> None:
    """A loop depends on what its body reads, or is not cached where that is unclear."""
    assert loop_scope(signature, hooks).dependencies(body) == expected


def test_uncached_loop_renders_as_a_plain_map() -> None:
    """A loop whose dependencies are unclear needs no hook."""
    scope = loop_scope("", ["let a = 1"])
    assert render_loop("rows", "item", "i", "a+item", scope) == (
        "Array.prototype.map.call(rows ?? [],((item,i)=>(a+item)))"
    )
    assert render_loop_hooks(scope) == ""


def _loop(
    iterable: str, *children: object, arg: str = "item", index: str = "i"
) -> dict:
    return {
        "iterable": None,
        "iterable_state": iterable,
        "arg_name": arg,
        "arg_index": index,
        "children": children,
    }


def _tag(name: str, *children: object, props: tuple[str, ...] = ()) -> dict:
    return {"name": name, "props": props, "children": children}


def test_only_loops_rendered_once_are_cached() -> None:
    """Loops under branches get a hook each; one inside another loop gets none."""
    scope = LoopScope({"color"}, set(), set())
    render = _tag(
        "Box",
        {
            "cond_state": "show",
            "true_value": _loop(
                "a", _tag("Row", _loop("item.cells", _tag("Cell"), arg="c", index="j"))
            ),
            "false_value": _tag("Empty"),
        },
        {
            "cond": "which",
            "match_cases": [(("1",), _loop("b", _tag("Row", props=("key:i",))))],
            "default": _loop("c", _tag("Row", props=("color:color",))),
        },
    )
    assert _RenderUtils.render(cache_loops(render, scope)) == (
        "jsx(Box,{},(show?(foreach_0(a,((item,i)=>(jsx(Row,{},"
        "Array.prototype.map.call(item.cells ?? [],((c,j)=>(jsx(Cell,{},))))))),"
        "[],false)):(jsx(Empty,{},))),(() => {\n"
        "  switch (JSON.stringify(which)) {\n"
        "    case JSON.stringify(1):\n"
        "      return foreach_1(b,((item,i)=>(jsx(Row,{key:i},))),[],true);\n"
        "      break;\n"
        "    default:\n"
        "      return foreach_2(c,((item,i)=>(jsx(Row,{color:color},))),[color],false);\n"
        "      break;\n"
        "  }\n"
        "})())"
    )
    assert render_loop_hooks(scope) == (
        "\n    const foreach_0 = useForeach()"
        "\n    const foreach_1 = useForeach()"
        "\n    const foreach_2 = useForeach()"
    )
