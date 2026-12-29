"""Integration tests for memo event handlers, recursion, and stateful props.

Exercises compiler-enabled and compiler-disabled builds in dev and prod.
"""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness, AppHarnessProd


def MemoApp():
    """App exercising ``rx.memo`` with ``EventHandler`` props and recursion."""
    import json
    from collections.abc import Sequence
    from typing import TypedDict

    import reflex as rx

    class TreeNode(TypedDict):
        name: str
        children: Sequence["TreeNode"]

    class MemoState(rx.State):
        last_value: str = ""
        child_clicks: int = 0
        parent_clicks: int = 0
        submitted_note: str = ""
        numbers: rx.Field[list[int]] = rx.field(default_factory=lambda: [1, 2, 3, 4])
        order: list[str] = ["row-a", "row-b", "row-c"]
        tree: TreeNode = TreeNode(
            name="root",
            children=[
                TreeNode(name="child1", children=[]),
                TreeNode(
                    name="child2",
                    children=[TreeNode(name="grandchild1", children=[])],
                ),
            ],
        )

        @rx.event
        def set_last_value(self, value: str):
            self.last_value = value

        @rx.event
        def count_child(self):
            self.child_clicks += 1

        @rx.event
        def count_parent(self):
            self.parent_clicks += 1

        @rx.event
        def submit_note(self, form_data: dict[str, str]):
            self.submitted_note = form_data["note"]

        @rx.event
        def replace_tree(self):
            self.tree = TreeNode(
                name="root2",
                children=[TreeNode(name="only-child", children=[])],
            )

        @rx.event
        def reverse_order(self):
            self.order = list(reversed(self.order))

        @rx.event
        def replace_numbers(self):
            """Replace the source array for the frontend calculation."""
            self.numbers = [2, 4, 6, 8, 9]

    @rx.memo
    def my_memoed_component(
        some_value: rx.Var[str],
        event: rx.EventHandler[rx.event.passthrough_event_spec(str)],
    ) -> rx.Component:
        return rx.vstack(
            rx.button(some_value, id="memo-button", on_click=event(some_value)),
            rx.input(id="memo-input", on_change=event),
        )

    @rx.memo
    def forwarding_button(
        label: rx.Var[str], on_click: rx.EventHandler, rest: rx.RestProp
    ) -> rx.Component:
        return rx.el.button(label, rest, on_click=on_click)

    @rx.memo
    def tree_node(data: rx.vars.ObjectVar[TreeNode]) -> rx.Component:
        return rx.vstack(
            rx.text(data.name, class_name="tree-node-name"),
            rx.foreach(data.children, lambda child: tree_node(data=child)),
            class_name="pl-4 border-l",
        )

    @rx.memo
    def keyed_row(label: rx.Var[str]) -> rx.Component:
        # Uncontrolled input: its typed value lives in the DOM, not in state,
        # so React only preserves it across a reorder when the element keeps
        # its identity — i.e. when ``key`` is honored. ``label`` doubles as the
        # element id so each row is locatable after reordering.
        return rx.input(id=label)

    @rx.memo
    def framed(title: rx.Var[str], children: rx.Var[rx.Component]) -> rx.Component:
        # Stateful prop *and* a children slot: the auto-memoize pass wraps the
        # call site so the state hooks live in the generated wrapper, which
        # passes the page-rendered children straight through.
        return rx.vstack(
            rx.text(title, id="framed-title"),
            rx.box(children, id="framed-slot"),
        )

    @rx.memo(wrapper=None)
    def unwrapped_label(value: rx.Var[str]) -> rx.Component:
        # Compiled without the React ``memo`` wrapper: a bare function
        # component that must still render and follow its prop.
        return rx.text(value, id="unwrapped-label")

    @rx.memo
    def memo_row(
        item: rx.Var[str],
        position: rx.Var[int],
        label: rx.Var[str],
        on_pick: rx.EventHandler[rx.event.passthrough_event_spec(str)],
    ) -> rx.Component:
        """One row of ``memo_rows``, with client state of its own.

        Args:
            item: The loop item.
            position: The loop index.
            label: A prefix the row renders.
            on_pick: Called with the row's item.

        Returns:
            The row.
        """
        opened = rx.client_state(False, prefix="memoopened")
        return rx.hstack(
            rx.el.button(
                "toggle",
                id=f"memo-toggle-{position}",
                on_click=opened.set(~opened.value),
            ),
            rx.el.button("pick", id=f"memo-pick-{position}", on_click=on_pick(item)),
            rx.text(
                rx.cond(opened.value, f"{label}:open:{item}", f"{label}:closed:{item}"),
                id=f"memo-status-{position}",
            ),
        )

    @rx.memo
    def memo_rows(
        label: rx.Var[str],
        on_pick: rx.EventHandler[rx.event.passthrough_event_spec(str)],
    ) -> rx.Component:
        """Loop over the order inside an explicitly memoized container.

        Per-item client state inside the loop lives in an ``@rx.memo`` item
        function, whose instances each own their state.

        Args:
            label: A prefix every row renders.
            on_pick: Called with the picked row's item.

        Returns:
            The rows.
        """
        return rx.box(
            rx.foreach(
                MemoState.order,
                lambda item, position: memo_row(
                    item=item, position=position, label=label, on_pick=on_pick
                ),
            ),
            id="memo-rows",
        )

    @rx.memo
    def derived_count(divisor: rx.Var[int]) -> rx.Component:
        """Compute a filtered count from state in the generated component.

        Args:
            divisor: Keep numbers divisible by this value.

        Returns:
            The number of matching elements.
        """
        return rx.text(
            MemoState.numbers.filter(lambda number: number % divisor == 0).length(),
            # No ``id``: its ref write keeps React Compiler from compiling the memo.
            class_name="derived-count",
        )

    def client_counter(button_id: str, increment: str) -> rx.Component:
        """Create a counter that reads client state in its click callback.

        Args:
            button_id: The button ID.
            increment: JavaScript computing the next counter value. ``{value}``
                is the identifier the var binds its value to, and ``{source}``
                is that identifier as a string literal for ``eval``.

        Returns:
            A button exposing its counter value as a data attribute.
        """
        counter = rx.client_state(0)
        value = str(counter.value)
        return rx.button(
            "Increment client counter",
            id=button_id,
            custom_attrs={"data-count": counter.value},
            on_click=counter.set(
                rx.Var(
                    increment.format(value=value, source=json.dumps(value)),
                    _var_type=int,
                    _var_data=counter.value._get_all_var_data(),
                )
            ),
        )

    def index() -> rx.Component:
        return rx.vstack(
            rx.input(
                value=MemoState.router.session.client_token,
                read_only=True,
                id="token",
            ),
            rx.text(MemoState.last_value, id="memo-last-value"),
            client_counter("counter", "{value} + 1"),
            client_counter("eval_counter", "eval({source}) + 1"),
            client_counter("nested_eval_counter", "(() => eval({source}))() + 1"),
            my_memoed_component(
                some_value="memod_some_value", event=MemoState.set_last_value
            ),
            rx.button(
                "replace-tree", id="replace-tree", on_click=MemoState.replace_tree
            ),
            rx.box(tree_node(data=MemoState.tree), id="tree-root"),
            rx.button(
                "reverse-order", id="reverse-order", on_click=MemoState.reverse_order
            ),
            rx.box(
                rx.foreach(
                    MemoState.order, lambda item: keyed_row(label=item, key=item)
                ),
                id="keyed-rows",
            ),
            unwrapped_label(value=MemoState.last_value),
            derived_count(divisor=2),
            rx.button(
                "replace-numbers",
                id="replace-numbers",
                on_click=MemoState.replace_numbers,
            ),
            framed(
                rx.text(MemoState.last_value, id="framed-child"),
                title=MemoState.last_value,
            ),
            memo_rows(label=MemoState.last_value, on_pick=MemoState.set_last_value),
            rx.box(
                forwarding_button(
                    label="stop-propagation",
                    on_click=[MemoState.count_child, rx.stop_propagation],
                ),
                id="clickable-parent",
                on_click=MemoState.count_parent,
                padding="1em",
            ),
            rx.text(MemoState.child_clicks, id="child-clicks"),
            rx.text(MemoState.parent_clicks, id="parent-clicks"),
            rx.dialog.root(
                rx.dialog.trigger(rx.button("open-memo-dialog")),
                rx.dialog.content(
                    rx.dialog.title("Memo dialog"),
                    rx.form(
                        rx.input(name="note", default_value="from-dialog"),
                        rx.dialog.close(
                            forwarding_button(
                                label="memo-close",
                                type="button",
                                on_click=MemoState.count_child,
                            )
                        ),
                        rx.dialog.close(
                            forwarding_button(
                                label="memo-submit",
                                type="submit",
                                on_click=MemoState.count_child,
                            )
                        ),
                        on_submit=MemoState.submit_note,
                    ),
                ),
            ),
            rx.text(MemoState.submitted_note, id="submitted-note"),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(
    scope="module", params=[False, True], ids=["compiler-off", "compiler-on"]
)
def react_compiler(request: pytest.FixtureRequest) -> bool:
    """Select whether the app uses React Compiler.

    Args:
        request: Pytest fixture request containing the compiler flag.

    Returns:
        Whether to enable React Compiler.
    """
    return request.param


@pytest.fixture(scope="module")
def memo_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
    react_compiler: bool,
) -> Generator[AppHarness, None, None]:
    """Run the memo app in dev and prod with React Compiler off and on.

    Args:
        app_harness_env: The development or production app harness.
        tmp_path_factory: Pytest fixture for creating temporary directories.
        react_compiler: Whether to enable React Compiler.

    Yields:
        The running harness.
    """
    name = f"memoapp_{app_harness_env.__name__.lower()}_{int(react_compiler)}"
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("REFLEX_REACT_COMPILER", str(react_compiler))
        with app_harness_env.create(
            root=tmp_path_factory.mktemp(name),
            app_name=name,
            app_source=MemoApp,
        ) as harness:
            yield harness


def _load_page(page: Page, memo_app: AppHarness) -> None:
    """Navigate to the app and wait until it is hydrated and connected.

    Waits for the client token to appear so that event handlers are attached
    before the test interacts with the page.

    Args:
        page: Playwright page.
        memo_app: Running app harness.
    """
    assert memo_app.frontend_url is not None
    page.goto(memo_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")


def test_memo_event_handler_partial_application(
    memo_app: AppHarness, page: Page
) -> None:
    """Clicking a button whose ``on_click`` is ``event(some_value)`` dispatches it.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    expect(page.locator("#memo-last-value")).to_have_text("")
    page.click("#memo-button")
    expect(page.locator("#memo-last-value")).to_have_text("memod_some_value")


def test_memo_event_handler_raw_pass_through(memo_app: AppHarness, page: Page) -> None:
    """Typing into an input whose ``on_change`` is the raw handler dispatches it.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    page.locator("#memo-input").fill("typed_value")
    expect(page.locator("#memo-last-value")).to_have_text("typed_value")


def test_memo_bare_event_handler_applies_the_call_site_event_actions(
    memo_app: AppHarness, page: Page
) -> None:
    """A bare ``rx.EventHandler`` bound to a trigger gets the trigger's DOM event.

    The call site's ``stop_propagation`` keeps the click from reaching the
    clickable parent.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    parent_clicks = page.locator("#parent-clicks")
    page.get_by_role("button", name="stop-propagation").click()
    expect(page.locator("#child-clicks")).to_have_text("1")
    # Events run in order, so once a later one has run, a click that reached
    # the parent would have counted.
    page.click("#memo-button")
    expect(page.locator("#memo-last-value")).to_have_text("memod_some_value")
    expect(parent_clicks).to_have_text("0")
    page.locator("#clickable-parent").click(position={"x": 2, "y": 2})
    expect(parent_clicks).to_have_text("1")


def _click_in_memo_dialog(page: Page, button: str) -> None:
    """Open the memo dialog, click one of its memo buttons, and wait for it to close.

    Args:
        page: Playwright page.
        button: The name of the memo button to click.
    """
    page.get_by_role("button", name="open-memo-dialog").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name=button).click()
    expect(dialog).to_be_hidden()


def test_memo_button_in_dialog_close_closes_the_dialog(
    memo_app: AppHarness, page: Page
) -> None:
    """A memo button inside ``rx.dialog.close`` runs its handler and closes the dialog.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    _click_in_memo_dialog(page, "memo-close")
    expect(page.locator("#child-clicks")).to_have_text("1")


def test_memo_submit_button_in_dialog_close_submits_the_form(
    memo_app: AppHarness, page: Page
) -> None:
    """A memo submit button inside ``rx.dialog.close`` submits its form, then closes.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    _click_in_memo_dialog(page, "memo-submit")
    expect(page.locator("#child-clicks")).to_have_text("1")
    expect(page.locator("#submitted-note")).to_have_text("from-dialog")


def test_memo_recursive_tree_render(memo_app: AppHarness, page: Page) -> None:
    """A self-referencing component memo renders nested children via ``rx.foreach``.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    tree_root = page.locator("#tree-root")
    node_names = tree_root.locator(".tree-node-name")
    expect(node_names).to_have_count(4)
    expect(node_names).to_have_text(["root", "child1", "child2", "grandchild1"])


def test_memo_recursive_tree_reacts_to_state(memo_app: AppHarness, page: Page) -> None:
    """Replacing the tree in state re-renders the recursive memo with new data.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    node_names = page.locator("#tree-root .tree-node-name")
    expect(node_names).to_have_count(4)

    page.click("#replace-tree")

    expect(node_names).to_have_count(2)
    expect(node_names).to_have_text(["root2", "only-child"])


def test_memo_key_preserves_identity_across_reorder(
    memo_app: AppHarness, page: Page
) -> None:
    """``key`` on a memo under ``rx.foreach`` drives React's reconciliation.

    Each row is a memo with an uncontrolled input keyed by its label. Type a
    distinct value into each, reverse the list, and the values must follow
    their labels rather than their positions — which only happens if the
    ``key`` reaches React. (``rx.foreach`` would otherwise key by index, giving
    positional identity, so this asserts the explicit ``key`` is honored.)

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    rows = page.locator("#keyed-rows input")
    expect(rows).to_have_count(3)
    for row_id in ("row-a", "row-b", "row-c"):
        page.locator(f"#{row_id}").fill(row_id.upper())

    page.click("#reverse-order")

    # Order reversed (positional proof the reorder happened) ...
    expect(rows.first).to_have_attribute("id", "row-c")
    expect(rows.last).to_have_attribute("id", "row-a")
    # ... while each row kept the value typed into it, by key, not by slot.
    for row_id in ("row-a", "row-b", "row-c"):
        expect(page.locator(f"#{row_id}")).to_have_value(row_id.upper())


def test_memo_stateful_prop_and_children_update(
    memo_app: AppHarness, page: Page
) -> None:
    """A memo bound to state renders its children and follows state changes.

    The call site binds a state Var to a prop and passes children positionally,
    so the auto-memoize pass hoists the state hooks into a generated wrapper
    that feeds both the prop and the page-rendered children.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    expect(page.locator("#framed-title")).to_have_text("")
    expect(page.locator("#framed-child")).to_have_text("")

    page.locator("#memo-input").fill("framed_update")

    expect(page.locator("#framed-title")).to_have_text("framed_update")
    expect(page.locator("#framed-slot").locator("#framed-child")).to_have_text(
        "framed_update"
    )


def test_memo_wrapper_none_renders_and_updates(
    memo_app: AppHarness, page: Page
) -> None:
    """A ``wrapper=None`` memo renders as a bare function component.

    The compiled module exports the component without React's ``memo``
    wrapper; it must still mount and re-render when its prop changes.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    expect(page.locator("#unwrapped-label")).to_have_text("")
    page.locator("#memo-input").fill("unwrapped_update")
    expect(page.locator("#unwrapped-label")).to_have_text("unwrapped_update")


def test_foreach_inside_an_explicit_memo_keeps_client_state_per_item(
    memo_app: AppHarness, page: Page
) -> None:
    """An ``@rx.memo`` item function scopes client state per loop item.

    Each rendered row is its own memo instance, so its unnamed client state is
    its own. The rows also use the outer memo's parameters, passed down as
    ordinary props.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)

    expect(page.locator("#memo-status-0")).to_have_text(":closed:row-a")
    expect(page.locator("#memo-status-1")).to_have_text(":closed:row-b")

    page.locator("#memo-toggle-1").click()

    expect(page.locator("#memo-status-1")).to_have_text(":open:row-b")
    expect(page.locator("#memo-status-0")).to_have_text(":closed:row-a")
    expect(page.locator("#memo-status-2")).to_have_text(":closed:row-c")

    # The outer memo's parameters reach every row: the label as a value, the
    # handler as a callback the row invokes with its own item.
    page.locator("#memo-input").fill("tag")
    expect(page.locator("#memo-status-0")).to_have_text("tag:closed:row-a")
    expect(page.locator("#memo-status-1")).to_have_text("tag:open:row-b")
    page.locator("#memo-pick-2").click()
    expect(page.locator("#memo-last-value")).to_have_text("row-c")
    expect(page.locator("#memo-status-1")).to_have_text("row-c:open:row-b")


def test_memo_derived_array_updates(memo_app: AppHarness, page: Page) -> None:
    """Derived values stay current after unrelated writes and array replacement.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
    """
    _load_page(page, memo_app)
    count = page.locator(".derived-count")
    expect(count).to_have_text("2")

    page.locator("#memo-input").fill("before replacement")
    expect(page.locator("#memo-last-value")).to_have_text("before replacement")
    expect(count).to_have_text("2")

    page.click("#replace-numbers")
    expect(count).to_have_text("4")

    page.locator("#memo-input").fill("after replacement")
    expect(page.locator("#memo-last-value")).to_have_text("after replacement")
    expect(count).to_have_text("4")


def test_react_compiler_transforms_generated_components(
    memo_app: AppHarness, react_compiler: bool, page: Page
) -> None:
    """Verify the actual served app component uses the compiler runtime.

    Args:
        memo_app: Running app harness.
        react_compiler: Whether React Compiler should be active.
        page: Playwright page.
    """
    if isinstance(memo_app, AppHarnessProd):
        pytest.skip("Vite serves individual source modules only in development")
    _load_page(page, memo_app)
    web_dir = memo_app.app_path / ".web"
    modules = [
        path
        for path in (web_dir / "app_components").rglob("*.jsx")
        if '"derived-count"' in path.read_text()
    ]
    assert len(modules) == 1
    assert memo_app.frontend_url is not None
    module_url = f"{memo_app.frontend_url.rstrip('/')}/{modules[0].relative_to(web_dir).as_posix()}"
    response = page.request.get(module_url)
    assert response.ok
    assert ("compiler-runtime" in response.text()) is react_compiler


@pytest.mark.parametrize(
    "button_id", ["counter", "eval_counter", "nested_eval_counter"]
)
def test_memo_client_counter(memo_app: AppHarness, page: Page, button_id: str) -> None:
    """Direct and eval'd client-state reads must not leave callbacks stale.

    Args:
        memo_app: Running app harness.
        page: Playwright page.
        button_id: The counter button ID.
    """
    _load_page(page, memo_app)
    counter = page.locator(f"#{button_id}")
    for value in range(1, 4):
        counter.click()
        expect(counter).to_have_attribute("data-count", str(value))


@pytest.mark.parametrize(
    ("case", "callback", "generated"),
    [
        ("captured", "() => setValue(Δvalue + 1)", True),
        ("shadowed", "() => setValue(Δvalue => Δvalue + 1)", True),
        (
            "mixed_scopes",
            "() => { [0].map(Δvalue => Δvalue + 1); setValue(Δvalue + 1); }",
            True,
        ),
        (
            "text_and_keys",
            '() => { console.log("Δvalue", {unused: 1}); setValue(1); }',
            True,
        ),
        ("manual", "() => setValue(Δvalue + 1)", False),
    ],
)
def test_react_compiler_callback_dependencies(
    memo_app: AppHarness,
    react_compiler: bool,
    page: Page,
    case: str,
    callback: str,
    generated: bool,
) -> None:
    """Compile generated callbacks by binding scope while preserving manual hooks.

    Args:
        memo_app: Running app harness.
        react_compiler: Whether React Compiler should be active.
        page: Playwright page.
        case: The module name for this dependency scenario.
        callback: A callback containing captured or shadowed bindings.
        generated: Whether the callback has Reflex's generated name.
    """
    if isinstance(memo_app, AppHarnessProd):
        pytest.skip("Vite serves individual source modules only in development")
    name = "on_click_" + "0" * 32 if generated else "manual_callback"
    module = f"app_components/dependency_probe_{case}.jsx"
    (memo_app.app_path / ".web" / module).write_text(
        f"""
import {{useCallback, useState}} from "react";
import {{jsx}} from "@emotion/react";
export default function Component() {{
  const [Δvalue, setValue] = useState(0);
  const [unused, setUnused] = useState(0);
  const {name} = useCallback({callback}, [Δvalue, setValue, unused, setUnused]);
  return jsx("button", {{onClick: {name}}}, Δvalue);
}}
"""
    )
    assert memo_app.frontend_url is not None
    response = page.request.get(f"{memo_app.frontend_url.rstrip('/')}/{module}")
    assert response.ok
    assert ("compiler-runtime" in response.text()) is (react_compiler and generated)
