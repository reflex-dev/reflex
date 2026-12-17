```python exec
import random
import time

import numpy as np

import reflex as rx
```

# Var Operations

Var operations transform the placeholder representation of the value on the
frontend and provide a way to perform basic operations on the Var without having
to define a computed var.

Within your frontend components, you cannot use arbitrary Python functions on
the state vars. For example, the following code will **not work.**

```python
class State(rx.State):
    number: int


def index():
    # This will be compiled before runtime, before `State.number` has a known value.
    # Since `float` is not a valid var operation, this will throw an error.
    rx.text(float(State.number))
```

This is because we compile the frontend to Javascript, but the value of `State.number`
is only known at runtime.

In this example below we use a var operation to concatenate a `string` with a `var`, meaning we do not have to do in within state as a computed var.

```python demo exec
coins = ["BTC", "ETH", "LTC", "DOGE"]


class VarSelectState(rx.State):
    selected: str = "DOGE"

    def set_selected(self, value: str):
        self.selected = value


def var_operations_example():
    return rx.vstack(
        # Using a var operation to concatenate a string with a var.
        rx.heading("I just bought a bunch of " + VarSelectState.selected, as_="h2"),
        # Using an f-string to interpolate a var.
        rx.text(f"{VarSelectState.selected} is going to the moon!"),
        rx.select(
            coins,
            value=VarSelectState.selected,
            on_change=VarSelectState.set_selected,
        ),
    )
```

```python test
def test_var_concatenation_follows_select(demo, page):
    """Check that both messages follow the selected cryptocurrency."""
    expect(demo.get_by_role("heading")).to_have_text("I just bought a bunch of DOGE")
    expect(demo.get_by_text("is going to the moon!")).to_have_text(
        "DOGE is going to the moon!"
    )
    demo.get_by_role("combobox").click()
    page.get_by_role("option", name="ETH").click()
    expect(demo.get_by_role("heading")).to_have_text("I just bought a bunch of ETH")
    expect(demo.get_by_text("is going to the moon!")).to_have_text(
        "ETH is going to the moon!"
    )
```

```md alert success
# Vars support many common operations.

They can be used for arithmetic, string concatenation, inequalities, indexing, and more. See the [full list of supported operations](/docs/api-reference/var/).
```

## Supported Operations

Var operations allow us to change vars on the front-end without having to create more computed vars on the back-end in the state.

Some simple examples are the `==` var operator, which is used to check if two vars are equal and the `to_string()` var operator, which is used to convert a var to a string.

```python demo exec
fruits = ["Apple", "Banana", "Orange", "Mango"]


class EqualsState(rx.State):
    selected: str = "Apple"
    favorite: str = "Banana"

    def set_selected(self, value: str):
        self.selected = value


def var_equals_example():
    return rx.vstack(
        rx.text(EqualsState.favorite.to_string() + " is my favorite fruit!"),
        rx.select(
            fruits,
            value=EqualsState.selected,
            on_change=EqualsState.set_selected,
        ),
        rx.cond(
            EqualsState.selected == EqualsState.favorite,
            rx.text("The selected fruit is equal to the favorite fruit!"),
            rx.text("The selected fruit is not equal to the favorite fruit."),
        ),
    )
```

```python test
def test_var_equals(demo, page):
    """Switch from a different fruit to the favorite and verify equality."""
    expect(
        demo.get_by_text(
            "The selected fruit is not equal to the favorite fruit.", exact=True
        )
    ).to_be_visible()
    demo.get_by_role("combobox").click()
    page.get_by_role("option", name="Banana").click()
    expect(
        demo.get_by_text(
            "The selected fruit is equal to the favorite fruit!", exact=True
        )
    ).to_be_visible()


@pytest.mark.xfail(
    raises=KnownDemoError,
    strict=True,
    reason="to_string() JSON-encodes the str var, rendering"
    " '\"Banana\" is my favorite fruit!' with quotes",
)
def test_var_to_string(demo):
    """Check that converting a string var to text preserves the unquoted value."""
    fruit = demo.get_by_text("is my favorite fruit!")
    if fruit.inner_text() == '"Banana" is my favorite fruit!':
        raise KnownDemoError("String includes JSON quotes")
    expect(fruit).to_have_text("Banana is my favorite fruit!")
```

### Negate, Absolute and Length

The `-` operator is used to get the negative version of the var. The `abs()` operator is used to get the absolute value of the var. The `.length()` operator is used to get the length of a list var.

```python demo exec
import random


class OperState(rx.State):
    number: int
    numbers_seen: list = []

    @rx.event
    def update(self):
        self.number = random.randint(-100, 100)
        self.numbers_seen.append(self.number)


def var_operation_example():
    return rx.vstack(
        rx.heading(f"The number: {OperState.number}", as_="h2", size="3"),
        rx.hstack(
            rx.text(
                "Negated:",
                rx.badge(-OperState.number, variant="soft", color_scheme="green"),
            ),
            rx.text(
                "Absolute:",
                rx.badge(abs(OperState.number), variant="soft", color_scheme="blue"),
            ),
            rx.text(
                "Numbers seen:",
                rx.badge(
                    OperState.numbers_seen.length(), variant="soft", color_scheme="red"
                ),
            ),
        ),
        rx.button("Update", on_click=OperState.update),
    )
```

```python test
def test_negate_absolute_length(demo):
    """Compare negation and absolute value with each draw and count the draws."""
    heading = demo.get_by_role("heading")
    expect(heading).to_have_text("The number: 0")
    expect(demo.get_by_text("Numbers seen:")).to_have_text("Numbers seen:0")
    for seen in (1, 2):
        demo.get_by_role("button", name="Update").click()
        expect(demo.get_by_text("Numbers seen:")).to_have_text(f"Numbers seen:{seen}")
        number = int(heading.inner_text().removeprefix("The number: "))
        expect(demo.get_by_text("Negated:")).to_have_text(f"Negated:{-number}")
        expect(demo.get_by_text("Absolute:")).to_have_text(f"Absolute:{abs(number)}")
```

### Comparisons and Mathematical Operators

All of the comparison operators are used as expected in python. These include `==`, `!=`, `>`, `>=`, `<`, `<=`.

There are operators to add two vars `+`, subtract two vars `-`, multiply two vars `*` and raise a var to a power `pow()`.

```python demo exec
import random


class CompState(rx.State):
    number_1: int
    number_2: int

    @rx.event
    def update(self):
        self.number_1 = random.randint(-10, 10)
        self.number_2 = random.randint(-10, 10)


def var_comparison_example():

    return rx.vstack(
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    rx.table.column_header_cell("Integer 1"),
                    rx.table.column_header_cell("Integer 2"),
                    rx.table.column_header_cell("Operation"),
                    rx.table.column_header_cell("Outcome"),
                ),
            ),
            rx.table.body(
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 == Int 2"),
                    rx.table.cell(
                        (CompState.number_1 == CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 != Int 2"),
                    rx.table.cell(
                        (CompState.number_1 != CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 > Int 2"),
                    rx.table.cell(
                        (CompState.number_1 > CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 >= Int 2"),
                    rx.table.cell(
                        (CompState.number_1 >= CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(
                        CompState.number_2,
                    ),
                    rx.table.cell("Int 1 < Int 2 "),
                    rx.table.cell(
                        (CompState.number_1 < CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 <= Int 2"),
                    rx.table.cell(
                        (CompState.number_1 <= CompState.number_2).to_string()
                    ),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 + Int 2"),
                    rx.table.cell(f"{(CompState.number_1 + CompState.number_2)}"),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 - Int 2"),
                    rx.table.cell(f"{CompState.number_1 - CompState.number_2}"),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("Int 1 * Int 2"),
                    rx.table.cell(f"{CompState.number_1 * CompState.number_2}"),
                ),
                rx.table.row(
                    rx.table.row_header_cell(CompState.number_1),
                    rx.table.cell(CompState.number_2),
                    rx.table.cell("pow(Int 1, Int2)"),
                    rx.table.cell(f"{pow(CompState.number_1, CompState.number_2)}"),
                ),
            ),
            width="100%",
        ),
        rx.button("Update", on_click=CompState.update),
    )
```

```python test
def test_comparison_and_math_operators(demo):
    """Check comparison and arithmetic results against the displayed operands."""
    expect(demo.get_by_role("row")).to_have_text([
        "Integer 1Integer 2OperationOutcome",
        "00Int 1 == Int 2true",
        "00Int 1 != Int 2false",
        "00Int 1 > Int 2false",
        "00Int 1 >= Int 2true",
        "00Int 1 < Int 2 false",
        "00Int 1 <= Int 2true",
        "00Int 1 + Int 20",
        "00Int 1 - Int 20",
        "00Int 1 * Int 20",
        "00pow(Int 1, Int2)1",
    ])
    first_row = demo.get_by_role("row").nth(1)
    # The numbers are random (and may both be 0 again), so click until they change.
    for _ in range(10):
        demo.get_by_role("button", name="Update").click()
        try:
            expect(first_row).not_to_have_text("00Int 1 == Int 2true", timeout=2000)
            break
        except AssertionError:
            continue
    expect(first_row).not_to_have_text("00Int 1 == Int 2true")
    # Read the whole table at once, so the cells come from one render.
    table = demo.get_by_role("table").evaluate(
        "t => [...t.tBodies[0].rows].map(r => [...r.cells].map(c => c.innerText))"
    )
    n1, n2 = int(table[0][0]), int(table[0][1])
    expected = [
        str(n1 == n2).lower(),
        str(n1 != n2).lower(),
        str(n1 > n2).lower(),
        str(n1 >= n2).lower(),
        str(n1 < n2).lower(),
        str(n1 <= n2).lower(),
        str(n1 + n2),
        str(n1 - n2),
        str(n1 * n2),
    ]
    assert [row[3] for row in table[:9]] == expected
    assert all(row[:2] == [str(n1), str(n2)] for row in table)
```

### True Division, Floor Division and Remainder

The operator `/` represents true division. The operator `//` represents floor division. The operator `%` represents the remainder of the division.

```python demo exec
import random


class DivState(rx.State):
    number_1: float = 3.5
    number_2: float = 1.4

    @rx.event
    def update(self):
        self.number_1 = round(random.uniform(5.1, 9.9), 2)
        self.number_2 = round(random.uniform(0.1, 4.9), 2)


def var_div_example():
    return rx.vstack(
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    rx.table.column_header_cell("Integer 1"),
                    rx.table.column_header_cell("Integer 2"),
                    rx.table.column_header_cell("Operation"),
                    rx.table.column_header_cell("Outcome"),
                ),
            ),
            rx.table.body(
                rx.table.row(
                    rx.table.row_header_cell(DivState.number_1),
                    rx.table.cell(DivState.number_2),
                    rx.table.cell("Int 1 / Int 2"),
                    rx.table.cell(f"{DivState.number_1 / DivState.number_2}"),
                ),
                rx.table.row(
                    rx.table.row_header_cell(DivState.number_1),
                    rx.table.cell(DivState.number_2),
                    rx.table.cell("Int 1 // Int 2"),
                    rx.table.cell(f"{DivState.number_1 // DivState.number_2}"),
                ),
                rx.table.row(
                    rx.table.row_header_cell(DivState.number_1),
                    rx.table.cell(DivState.number_2),
                    rx.table.cell("Int 1 % Int 2"),
                    rx.table.cell(f"{DivState.number_1 % DivState.number_2}"),
                ),
            ),
            width="100%",
        ),
        rx.button("Update", on_click=DivState.update),
    )
```

```python test
def test_division_operators(demo):
    """Verify true division, floor division and remainder after an update."""
    expect(demo.get_by_role("row")).to_have_text([
        "Integer 1Integer 2OperationOutcome",
        "3.51.4Int 1 / Int 22.5",
        "3.51.4Int 1 // Int 22",
        "3.51.4Int 1 % Int 20.7000000000000002",
    ])
    demo.get_by_role("button", name="Update").click()
    expect(demo.get_by_role("rowheader").first).not_to_have_text("3.5")
    # Read the whole table at once, so the cells come from one render.
    table = demo.get_by_role("table").evaluate(
        "t => [...t.tBodies[0].rows].map(r => [...r.cells].map(c => c.innerText))"
    )
    n1, n2 = float(table[0][0]), float(table[0][1])
    assert float(table[0][3]) == pytest.approx(n1 / n2)
    assert table[1][3] == str(int(n1 // n2))
    assert float(table[2][3]) == pytest.approx(n1 % n2)
```

### And, Or and Not

In Reflex the `&` operator represents the logical AND when used in the front end. This means that it returns true only when both conditions are true simultaneously.
The `|` operator represents the logical OR when used in the front end. This means that it returns true when either one or both conditions are true.
The `~` operator is used to invert a var. It is used on a var of type `bool` and is equivalent to the `not` operator.

```python demo exec
import random


class LogicState(rx.State):
    var_1: bool = True
    var_2: bool = True

    @rx.event
    def update(self):
        self.var_1 = random.choice([True, False])
        self.var_2 = random.choice([True, False])


def var_logical_example():
    return rx.vstack(
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    rx.table.column_header_cell("Var 1"),
                    rx.table.column_header_cell("Var 2"),
                    rx.table.column_header_cell("Operation"),
                    rx.table.column_header_cell("Outcome"),
                ),
            ),
            rx.table.body(
                rx.table.row(
                    rx.table.row_header_cell(LogicState.var_1.to_string()),
                    rx.table.cell(LogicState.var_2.to_string()),
                    rx.table.cell("Logical AND (&)"),
                    rx.table.cell((LogicState.var_1 & LogicState.var_2).to_string()),
                ),
                rx.table.row(
                    rx.table.row_header_cell(LogicState.var_1.to_string()),
                    rx.table.cell(LogicState.var_2.to_string()),
                    rx.table.cell("Logical OR (|)"),
                    rx.table.cell((LogicState.var_1 | LogicState.var_2).to_string()),
                ),
                rx.table.row(
                    rx.table.row_header_cell(LogicState.var_1.to_string()),
                    rx.table.cell(LogicState.var_2.to_string()),
                    rx.table.cell("The invert of Var 1 (~)"),
                    rx.table.cell((~LogicState.var_1).to_string()),
                ),
            ),
            width="100%",
        ),
        rx.button("Update", on_click=LogicState.update),
    )
```

```python test
def test_logical_operators(demo):
    """Check conjunction, disjunction and inversion against the current inputs."""
    expect(demo.get_by_role("row")).to_have_text([
        "Var 1Var 2OperationOutcome",
        "truetrueLogical AND (&)true",
        "truetrueLogical OR (|)true",
        "truetrueThe invert of Var 1 (~)false",
    ])
    for _ in range(3):
        demo.get_by_role("button", name="Update").click()
        # Read the whole table at once, so the cells come from one render.
        table = demo.get_by_role("table").evaluate(
            "t => [...t.tBodies[0].rows].map(r => [...r.cells].map(c => c.innerText))"
        )
        var_1, var_2 = table[0][0] == "true", table[0][1] == "true"
        assert [row[3] for row in table] == [
            str(var_1 and var_2).lower(),
            str(var_1 or var_2).lower(),
            str(not var_1).lower(),
        ]
```

### Contains, Reverse and Join

The 'in' operator is not supported for Var types, we must use the `Var.contains()` instead. When we use `contains`, the var must be of type: `dict`, `list`, `tuple` or `str`.
`contains` checks if a var contains the object that we pass to it as an argument.

We use the `reverse` operation to reverse a list var. The var must be of type `list`.

Finally we use the `join` operation to join a list var into a string.

An optional list var (`list[str] | None`) holding `None` acts as an empty list in every list operation: `contains` is false, `length` is 0 and `join` gives an empty string.

```python demo exec
class ListsState(rx.State):
    list_1: list = [1, 2, 3, 4, 6]
    list_2: list = [7, 8, 9, 10]
    list_3: list = ["p", "y", "t", "h", "o", "n"]


def var_list_example():
    return rx.hstack(
        rx.vstack(
            rx.heading(f"List 1: {ListsState.list_1}", as_="h2", size="3"),
            rx.text(f"List 1 Contains 3: {ListsState.list_1.contains(3)}"),
        ),
        rx.vstack(
            rx.heading(f"List 2: {ListsState.list_2}", as_="h2", size="3"),
            rx.text(f"Reverse List 2: {ListsState.list_2.reverse()}"),
        ),
        rx.vstack(
            rx.heading(f"List 3: {ListsState.list_3}", as_="h2", size="3"),
            rx.text(f"List 3 Joins: {ListsState.list_3.join()}"),
        ),
    )
```

```python test
def test_contains_reverse_join(demo):
    """Verify membership, reversal and joining for the three source lists."""
    expect(demo.get_by_role("heading")).to_have_text([
        "List 1: 1,2,3,4,6",
        "List 2: 7,8,9,10",
        "List 3: p,y,t,h,o,n",
    ])
    expect(demo.get_by_text("List 1 Contains 3:")).to_have_text(
        "List 1 Contains 3: true"
    )
    expect(demo.get_by_text("Reverse List 2:")).to_have_text("Reverse List 2: 10,9,8,7")
    expect(demo.get_by_text("List 3 Joins:")).to_have_text("List 3 Joins: python")
```

### Map, Filter, Reduce and Flat Map

The `map` operation applies a function to each element of a list var. The function is called with a var representing one element and must build its result out of other var operations. (`foreach` is a deprecated alias for `map`.)

The `filter` operation keeps the elements for which the function returns a truthy value, following Python truthiness semantics: `0`, `""`, empty lists, and empty dicts are all falsy. Calling `filter()` with no arguments keeps the truthy elements themselves, like `filter(None, xs)` in Python.

The `reduce` operation combines the elements into a single value like `functools.reduce`, calling the function with the accumulator and the current element. Pass a second argument to provide the initial accumulator value; without it, the first element is used, and reducing an empty list raises a `TypeError` in the browser.

The `flat_map` operation maps a function over the list and flattens the results one level, iterating each result the way Python does: lists yield their elements, strings yield their characters, and dicts yield their keys.

```python demo exec
class MapFilterReduceState(rx.State):
    numbers: list[int] = [1, 2, 3, 4, 5]
    words: list[str] = ["hello", "", "world"]
    nested: list[list[int]] = [[1, 2], [3], [4, 5]]


def var_map_filter_reduce_example():
    return rx.vstack(
        rx.text(f"Doubled: {MapFilterReduceState.numbers.map(lambda x: x * 2)}"),
        rx.text(f"Evens: {MapFilterReduceState.numbers.filter(lambda x: x % 2 == 0)}"),
        rx.text(f"Non-empty words: {MapFilterReduceState.words.filter()}"),
        rx.text(
            f"Total: {MapFilterReduceState.numbers.reduce(lambda total, x: total + x, 0)}"
        ),
        rx.text(f"Flattened: {MapFilterReduceState.nested.flat_map(lambda x: x)}"),
    )
```

```python test
def test_map_filter_reduce_flat_map(demo):
    """Check each list transformation against the full expected sequence."""
    expect(
        demo.get_by_text(
            re.compile(r"^(Doubled|Evens|Non-empty words|Total|Flattened):")
        )
    ).to_have_text([
        "Doubled: 2,4,6,8,10",
        "Evens: 2,4",
        "Non-empty words: hello,world",
        "Total: 15",
        "Flattened: 1,2,3,4,5",
    ])
```

### Set Operations

A var annotated as `set` or `frozenset` supports set operations rather than list operations: `contains`, `length`, `union`, `intersection`, `difference`, `symmetric_difference`, `issubset`, `issuperset` and `isdisjoint`. The other operand may be another set var, a list var, or a plain Python set or list.

Sets have no order or index. To use list operations such as indexing, `map` or `join`, call `to_array()` first; `rx.foreach` accepts a set var directly.

An optional set var (`set[str] | None`) holding `None` acts as an empty set in every operation: `contains` is false, `length` is 0, `union` gives the other set, `issubset` is true, and `to_array()` is an empty list. A set built by `union`, `intersection`, `difference` or `symmetric_difference` is never `None`.

Python's set operators are not set operations on a var: `==` compares the frontend values by reference, and `|` and `&` are the logical `or` and `and` of any var. Use the named methods instead, for example `a.issubset(b) & b.issubset(a)` for equality.

```python demo exec
class SetState(rx.State):
    tags: set[str] = {"python", "reflex"}
    featured: set[str] = {"reflex", "react"}

    @rx.event
    def toggle_react(self):
        self.tags.symmetric_difference_update({"react"})


def var_set_example():
    return rx.vstack(
        rx.text(f"Tags: {SetState.tags.to_array().join(', ')}"),
        rx.text(f"Has react: {SetState.tags.contains('react')}"),
        rx.text(
            f"Union: {SetState.tags.union(SetState.featured).to_array().join(', ')}"
        ),
        rx.text(
            f"Intersection: {SetState.tags.intersection(SetState.featured).to_array().join(', ')}"
        ),
        rx.text(f"Is subset of featured: {SetState.tags.issubset(SetState.featured)}"),
        rx.button("Toggle react", on_click=SetState.toggle_react),
    )
```

```python test
def test_set_operations(demo):
    """Verify membership, union and intersection before and after adding React."""

    def members(label):
        """Read a set without depending on its display order.

        Args:
            label: The row label before the colon.

        Returns:
            The distinct values displayed in the row.
        """
        text = demo.get_by_text(f"{label}:").inner_text().removeprefix(f"{label}: ")
        return set(text.split(", "))

    has_react = demo.get_by_text("Has react:")
    subset = demo.get_by_text("Is subset of featured:")
    expect(has_react).to_have_text("Has react: false")
    expect(subset).to_have_text("Is subset of featured: false")
    assert members("Tags") == {"python", "reflex"}
    assert members("Union") == {"python", "reflex", "react"}
    assert members("Intersection") == {"reflex"}

    demo.get_by_role("button", name="Toggle react").click()
    expect(has_react).to_have_text("Has react: true")
    assert members("Tags") == {"python", "reflex", "react"}
    assert members("Union") == {"python", "reflex", "react"}
    assert members("Intersection") == {"reflex", "react"}
    expect(subset).to_have_text("Is subset of featured: false")
```

### Lower, Upper, Split

The `lower` operator converts a string var to lowercase. The `upper` operator converts a string var to uppercase. The `split` operator splits a string var into a list on the given separator. With no separator it splits into individual characters, unlike Python's `str.split()`, so pass `" "` to split into words.

```python demo exec
class StringState(rx.State):
    string_1: str = "PYTHON is FUN"
    string_2: str = "react is hard"


def var_string_example():
    return rx.hstack(
        rx.vstack(
            rx.heading(f"List 1: {StringState.string_1}", as_="h2", size="3"),
            rx.text(f"List 1 Lower Case: {StringState.string_1.lower()}"),
        ),
        rx.vstack(
            rx.heading(f"List 2: {StringState.string_2}", as_="h2", size="3"),
            rx.text(f"List 2 Upper Case: {StringState.string_2.upper()}"),
            rx.text(f"Split String 2: {StringState.string_2.split(' ')}"),
        ),
    )
```

```python test
def test_lower_upper_split(demo):
    """Check case conversion without changing the source strings."""
    expect(demo.get_by_role("heading")).to_have_text([
        "List 1: PYTHON is FUN",
        "List 2: react is hard",
    ])
    expect(demo.get_by_text("List 1 Lower Case:")).to_have_text(
        "List 1 Lower Case: python is fun"
    )
    expect(demo.get_by_text("List 2 Upper Case:")).to_have_text(
        "List 2 Upper Case: REACT IS HARD"
    )


def test_split(demo):
    """Verify that splitting on spaces produces three words."""
    expect(demo.get_by_text("Split String 2:")).to_have_text(
        "Split String 2: react,is,hard"
    )
```

An optional string var (`str | None`) holding `None` acts as an empty string in the string methods (`lower`, `upper`, `title`, `capitalize`, `strip`, `lstrip`, `rstrip`, `split`, `contains`, `startswith`, `endswith`, `replace`, `reversed`, `length`, indexing, slicing and `*`): each gives what it gives for `""`. For example, `lower` gives an empty string, `contains("a")` is false, `length` is 0 and `split(" ")` gives `[""]`. Concatenation is not covered: `State.name + "!"` and `f"Hi {State.name}"` render `None` as the text `null`. Use `rx.cond` to choose a fallback. The comparison operators are not covered either.

## Get Item (Indexing)

Indexing is only supported for strings, lists, tuples, dicts, and dataframes. To index into a state var strict type annotations are required.

```python
class GetItemState1(rx.State):
    list_1: list = [50, 10, 20]


def get_item_error_1():
    return rx.progress(value=GetItemState1.list_1[0])
```

In the code above you would expect to index into the first index of the list_1 state var. In fact the code above throws the error: `Invalid var passed for prop value, expected type <class 'int'>, got value of type typing.Any.` This is because the type of the items inside the list have not been clearly defined in the state. To fix this you change the list_1 definition to `list_1: list[int] = [50, 10, 20]`

```python demo exec
class GetItemState1(rx.State):
    list_1: list[int] = [50, 10, 20]


def get_item_error_1():
    return rx.progress(value=GetItemState1.list_1[0])
```

```python test
def test_typed_list_indexing(demo):
    """Check that the indexed value sets the progress indicator to 50."""
    expect(demo.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "50")
```

### Using with Foreach

Errors frequently occur when using indexing and `foreach`.

```python
class ProjectsState(rx.State):
    projects: List[dict] = [
        {
            "technologies": [
                "Next.js",
                "Prisma",
                "Tailwind",
                "Google Cloud",
                "Docker",
                "MySQL",
            ]
        },
        {"technologies": ["Python", "Flask", "Google Cloud", "Docker"]},
    ]


def get_badge(technology: str) -> rx.Component:
    return rx.badge(technology, variant="soft", color_scheme="green")


def project_item(project: dict):
    return rx.box(
        rx.hstack(rx.foreach(project["technologies"], get_badge)),
    )


def failing_projects_example() -> rx.Component:
    return rx.box(rx.foreach(ProjectsState.projects, project_item))
```

The code above throws the error `TypeError: Could not foreach over var of type Any. (If you are trying to foreach over a state var, add a type annotation to the var.)`

We must change `projects: list[dict]` => `projects: list[dict[str, list]]` because while projects is annotated, the item in project["technologies"] is not.

```python demo exec
class ProjectsState(rx.State):
    projects: list[dict[str, list]] = [
        {
            "technologies": [
                "Next.js",
                "Prisma",
                "Tailwind",
                "Google Cloud",
                "Docker",
                "MySQL",
            ]
        },
        {"technologies": ["Python", "Flask", "Google Cloud", "Docker"]},
    ]


def projects_example() -> rx.Component:
    def get_badge(technology: str) -> rx.Component:
        return rx.badge(technology, variant="soft", color_scheme="green")

    def project_item(project: dict) -> rx.Component:

        return rx.box(
            rx.hstack(rx.foreach(project["technologies"], get_badge)),
        )

    return rx.box(rx.foreach(ProjectsState.projects, project_item))
```

```python test
def test_foreach_over_typed_dicts(demo):
    """Verify that nested iteration preserves the order of technology badges."""
    expect(demo.locator(".rt-Badge")).to_have_text([
        "Next.js",
        "Prisma",
        "Tailwind",
        "Google Cloud",
        "Docker",
        "MySQL",
        "Python",
        "Flask",
        "Google Cloud",
        "Docker",
    ])
```

The previous example had only a single type for each of the dictionaries `keys` and `values`. For complex multi-type data, you need to use a dataclass, as shown below.

```python demo exec
import dataclasses


@dataclasses.dataclass
class ActressType:
    actress_name: str
    age: int
    pages: list[dict[str, str]]


class MultiDataTypeState(rx.State):
    """The app state."""

    actresses: list[ActressType] = [
        ActressType(
            actress_name="Ariana Grande",
            age=30,
            pages=[
                {"url": "arianagrande.com"},
                {"url": "https://es.wikipedia.org/wiki/Ariana_Grande"},
            ],
        ),
        ActressType(
            actress_name="Gal Gadot",
            age=38,
            pages=[
                {"url": "http://www.galgadot.com/"},
                {"url": "https://es.wikipedia.org/wiki/Gal_Gadot"},
            ],
        ),
    ]


def actresses_example() -> rx.Component:
    def showpage(page: dict[str, str]):
        return rx.vstack(
            rx.text(page["url"]),
        )

    def showlist(item: ActressType):
        return rx.vstack(
            rx.hstack(
                rx.text(item.actress_name),
                rx.text(item.age),
            ),
            rx.foreach(item.pages, showpage),
        )

    return rx.box(rx.foreach(MultiDataTypeState.actresses, showlist))
```

```python test
def test_foreach_over_dataclasses(demo):
    """Check the rendered fields and links for both dataclass instances."""
    expect(demo.locator("p")).to_have_text([
        "Ariana Grande",
        "30",
        "arianagrande.com",
        "https://es.wikipedia.org/wiki/Ariana_Grande",
        "Gal Gadot",
        "38",
        "http://www.galgadot.com/",
        "https://es.wikipedia.org/wiki/Gal_Gadot",
    ])
```

Setting the type of `actresses` to be `actresses: list[dict[str,str]]` would fail as it cannot be understood that the `value` for the `pages key` is actually a `list`.

## Combine Multiple Var Operations

You can also combine multiple var operations together, as seen in the next example.

```python demo exec
import random


class VarNumberState(rx.State):
    number: int

    @rx.event
    def update(self):
        self.number = random.randint(0, 100)


def var_number_example():
    return rx.vstack(
        rx.heading(f"The number is {VarNumberState.number}", as_="h2", size="5"),
        # Var operations can be composed for more complex expressions.
        rx.cond(
            VarNumberState.number % 2 == 0,
            rx.text("Even", color="green"),
            rx.text("Odd", color="red"),
        ),
        rx.button("Update", on_click=VarNumberState.update),
    )
```

```python test
def test_combined_var_operations(demo):
    """Verify that the parity label follows each new number."""
    heading = demo.get_by_role("heading")
    expect(heading).to_have_text("The number is 0")
    expect(demo.get_by_text("Even", exact=True)).to_be_visible()
    for _ in range(3):
        previous = heading.inner_text()
        # The number is random, so click until it changes.
        for _ in range(10):
            demo.get_by_role("button", name="Update").click()
            try:
                expect(heading).not_to_have_text(previous, timeout=2000)
                break
            except AssertionError:
                continue
        expect(heading).not_to_have_text(previous)
        number = int(heading.inner_text().removeprefix("The number is "))
        parity = "Even" if number % 2 == 0 else "Odd"
        expect(demo.get_by_text(parity, exact=True)).to_be_visible()
```

We could have made a computed var that returns the parity of `number`, but
it can be simpler just to use a var operation instead.

Var operations may be generally chained to make compound expressions, however
some complex transformations not supported by var operations must use computed vars
to calculate the value on the backend.
