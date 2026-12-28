"""Integration tests for var operations."""

import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def VarOperations():
    """App with var operations."""
    from typing import TypedDict

    import pydantic
    from reflex_base.vars.base import LiteralVar
    from reflex_base.vars.sequence import ArrayVar

    import reflex as rx

    class Object(pydantic.BaseModel):
        name: str = "hello"
        optional_none: str | None = None
        optional_str: str | None = "hello"

    class Person(TypedDict):
        name: str
        age: int

    class VarOperationState(rx.State):
        int_var1: rx.Field[int] = rx.field(10)
        int_var2: rx.Field[int] = rx.field(5)
        int_var3: rx.Field[int] = rx.field(7)
        match_selector: rx.Field[int] = rx.field(2)
        float_var1: rx.Field[float] = rx.field(10.5)
        float_var2: rx.Field[float] = rx.field(5.5)
        long_float: rx.Field[float] = rx.field(13212312312.1231231)
        half_float: rx.Field[float] = rx.field(2.5)
        list1: rx.Field[list] = rx.field([1, 2])
        list2: rx.Field[list] = rx.field([3, 4])
        list3: rx.Field[list] = rx.field(["first", "second", "third"])
        list4: rx.Field[list] = rx.field([Object(name="obj_1"), Object(name="obj_2")])
        optional_list: rx.Field[list | None] = rx.field(None)
        optional_dict: rx.Field[dict[str, str] | None] = rx.field(None)
        optional_list_value: rx.Field[list[str] | None] = rx.field(["red", "yellow"])
        optional_dict_value: rx.Field[dict[str, str] | None] = rx.field({"name": "red"})
        optional_str: rx.Field[str | None] = rx.field(None)
        optional_str_value: rx.Field[str | None] = rx.field("Some Text")
        str_var1: rx.Field[str] = rx.field("first")
        str_var2: rx.Field[str] = rx.field("second")
        str_var3: rx.Field[str] = rx.field("ThIrD")
        str_var4: rx.Field[str] = rx.field("a long string")
        str_var5: rx.Field[str] = rx.field(" spaced ")
        str_var6: rx.Field[str] = rx.field("-^[a]^-stripped-^[a]^-")
        strip_chars: rx.Field[str] = rx.field("-^[]a")
        dict1: rx.Field[dict[int, int]] = rx.field({1: 2})
        dict2: rx.Field[dict[int, int]] = rx.field({3: 4})
        html_str: rx.Field[str] = rx.field("<div>hello</div>")
        people: rx.Field[list[Person]] = rx.field([
            {"name": "Alice", "age": 30},
            {"name": "Bob", "age": 25},
        ])
        obj: rx.Field[Object] = rx.field(Object())

    def same_param_names_row(row: rx.Var[str], row_index: rx.Var[int]) -> rx.Component:
        """Render a row with a loop that reuses the outer loop's parameter names.

        Args:
            row: The item of the outer loop.
            row_index: The index of the outer loop.

        Returns:
            The inner loop.
        """
        return rx.foreach(
            ["c", "d"],
            lambda item, index: rx.text(row, row_index, item, index, as_="p"),
        )

    app = rx.App()

    @rx.memo
    def memo_comp(
        list1: rx.Var[list[int]], int_var1: rx.Var[int], id: rx.Var[str]
    ) -> rx.Component:
        return rx.text(list1, int_var1, id=id)

    @rx.memo
    def memo_comp_nested(int_var2: rx.Var[int], id: rx.Var[str]) -> rx.Component:
        return memo_comp(list1=rx.Var.create([3, 4]), int_var1=int_var2, id=id)

    @app.add_page
    def index():
        return rx.vstack(
            None,  # Testing that None doesn't break everything
            rx.el.input(
                id="token",
                value=VarOperationState.router.session.client_token,
                is_read_only=True,
            ),
            # INT INT
            rx.text(
                VarOperationState.int_var1 + VarOperationState.int_var2,
                id="int_add_int",
            ),
            rx.text(
                VarOperationState.int_var1 * VarOperationState.int_var2,
                id="int_mult_int",
            ),
            rx.text(
                VarOperationState.int_var1 - VarOperationState.int_var2,
                id="int_sub_int",
            ),
            rx.text(
                VarOperationState.int_var1**VarOperationState.int_var2,
                id="int_exp_int",
            ),
            rx.text(
                VarOperationState.int_var1 / VarOperationState.int_var2,
                id="int_div_int",
            ),
            rx.text(
                VarOperationState.int_var1 // VarOperationState.int_var3,
                id="int_floor_int",
            ),
            rx.text(
                VarOperationState.int_var1 % VarOperationState.int_var2,
                id="int_mod_int",
            ),
            rx.text(
                VarOperationState.int_var1 | VarOperationState.int_var2,
                id="int_or_int",
            ),
            rx.text(
                (VarOperationState.int_var1 > VarOperationState.int_var2).to_string(),
                id="int_gt_int",
            ),
            rx.text(
                (VarOperationState.int_var1 < VarOperationState.int_var2).to_string(),
                id="int_lt_int",
            ),
            rx.text(
                (VarOperationState.int_var1 >= VarOperationState.int_var2).to_string(),
                id="int_gte_int",
            ),
            rx.text(
                (VarOperationState.int_var1 <= VarOperationState.int_var2).to_string(),
                id="int_lte_int",
            ),
            rx.text(
                VarOperationState.int_var1 & VarOperationState.int_var2,
                id="int_and_int",
            ),
            rx.text(
                (VarOperationState.int_var1 | VarOperationState.int_var2).to_string(),
                id="int_or_int",
            ),
            rx.text(
                (VarOperationState.int_var1 == VarOperationState.int_var2).to_string(),
                id="int_eq_int",
            ),
            rx.text(
                (VarOperationState.int_var1 != VarOperationState.int_var2).to_string(),
                id="int_neq_int",
            ),
            # INT FLOAT OR FLOAT INT
            rx.text(
                VarOperationState.float_var1 + VarOperationState.int_var2,
                id="float_add_int",
            ),
            rx.text(
                VarOperationState.float_var1 * VarOperationState.int_var2,
                id="float_mult_int",
            ),
            rx.text(
                VarOperationState.float_var1 - VarOperationState.int_var2,
                id="float_sub_int",
            ),
            rx.text(
                VarOperationState.float_var1**VarOperationState.int_var2,
                id="float_exp_int",
            ),
            rx.text(
                VarOperationState.float_var1 / VarOperationState.int_var2,
                id="float_div_int",
            ),
            rx.text(
                VarOperationState.float_var1 // VarOperationState.int_var3,
                id="float_floor_int",
            ),
            rx.text(
                VarOperationState.float_var1 % VarOperationState.int_var2,
                id="float_mod_int",
            ),
            rx.text(
                (VarOperationState.float_var1 > VarOperationState.int_var2).to_string(),
                id="float_gt_int",
            ),
            rx.text(
                (VarOperationState.float_var1 < VarOperationState.int_var2).to_string(),
                id="float_lt_int",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 >= VarOperationState.int_var2
                ).to_string(),
                id="float_gte_int",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 <= VarOperationState.int_var2
                ).to_string(),
                id="float_lte_int",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 == VarOperationState.int_var2
                ).to_string(),
                id="float_eq_int",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 != VarOperationState.int_var2
                ).to_string(),
                id="float_neq_int",
            ),
            rx.text(
                (VarOperationState.float_var1 & VarOperationState.int_var2).to_string(),
                id="float_and_int",
            ),
            rx.text(
                (VarOperationState.float_var1 | VarOperationState.int_var2).to_string(),
                id="float_or_int",
            ),
            # INT, DICT
            rx.text(
                (VarOperationState.int_var1 | VarOperationState.dict1).to_string(),
                id="int_or_dict",
            ),
            rx.text(
                (VarOperationState.int_var1 & VarOperationState.dict1).to_string(),
                id="int_and_dict",
            ),
            rx.text(
                (VarOperationState.int_var1 == VarOperationState.dict1).to_string(),
                id="int_eq_dict",
            ),
            rx.text(
                (VarOperationState.int_var1 != VarOperationState.dict1).to_string(),
                id="int_neq_dict",
            ),
            # FLOAT FLOAT
            rx.text(
                VarOperationState.float_var1 + VarOperationState.float_var2,
                id="float_add_float",
            ),
            rx.text(
                VarOperationState.float_var1 * VarOperationState.float_var2,
                id="float_mult_float",
            ),
            rx.text(
                VarOperationState.float_var1 - VarOperationState.float_var2,
                id="float_sub_float",
            ),
            rx.text(
                VarOperationState.float_var1**VarOperationState.float_var2,
                id="float_exp_float",
            ),
            rx.text(
                VarOperationState.float_var1 / VarOperationState.float_var2,
                id="float_div_float",
            ),
            rx.text(
                VarOperationState.float_var1 // VarOperationState.float_var2,
                id="float_floor_float",
            ),
            rx.text(
                VarOperationState.float_var1 % VarOperationState.float_var2,
                id="float_mod_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 > VarOperationState.float_var2
                ).to_string(),
                id="float_gt_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 < VarOperationState.float_var2
                ).to_string(),
                id="float_lt_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 >= VarOperationState.float_var2
                ).to_string(),
                id="float_gte_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 <= VarOperationState.float_var2
                ).to_string(),
                id="float_lte_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 == VarOperationState.float_var2
                ).to_string(),
                id="float_eq_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 != VarOperationState.float_var2
                ).to_string(),
                id="float_neq_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 & VarOperationState.float_var2
                ).to_string(),
                id="float_and_float",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 | VarOperationState.float_var2
                ).to_string(),
                id="float_or_float",
            ),
            # FLOAT STR
            rx.text(
                VarOperationState.float_var1 | VarOperationState.str_var1,
                id="float_or_str",
            ),
            rx.text(
                VarOperationState.float_var1 & VarOperationState.str_var1,
                id="float_and_str",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 == VarOperationState.str_var1
                ).to_string(),
                id="float_eq_str",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 != VarOperationState.str_var1
                ).to_string(),
                id="float_neq_str",
            ),
            # FLOAT LIST
            rx.text(
                (VarOperationState.float_var1 | VarOperationState.list1).to_string(),
                id="float_or_list",
            ),
            rx.text(
                (VarOperationState.float_var1 & VarOperationState.list1).to_string(),
                id="float_and_list",
            ),
            rx.text(
                (VarOperationState.float_var1 == VarOperationState.list1).to_string(),
                id="float_eq_list",
            ),
            rx.text(
                (VarOperationState.float_var1 != VarOperationState.list1).to_string(),
                id="float_neq_list",
            ),
            # FLOAT DICT
            rx.text(
                (VarOperationState.float_var1 | VarOperationState.dict1).to_string(),
                id="float_or_dict",
            ),
            rx.text(
                (VarOperationState.float_var1 & VarOperationState.dict1).to_string(),
                id="float_and_dict",
            ),
            rx.text(
                (VarOperationState.float_var1 == VarOperationState.dict1).to_string(),
                id="float_eq_dict",
            ),
            rx.text(
                (VarOperationState.float_var1 != VarOperationState.dict1).to_string(),
                id="float_neq_dict",
            ),
            # STR STR
            rx.text(
                VarOperationState.str_var1 + VarOperationState.str_var2,
                id="str_add_str",
            ),
            rx.text(
                (VarOperationState.str_var1 > VarOperationState.str_var2).to_string(),
                id="str_gt_str",
            ),
            rx.text(
                (VarOperationState.str_var1 < VarOperationState.str_var2).to_string(),
                id="str_lt_str",
            ),
            rx.text(
                (VarOperationState.str_var1 >= VarOperationState.str_var2).to_string(),
                id="str_gte_str",
            ),
            rx.text(
                (VarOperationState.str_var1 <= VarOperationState.str_var2).to_string(),
                id="str_lte_str",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 == VarOperationState.float_var2
                ).to_string(),
                id="str_eq_str",
            ),
            rx.text(
                (
                    VarOperationState.float_var1 != VarOperationState.float_var2
                ).to_string(),
                id="str_neq_str",
            ),
            rx.text(
                VarOperationState.str_var1.contains("fir").to_string(),
                id="str_contains",
            ),
            rx.text(
                VarOperationState.str_var1 | VarOperationState.str_var1,
                id="str_or_str",
            ),
            rx.text(
                VarOperationState.str_var1 & VarOperationState.str_var2,
                id="str_and_str",
            ),
            # STR, INT
            rx.text(
                VarOperationState.str_var1 * VarOperationState.int_var2,
                id="str_mult_int",
            ),
            rx.text(
                VarOperationState.str_var1 & VarOperationState.int_var2,
                id="str_and_int",
            ),
            rx.text(
                VarOperationState.str_var1 | VarOperationState.int_var2,
                id="str_or_int",
            ),
            rx.text(
                (VarOperationState.str_var1 == VarOperationState.int_var1).to_string(),
                id="str_eq_int",
            ),
            rx.text(
                (VarOperationState.str_var1 != VarOperationState.int_var1).to_string(),
                id="str_neq_int",
            ),
            # STR, LIST
            rx.text(
                VarOperationState.str_var1 | VarOperationState.list1,
                id="str_or_list",
            ),
            rx.text(
                (VarOperationState.str_var1 & VarOperationState.list1).to_string(),
                id="str_and_list",
            ),
            rx.text(
                (VarOperationState.str_var1 == VarOperationState.list1).to_string(),
                id="str_eq_list",
            ),
            rx.text(
                (VarOperationState.str_var1 != VarOperationState.list1).to_string(),
                id="str_neq_list",
            ),
            # STR, DICT
            rx.text(
                VarOperationState.str_var1 | VarOperationState.dict1,
                id="str_or_dict",
            ),
            rx.text(
                (VarOperationState.str_var1 & VarOperationState.dict1).to_string(),
                id="str_and_dict",
            ),
            rx.text(
                (VarOperationState.str_var1 == VarOperationState.dict1).to_string(),
                id="str_eq_dict",
            ),
            rx.text(
                (VarOperationState.str_var1 != VarOperationState.dict1).to_string(),
                id="str_neq_dict",
            ),
            # LIST, LIST
            rx.text(
                (VarOperationState.list1 + VarOperationState.list2).to_string(),
                id="list_add_list",
            ),
            rx.text(
                (VarOperationState.list1 & VarOperationState.list2).to_string(),
                id="list_and_list",
            ),
            rx.text(
                (VarOperationState.list1 | VarOperationState.list2).to_string(),
                id="list_or_list",
            ),
            rx.text(
                (VarOperationState.list1 > VarOperationState.list2).to_string(),
                id="list_gt_list",
            ),
            rx.text(
                (VarOperationState.list1 < VarOperationState.list2).to_string(),
                id="list_lt_list",
            ),
            rx.text(
                (VarOperationState.list1 >= VarOperationState.list2).to_string(),
                id="list_gte_list",
            ),
            rx.text(
                (VarOperationState.list1 <= VarOperationState.list2).to_string(),
                id="list_lte_list",
            ),
            rx.text(
                (VarOperationState.list1 == VarOperationState.list2).to_string(),
                id="list_eq_list",
            ),
            rx.text(
                (VarOperationState.list1 != VarOperationState.list2).to_string(),
                id="list_neq_list",
            ),
            rx.text(
                VarOperationState.list1.contains(1).to_string(),
                id="list_contains",
            ),
            rx.text(VarOperationState.list4.pluck("name").to_string(), id="list_pluck"),
            rx.text(VarOperationState.list1.reverse().to_string(), id="list_reverse"),
            # LIST, INT
            rx.text(
                (VarOperationState.list1 * VarOperationState.int_var2).to_string(),
                id="list_mult_int",
            ),
            rx.text(
                (VarOperationState.list1 | VarOperationState.int_var1).to_string(),
                id="list_or_int",
            ),
            rx.text(
                (VarOperationState.list1 & VarOperationState.int_var1).to_string(),
                id="list_and_int",
            ),
            rx.text(
                (VarOperationState.list1 == VarOperationState.int_var1).to_string(),
                id="list_eq_int",
            ),
            rx.text(
                (VarOperationState.list1 != VarOperationState.int_var1).to_string(),
                id="list_neq_int",
            ),
            # LIST, DICT
            rx.text(
                (VarOperationState.list1 | VarOperationState.dict1).to_string(),
                id="list_or_dict",
            ),
            rx.text(
                (VarOperationState.list1 & VarOperationState.dict1).to_string(),
                id="list_and_dict",
            ),
            rx.text(
                (VarOperationState.list1 == VarOperationState.dict1).to_string(),
                id="list_eq_dict",
            ),
            rx.text(
                (VarOperationState.list1 != VarOperationState.dict1).to_string(),
                id="list_neq_dict",
            ),
            # DICT, DICT
            rx.text(
                (VarOperationState.dict1 | VarOperationState.dict2).to_string(),
                id="dict_or_dict",
            ),
            rx.text(
                (VarOperationState.dict1 & VarOperationState.dict2).to_string(),
                id="dict_and_dict",
            ),
            rx.text(
                (VarOperationState.dict1 == VarOperationState.dict2).to_string(),
                id="dict_eq_dict",
            ),
            rx.text(
                (VarOperationState.dict1 != VarOperationState.dict2).to_string(),
                id="dict_neq_dict",
            ),
            rx.text(
                VarOperationState.dict1.contains(1).to_string(),
                id="dict_contains",
            ),
            rx.text(VarOperationState.str_var3.lower(), id="str_lower"),
            rx.text(VarOperationState.str_var3.upper(), id="str_upper"),
            rx.text(VarOperationState.str_var4.split(" ").to_string(), id="str_split"),
            rx.text(VarOperationState.str_var5.strip().to_string(), id="str_strip"),
            rx.text(VarOperationState.str_var5.lstrip().to_string(), id="str_lstrip"),
            rx.text(VarOperationState.str_var5.rstrip().to_string(), id="str_rstrip"),
            rx.text(VarOperationState.str_var6.strip("-^[]a"), id="str_strip_chars"),
            rx.text(VarOperationState.str_var6.lstrip("-^[]a"), id="str_lstrip_chars"),
            rx.text(VarOperationState.str_var6.rstrip("-^[]a"), id="str_rstrip_chars"),
            rx.text(
                VarOperationState.str_var6.strip(VarOperationState.strip_chars),
                id="str_strip_chars_var",
            ),
            rx.text(
                VarOperationState.str_var6.lstrip(VarOperationState.strip_chars),
                id="str_lstrip_chars_var",
            ),
            rx.text(
                VarOperationState.str_var6.rstrip(VarOperationState.strip_chars),
                id="str_rstrip_chars_var",
            ),
            rx.text(VarOperationState.list3.join(""), id="list_join"),
            rx.text(VarOperationState.list3.join(","), id="list_join_comma"),
            # Index from an op var
            rx.text(
                VarOperationState.list3[VarOperationState.int_var1 % 3],
                id="list_index_mod",
            ),
            rx.html(
                VarOperationState.html_str,
                id="html_str",
            ),
            rx.el.mark("second"),
            rx.text(ArrayVar.range(2, 5).join(","), id="list_join_range1"),
            rx.text(ArrayVar.range(2, 10, 2).join(","), id="list_join_range2"),
            rx.text(ArrayVar.range(5, 0, -1).join(","), id="list_join_range3"),
            rx.text(ArrayVar.range(0, 3).join(","), id="list_join_range4"),
            rx.text(
                ArrayVar.range(1, 5).map(lambda x: x * 2).to_string(),
                id="list_map",
            ),
            rx.text(
                ArrayVar.range(1, 5).foreach(lambda x: x * 2).to_string(),
                id="list_foreach_alias",
            ),
            rx.text(
                LiteralVar
                .create([0, 1, "", "hello", [], [1], {}, {"key": 1}])
                .filter()
                .to_string(),
                id="list_filter_truthiness",
            ),
            rx.text(
                ArrayVar.range(1, 6).filter(lambda x: x % 2 == 0).to_string(),
                id="list_filter_predicate",
            ),
            rx.text(
                ArrayVar.range(1, 6).filter(lambda x: x % 3).to_string(),
                id="list_filter_nonbool_predicate",
            ),
            rx.text(
                ArrayVar.range(1, 5).reduce(lambda acc, x: acc + x),  # noqa: FURB118
                id="list_reduce",
            ),
            rx.text(
                ArrayVar.range(1, 5).reduce(
                    lambda acc, x: acc + x,  # noqa: FURB118
                    100,
                ),
                id="list_reduce_initial",
            ),
            rx.text(
                LiteralVar.create(["a", "b", "c"]).reduce(
                    lambda acc, x: acc + x  # noqa: FURB118
                ),
                id="list_reduce_str",
            ),
            rx.text(
                LiteralVar
                .create([[1, 2], [3], [4, 5]])
                .flat_map(lambda x: x)
                .to_string(),
                id="list_flat_map",
            ),
            rx.text(
                LiteralVar.create(["ab", "cd"]).flat_map(lambda x: x).to_string(),
                id="list_flat_map_str",
            ),
            rx.text(
                ArrayVar.range(1, 4).flat_map(lambda x: [x, x * 10]).to_string(),
                id="list_flat_map_fn",
            ),
            rx.text(
                LiteralVar
                .create([{"a": 1}, {"b": 2}])
                .flat_map(lambda x: x)
                .to_string(),
                id="list_flat_map_dict",
            ),
            rx.box(
                # Test that foreach works with various non-array inputs without throwing
                rx.foreach(
                    rx.Var("undefined").to(list),
                    rx.text.span,
                ),
                rx.foreach(
                    rx.Var("null").to(list),
                    rx.text.span,
                ),
                rx.foreach(
                    rx.Var("({})").to(list),
                    rx.text.span,
                ),
                rx.foreach(
                    rx.Var("2").to(list),
                    rx.text.span,
                ),
                rx.foreach(
                    rx.Var("false").to(list),
                    rx.text.span,
                ),
            ),
            rx.box(
                rx.foreach(
                    ArrayVar.range(0, 2),
                    lambda x: rx.text(VarOperationState.list1[x], as_="p"),
                ),
                id="foreach_list_arg",
            ),
            rx.box(
                rx.foreach(
                    ArrayVar.range(0, 2),
                    lambda x, ix: rx.text(VarOperationState.list1[ix], as_="p"),
                ),
                id="foreach_list_ix",
            ),
            rx.box(
                rx.foreach(
                    LiteralVar.create(list(range(3))).to(ArrayVar, list[int]),
                    lambda x: rx.foreach(
                        ArrayVar.range(x),
                        lambda y: rx.text(VarOperationState.list1[y], as_="p"),
                    ),
                ),
                id="foreach_list_nested",
            ),
            rx.box(
                rx.foreach(
                    ["a", "b"],
                    lambda item, index: same_param_names_row(item, index),
                ),
                id="foreach_same_param_names",
            ),
            rx.box(
                rx.foreach(
                    ArrayVar.range(0, 2),
                    lambda x: VarOperationState.list1[x],
                ),
                id="foreach_list_arg2",
            ),
            memo_comp(
                list1=VarOperationState.list1.to(list[int]),
                int_var1=VarOperationState.int_var1,
                id=rx.Var.create("memo_comp"),
            ),
            memo_comp_nested(
                int_var2=VarOperationState.int_var2,
                id=rx.Var.create("memo_comp_nested"),
            ),
            # length
            rx.box(
                rx.text(VarOperationState.list3.length()),
                id="list_length",
            ),
            rx.box(
                rx.text(VarOperationState.obj.length()),
                id="obj_length",
            ),
            # foreach in a match
            rx.box(
                rx.match(
                    VarOperationState.list3.length(),
                    (0, rx.text("No choices")),
                    (1, rx.text("One choice")),
                    rx.foreach(VarOperationState.list3, lambda choice: rx.text(choice)),
                ),
                id="foreach_in_match",
            ),
            # stateful component branches in a match
            rx.box(
                rx.match(
                    VarOperationState.match_selector,
                    (0, rx.text(VarOperationState.int_var1 + 1)),
                    (1, rx.text(VarOperationState.int_var2 + 2)),
                    (2, rx.text(VarOperationState.str_var1.upper())),
                    rx.text(VarOperationState.list3.length()),
                ),
                id="stateful_match_three_cases",
            ),
            # Literal range var in a foreach
            rx.box(rx.foreach(range(42, 80, 27), rx.text.span), id="range_in_foreach1"),
            rx.box(rx.foreach(range(42, 80, 3), rx.text.span), id="range_in_foreach2"),
            rx.box(rx.foreach(range(42, 20, -6), rx.text.span), id="range_in_foreach3"),
            rx.box(rx.foreach(range(42, 43, 5), rx.text.span), id="range_in_foreach4"),
            # Literal dict in a foreach
            rx.box(rx.foreach({"a": 1, "b": 2}, rx.text.span), id="dict_in_foreach1"),
            # State Var dict in a foreach
            rx.box(
                rx.foreach(VarOperationState.dict1, rx.text.span),
                id="dict_in_foreach2",
            ),
            rx.box(
                rx.foreach(
                    VarOperationState.dict1.merge(VarOperationState.dict2),
                    rx.text.span,
                ),
                id="dict_in_foreach3",
            ),
            rx.box(
                rx.foreach("abcdef", lambda x: rx.text.span(x + " ")),
                id="str_in_foreach",
            ),
            rx.box(
                rx.foreach(VarOperationState.str_var1, lambda x: rx.text.span(x + " ")),
                id="str_var_in_foreach",
            ),
            rx.box(
                rx.foreach(
                    VarOperationState.people,
                    lambda person: rx.text.span(
                        "Hello " + person["name"], person["age"] + 3
                    ),
                ),
                id="typed_dict_in_foreach",
            ),
            rx.box(
                rx.foreach(VarOperationState.optional_list, rx.text.span),
                id="optional_list",
            ),
            rx.box(
                rx.foreach(VarOperationState.optional_dict, rx.text.span),
                id="optional_dict",
            ),
            # Operations on an optional list holding None read it as empty.
            rx.text(
                VarOperationState.optional_list.length(), id="optional_list_length"
            ),
            rx.text(
                VarOperationState.optional_list.contains("red"),
                id="optional_list_contains",
            ),
            rx.text(VarOperationState.optional_list.join(","), id="optional_list_join"),
            rx.text(
                VarOperationState.optional_list_value.length(),
                id="optional_list_value_length",
            ),
            rx.text(
                VarOperationState.optional_list_value.contains("red"),
                id="optional_list_value_contains",
            ),
            rx.box(
                rx.foreach(VarOperationState.optional_list_value, rx.text.span),
                id="optional_list_value",
            ),
            # Operations on an optional string holding None read it as empty.
            rx.text(VarOperationState.optional_str.lower(), id="optional_str_lower"),
            rx.text(VarOperationState.optional_str.strip(), id="optional_str_strip"),
            rx.text(
                VarOperationState.optional_str.split(" ").to_string(),
                id="optional_str_split",
            ),
            rx.text(
                VarOperationState.optional_str.split(
                    VarOperationState.strip_chars
                ).to_string(),
                id="optional_str_split_var",
            ),
            rx.text(
                VarOperationState.optional_str.contains("a"),
                id="optional_str_contains",
            ),
            rx.text(
                VarOperationState.optional_str.startswith("a"),
                id="optional_str_startswith",
            ),
            rx.text(
                VarOperationState.optional_str.replace("a", "b"),
                id="optional_str_replace",
            ),
            rx.text(VarOperationState.optional_str * 2, id="optional_str_repeat"),
            rx.text(
                VarOperationState.optional_str_value.upper(),
                id="optional_str_value_upper",
            ),
            rx.text(
                VarOperationState.optional_str_value.split(" ").to_string(),
                id="optional_str_value_split",
            ),
            rx.box(
                rx.foreach(VarOperationState.optional_dict_value, rx.text.span),
                id="optional_dict_value",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231)}"),
                id="float_format",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):.0f}"),
                id="float_format_0f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):.1f}"),
                id="float_format_1f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):.2f}"),
                id="float_format_2f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):,}"),
                id="float_format_comma",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):_}"),
                id="float_format_underscore",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):,.0f}"),
                id="float_format_comma_0f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):,.1f}"),
                id="float_format_comma_1f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):,.2f}"),
                id="float_format_comma_2f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):_.0f}"),
                id="float_format_underscore_0f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):_.1f}"),
                id="float_format_underscore_1f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(13212312312.1231231):_.2f}"),
                id="float_format_underscore_2f",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(0.125):.2f}"),
                id="float_format_2f_half_even",
            ),
            rx.box(
                rx.text.span(f"{rx.Var.create(1.005):.2f}"),
                id="float_format_2f_below_half",
            ),
            rx.box(
                rx.text.span(f"{-rx.Var.create(1234.5):,.2f}"),
                id="float_format_comma_2f_negated",
            ),
            # ObjectVar
            rx.box(
                rx.text.span(VarOperationState.obj.name),
                id="obj_name",
            ),
            rx.box(
                rx.text.span(VarOperationState.obj.optional_none),
                id="obj_optional_none",
            ),
            rx.box(
                rx.text.span(VarOperationState.obj.optional_str),
                id="obj_optional_str",
            ),
            rx.box(
                rx.text.span(VarOperationState.obj.get("optional_none")),
                id="obj_optional_none_get_none",
            ),
            rx.box(
                rx.text.span(VarOperationState.obj.get("optional_none", "foo")),
                id="obj_optional_none_get_foo",
            ),
            rx.box(
                rx.text.span(round(VarOperationState.long_float)),
                id="float_round",
            ),
            rx.box(
                rx.text.span(round(VarOperationState.long_float, 2)),
                id="float_round_2",
            ),
            rx.box(
                rx.text.span(round(VarOperationState.half_float)),
                id="float_round_half",
            ),
            rx.box(
                rx.text.span(round(VarOperationState.int_var3, -1)),
                id="int_round_negative",
            ),
        )


@pytest.fixture(scope="module")
def var_operations(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start VarOperations app at tmp_path via AppHarness.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        running AppHarness instance
    """
    with AppHarness.create(
        root=tmp_path_factory.mktemp("var_operations"),
        app_source=VarOperations,
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


@pytest.fixture
def driver(var_operations: AppHarness, page: Page) -> Page:
    """Open the var operations app and wait for state hydration.

    Args:
        var_operations: harness for VarOperations app
        page: Playwright page.

    Returns:
        The connected Playwright page.
    """
    assert var_operations.frontend_url is not None
    page.goto(var_operations.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    return page


def test_var_operations(driver, var_operations: AppHarness):
    """Test that the var operations produce the right results.

    Args:
        driver: Playwright page.
        var_operations: AppHarness for the var operations app
    """
    tests = [
        # int, int
        ("int_add_int", "15"),
        ("int_mult_int", "50"),
        ("int_sub_int", "5"),
        ("int_exp_int", "100000"),
        ("int_div_int", "2"),
        ("int_floor_int", "1"),
        ("int_mod_int", "0"),
        ("int_gt_int", "true"),
        ("int_lt_int", "false"),
        ("int_gte_int", "true"),
        ("int_lte_int", "false"),
        ("int_and_int", "5"),
        ("int_or_int", "10"),
        ("int_eq_int", "false"),
        ("int_neq_int", "true"),
        # int, float
        ("float_add_int", "15.5"),
        ("float_mult_int", "52.5"),
        ("float_sub_int", "5.5"),
        ("float_exp_int", "127628.15625"),
        ("float_div_int", "2.1"),
        ("float_floor_int", "1"),
        ("float_mod_int", "0.5"),
        ("float_gt_int", "true"),
        ("float_lt_int", "false"),
        ("float_gte_int", "true"),
        ("float_lte_int", "false"),
        ("float_eq_int", "false"),
        ("float_neq_int", "true"),
        ("float_and_int", "5"),
        ("float_or_int", "10.5"),
        # int, dict
        ("int_or_dict", "10"),
        ("int_and_dict", '{"1":2}'),
        ("int_eq_dict", "false"),
        ("int_neq_dict", "true"),
        # float, float
        ("float_add_float", "16"),
        ("float_mult_float", "57.75"),
        ("float_sub_float", "5"),
        ("float_exp_float", "413562.49323606625"),
        ("float_div_float", "1.9090909090909092"),
        ("float_floor_float", "1"),
        ("float_mod_float", "5"),
        ("float_gt_float", "true"),
        ("float_lt_float", "false"),
        ("float_gte_float", "true"),
        ("float_lte_float", "false"),
        ("float_eq_float", "false"),
        ("float_neq_float", "true"),
        ("float_and_float", "5.5"),
        ("float_or_float", "10.5"),
        # float, str
        ("float_or_str", "10.5"),
        ("float_and_str", "first"),
        ("float_eq_str", "false"),
        ("float_neq_str", "true"),
        # float, list
        ("float_or_list", "10.5"),
        ("float_and_list", "[1,2]"),
        ("float_eq_list", "false"),
        ("float_neq_list", "true"),
        # float, dict
        ("float_or_dict", "10.5"),
        ("float_and_dict", '{"1":2}'),
        ("float_eq_dict", "false"),
        ("float_neq_dict", "true"),
        # str, str
        ("str_add_str", "firstsecond"),
        ("str_gt_str", "false"),
        ("str_lt_str", "true"),
        ("str_gte_str", "false"),
        ("str_lte_str", "true"),
        ("str_eq_str", "false"),
        ("str_neq_str", "true"),
        ("str_and_str", "second"),
        ("str_or_str", "first"),
        ("str_contains", "true"),
        ("str_lower", "third"),
        ("str_upper", "THIRD"),
        ("str_split", '["a","long","string"]'),
        ("str_strip", '"spaced"'),
        ("str_lstrip", '"spaced "'),
        ("str_rstrip", '" spaced"'),
        ("str_strip_chars", "stripped"),
        ("str_lstrip_chars", "stripped-^[a]^-"),
        ("str_rstrip_chars", "-^[a]^-stripped"),
        ("str_strip_chars_var", "stripped"),
        ("str_lstrip_chars_var", "stripped-^[a]^-"),
        ("str_rstrip_chars_var", "-^[a]^-stripped"),
        # str, int
        ("str_mult_int", "firstfirstfirstfirstfirst"),
        ("str_and_int", "5"),
        ("str_or_int", "first"),
        ("str_eq_int", "false"),
        ("str_neq_int", "true"),
        # str, list
        ("str_and_list", "[1,2]"),
        ("str_or_list", "first"),
        ("str_eq_list", "false"),
        ("str_neq_list", "true"),
        # str, dict
        ("str_or_dict", "first"),
        ("str_and_dict", '{"1":2}'),
        ("str_eq_dict", "false"),
        ("str_neq_dict", "true"),
        # list, list
        ("list_add_list", "[1,2,3,4]"),
        ("list_gt_list", "false"),
        ("list_lt_list", "true"),
        ("list_gte_list", "false"),
        ("list_lte_list", "true"),
        ("list_eq_list", "false"),
        ("list_neq_list", "true"),
        ("list_and_list", "[3,4]"),
        ("list_or_list", "[1,2]"),
        ("list_contains", "true"),
        ("list_pluck", '["obj_1","obj_2"]'),
        ("list_reverse", "[2,1]"),
        ("list_join", "firstsecondthird"),
        ("list_join_comma", "first,second,third"),
        ("list_join_range1", "2,3,4"),
        ("list_join_range2", "2,4,6,8"),
        ("list_join_range3", "5,4,3,2,1"),
        ("list_join_range4", "0,1,2"),
        ("list_map", "[2,4,6,8]"),
        ("list_foreach_alias", "[2,4,6,8]"),
        ("list_filter_truthiness", '[1,"hello",[1],{"key":1}]'),
        ("list_filter_predicate", "[2,4]"),
        ("list_filter_nonbool_predicate", "[1,2,4,5]"),
        ("list_reduce", "10"),
        ("list_reduce_initial", "110"),
        ("list_reduce_str", "abc"),
        ("list_flat_map", "[1,2,3,4,5]"),
        ("list_flat_map_str", '["a","b","c","d"]'),
        ("list_flat_map_fn", "[1,10,2,20,3,30]"),
        ("list_flat_map_dict", '["a","b"]'),
        # list, int
        ("list_mult_int", "[1,2,1,2,1,2,1,2,1,2]"),
        ("list_or_int", "[1,2]"),
        ("list_and_int", "10"),
        ("list_eq_int", "false"),
        ("list_neq_int", "true"),
        # list, dict
        ("list_and_dict", '{"1":2}'),
        ("list_or_dict", "[1,2]"),
        ("list_eq_dict", "false"),
        ("list_neq_dict", "true"),
        # dict, dict
        ("dict_or_dict", '{"1":2}'),
        ("dict_and_dict", '{"3":4}'),
        ("dict_eq_dict", "false"),
        ("dict_neq_dict", "true"),
        ("dict_contains", "true"),
        # index from an op var
        ("list_index_mod", "second"),
        # html component with var
        ("html_str", "hello"),
        # index into list with foreach
        ("foreach_list_arg", "1\n2"),
        ("foreach_list_ix", "1\n2"),
        ("foreach_list_nested", "1\n1\n2"),
        ("foreach_same_param_names", "a0c0\na0d1\nb1c0\nb1d1"),
        ("foreach_list_arg2", "12"),
        # rx.memo component with state
        ("memo_comp", "1210"),
        ("memo_comp_nested", "345"),
        # length
        ("list_length", "3"),
        ("obj_length", "3"),
        # foreach in a match
        ("foreach_in_match", "first\nsecond\nthird"),
        # stateful branch components in a match
        ("stateful_match_three_cases", "FIRST"),
        # literal range in a foreach
        ("range_in_foreach1", "4269"),
        ("range_in_foreach2", "42454851545760636669727578"),
        ("range_in_foreach3", "42363024"),
        ("range_in_foreach4", "42"),
        ("dict_in_foreach1", "a1b2"),
        ("dict_in_foreach2", "12"),
        ("dict_in_foreach3", "1234"),
        ("str_in_foreach", "a b c d e f"),
        ("str_var_in_foreach", "f i r s t"),
        ("typed_dict_in_foreach", "Hello Alice33Hello Bob28"),
        # fstring operations
        ("float_format", "13212312312.123123"),
        ("float_format_0f", "13212312312"),
        ("float_format_1f", "13212312312.1"),
        ("float_format_2f", "13212312312.12"),
        ("float_format_comma", "13,212,312,312.123123"),
        ("float_format_underscore", "13_212_312_312.123123"),
        ("float_format_comma_0f", "13,212,312,312"),
        ("float_format_comma_1f", "13,212,312,312.1"),
        ("float_format_comma_2f", "13,212,312,312.12"),
        ("float_format_underscore_0f", "13_212_312_312"),
        ("float_format_underscore_1f", "13_212_312_312.1"),
        ("float_format_underscore_2f", "13_212_312_312.12"),
        ("float_format_2f_half_even", "0.12"),
        ("float_format_2f_below_half", "1.00"),
        ("float_format_comma_2f_negated", "-1,234.50"),
        ("obj_name", "hello"),
        ("obj_optional_none", ""),
        ("obj_optional_str", "hello"),
        ("obj_optional_none_get_none", ""),
        ("obj_optional_none_get_foo", "foo"),
        ("float_round", "13212312312"),
        ("float_round_2", "13212312312.12"),
        ("float_round_half", "2"),
        ("int_round_negative", "10"),
        ("optional_list_length", "0"),
        ("optional_list_contains", "false"),
        ("optional_list_join", ""),
        ("optional_list_value_length", "2"),
        ("optional_list_value_contains", "true"),
        ("optional_str_lower", ""),
        ("optional_str_strip", ""),
        ("optional_str_split", '[""]'),
        ("optional_str_split_var", '[""]'),
        ("optional_str_contains", "false"),
        ("optional_str_startswith", "false"),
        ("optional_str_replace", ""),
        ("optional_str_repeat", ""),
        ("optional_str_value_upper", "SOME TEXT"),
        ("optional_str_value_split", '["Some","Text"]'),
    ]

    for tag, expected in tests:
        # A string match would also accept spaces for newlines. innerText puts a
        # blank line between paragraphs, so each newline matches one or more.
        pattern = "\n+".join(map(re.escape, expected.split("\n")))
        expect(driver.locator(f"#{tag}").first).to_have_text(
            re.compile(f"^{pattern}$"), use_inner_text=True
        )

    # Highlight component with var query (does not plumb ID)
    expect(driver.locator("mark")).to_have_text("second")
