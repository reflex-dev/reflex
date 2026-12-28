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
        pytest.param(
            "",
            ["const {a = 1, b} = useThing()"],
            "item+b",
            None,
            id="pattern-with-default",
        ),
        pytest.param(
            "",
            ["const {a: {c} = {}, b} = useThing()"],
            "item+b",
            None,
            id="nested-pattern-with-default",
        ),
        pytest.param(
            "", ["const größe = 1, élan = 2"], "item+élan", None, id="non-ascii"
        ),
        pytest.param(
            "", [STATE], "(élan)=>item+state.color", ["state.color"], id="other-names"
        ),
        pytest.param("", [STATE], "state.élan", ["state.élan"], id="non-ascii-field"),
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
    scope = loop_scope(signature, hooks)
    code = render_loop("rows", "item", "i", body, scope)
    if expected is None:
        assert code == f"Array.prototype.map.call(rows ?? [],((item,i)=>({body})))"
    else:
        assert code.partition(",[")[2] == f"{','.join(expected)}],false)"


def test_index_with_a_non_ascii_name_is_noticed() -> None:
    """An item that shows its index is not moved to another place as it is."""
    scope = loop_scope("", [])
    assert render_loop("rows", "item", "índice", "item+índice", scope) == (
        "foreach_0(rows,foreach_0_body_(),[],true)"
    )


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
    # The third hook gets another name than the one that the scope has.
    scope = LoopScope(
        {"state", "theme", "foreach_2"}, set(), {"state", "theme"}, "Memo"
    )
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
            "default": _loop("c", _tag("Row", props=("...state", "big:theme.big"))),
        },
    )
    assert _RenderUtils.render(cache_loops(render, scope)) == (
        "jsx(Box,{},(show?(foreach_0(a,foreach_0_body_Memo(),[],false))"
        ":(jsx(Empty,{},))),(() => {\n"
        "  switch (JSON.stringify(which)) {\n"
        "    case JSON.stringify(1):\n"
        "      return foreach_1(b,foreach_1_body_Memo(),[],true);\n"
        "      break;\n"
        "    default:\n"
        "      return foreach_3(c,foreach_3_body_Memo(state,{big:theme.big}),"
        "[state,theme.big],false);\n"
        "      break;\n"
        "  }\n"
        "})())"
    )
    assert render_loop_hooks(scope) == (
        "\n    const foreach_0 = useForeach()"
        "\n    const foreach_1 = useForeach()"
        "\n    const foreach_3 = useForeach()"
    )
    assert scope.functions == [
        (
            "\nconst foreach_0_body_Memo = () => ((item,i)=>(jsx(Row,{},"
            "Array.prototype.map.call(item.cells ?? [],((c,j)=>(jsx(Cell,{},)))))));\n"
        ),
        "\nconst foreach_1_body_Memo = () => ((item,i)=>(jsx(Row,{key:i},)));\n",
        (
            "\nconst foreach_3_body_Memo = (state,theme) => "
            "((item,i)=>(jsx(Row,{...state,big:theme.big},)));\n"
        ),
    ]
