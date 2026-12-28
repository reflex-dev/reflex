"""Tests for reflex_base.client_state."""

import re
from collections.abc import Callable
from typing import Any, cast

import pytest
from reflex_base.client_state import ClientStateVar, client_state
from reflex_base.components.client_state_context import CLIENT_STATE_APP_WRAP_PRIORITY
from reflex_base.components.component import Component
from reflex_base.components.memo import MEMOS
from reflex_base.components.memoize_helpers import get_memoized_event_triggers
from reflex_base.constants import Dirs
from reflex_base.event import Event
from reflex_base.registry import RegistrationContext
from reflex_base.utils.exceptions import ClientStateConflictError, VarTypeError
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.function import FunctionVar

import reflex as rx
from reflex.compiler import compiler


def _hook(cs: ClientStateVar) -> str:
    """Get the single hook a client state var contributes.

    Args:
        cs: The client state var.

    Returns:
        The hook source line.
    """
    hooks = list(cs._var_data.hooks)  # pyright: ignore [reportOptionalMemberAccess]
    assert len(hooks) == 1, f"expected exactly one hook, got {hooks}"
    return hooks[0]


def _setter_hook(cs: ClientStateVar) -> str:
    """Get the single hook a client state var's setter contributes.

    Args:
        cs: The client state var.

    Returns:
        The hook source line.
    """
    hooks = list(cs.set._var_data.hooks)  # pyright: ignore [reportOptionalMemberAccess]
    assert len(hooks) == 1, f"expected exactly one hook, got {hooks}"
    return hooks[0]


def _hooks_ending_with_client_state(cs: ClientStateVar) -> list[str]:
    """Get every hook a client state var contributes, its own hook last.

    A var whose default is itself a Var contributes that default's hooks too;
    they have to be declared before the ``useClientState`` line that reads them.

    Args:
        cs: The client state var.

    Returns:
        The hook source lines, in emission order.
    """
    var_data = cs._get_all_var_data()
    assert var_data is not None
    hooks = list(var_data.hooks)
    assert "useClientState(" in hooks[-1], (
        f"expected the client state hook to come last, got {hooks}"
    )
    return hooks


def _app_wraps(var_data: VarData | None) -> list[tuple[int, str]]:
    """Summarize the app wraps a VarData carries.

    Args:
        var_data: The var data to inspect.

    Returns:
        A list of (priority, tag) pairs.
    """
    assert var_data is not None
    return [(priority, wrap.tag or "") for priority, wrap in var_data.app_wraps]  # pyright: ignore [reportAttributeAccessIssue]


def test_single_hook_no_useState() -> None:
    """A global var's value and setter emit one hook each, no raw useState/useId."""
    cs = client_state(0, name="counter")
    assert (
        _hook(cs) == 'const [counterRxClientState] = useClientState(0, "counter", true)'
    )
    assert _setter_hook(cs) == (
        'const counterRxClientStateSet = useClientStateSetter(0, "counter", true)'
    )


def test_omitted_default_emits_valid_javascript() -> None:
    """No default must still emit a syntactically valid hook call.

    Regression: an empty default expression rendered as
    ``useClientState(, "name")`` once the store name became a second argument,
    which is a syntax error that breaks the whole page build.
    """
    cs = client_state(name="counter")
    assert _hook(cs) == (
        'const [counterRxClientState] = useClientState(undefined, "counter", true)'
    )
    assert _setter_hook(cs) == (
        "const counterRxClientStateSet = "
        'useClientStateSetter(undefined, "counter", true)'
    )


def test_unnamed_var_is_scoped_not_global() -> None:
    """An unnamed var still gets a name, but no flag escaping it to the root."""
    cs = client_state(default=False)
    assert _hook(cs).endswith(f'useClientState(false, "{cs._state_name}")')
    assert not cs._is_global


def test_named_var_is_global() -> None:
    """Naming a var is what makes it app-wide and backend-addressable."""
    cs = client_state(False, name="shared")
    assert _hook(cs).endswith('useClientState(false, "shared", true)')
    assert cs._is_global


def test_hook_imports_use_client_state() -> None:
    """Each hook carries the import of the function it calls."""
    cs = client_state(0, name="x")
    for var, tag in ((cs.value, "useClientState"), (cs.set, "useClientStateSetter")):
        var_data = var._get_all_var_data()
        assert var_data is not None
        imports = dict(var_data.imports)
        assert [i.tag for i in imports[f"$/{Dirs.CLIENT_STATE_PATH}"]] == [tag]


@pytest.mark.parametrize("name", ["x", None])
def test_provider_app_wrap_declared(name: str | None) -> None:
    """The provider is requested either way; the hook always uses context."""
    cs = client_state(0, name=name)
    assert _app_wraps(cs._var_data) == [
        (CLIENT_STATE_APP_WRAP_PRIORITY, "ClientStateProvider")
    ]


def test_two_vars_dedupe_to_one_provider() -> None:
    """Two client state vars must not conflict over the app-wrap slot."""
    from reflex_base.vars.base import insert_app_wraps

    target: dict[tuple[int, str], Any] = {}
    for name in ("a", "b"):
        cs = client_state(0, name=name)
        insert_app_wraps(target, cs._var_data.app_wraps)  # pyright: ignore [reportOptionalMemberAccess]
    assert list(target) == [(CLIENT_STATE_APP_WRAP_PRIORITY, "ClientStateProvider")]


def test_value_is_marked_identifier() -> None:
    """``value`` renders the marked local binding."""
    cs = client_state(0, name="counter")
    assert str(cs.value) == "counterRxClientState"


def test_set_bare_is_event_chain() -> None:
    """``set`` renders the bare setter and is usable as an event trigger value."""
    from reflex_base.event import EventChain

    cs = client_state(0, name="counter")
    assert str(cs.set) == "counterRxClientStateSet"
    assert cs.set._var_type is EventChain


def test_set_bound_value() -> None:
    """Calling ``set`` binds a value in a zero-arg wrapper."""
    cs = client_state(0, name="counter")
    assert str(cs.set(42)) == "(() => (counterRxClientStateSet(42)))"


@pytest.mark.parametrize("name", ["counter", None])
def test_set_carries_hook_import_and_app_wrap(name: str | None) -> None:
    """The setter must drag in its own hook, import and provider.

    A component that only sets the value (a sibling of the one rendering it)
    compiles into its own memo body, so the setter has to bring the hook that
    binds the slot. Unlike the ``useState`` implementation this replaced, that
    is right for a scoped var too: the slot lives in the shared scope store,
    not in a private per-component copy, so a setter-only writer is seen by
    every reader in the scope.

    Args:
        name: A name makes the var global; ``None`` scopes it.
    """
    cs = client_state(0, name=name)
    for setter in (cs.set, cs.set(42)):
        var_data = setter._get_all_var_data()
        assert var_data is not None
        assert any("useClientState" in hook for hook in var_data.hooks)
        assert f"$/{Dirs.CLIENT_STATE_PATH}" in dict(var_data.imports)
        assert _app_wraps(var_data) == [
            (CLIENT_STATE_APP_WRAP_PRIORITY, "ClientStateProvider")
        ]


@pytest.mark.parametrize("name", ["counter", None])
@pytest.mark.parametrize(
    ("make_component", "reads"),
    [
        (lambda cs: rx.el.input(on_change=cs.set), ("set",)),
        (lambda cs: rx.el.button(on_click=cs.set(1)), ("set",)),
        (lambda cs: rx.el.button(on_click=cs.set(lambda v: v + 1)), ("set",)),
        (lambda cs: rx.el.button(on_click=cs.set_value(1)), ("set",)),
        (lambda cs: rx.el.button(on_click=cs.set(cs.value + 1)), ("set", "value")),
        (
            lambda cs: rx.el.button(on_click=rx.cond(cs.value, cs.set(0), cs.set(1))),
            ("value", "set"),
        ),
    ],
    ids=["bare", "bound", "updater", "set_value", "read_and_set", "cond"],
)
def test_trigger_subscribes_to_the_value_only_when_it_reads_it(
    make_component: Callable[[ClientStateVar], Component],
    reads: tuple[str, ...],
    name: str | None,
) -> None:
    """A trigger that only writes a var neither subscribes to it nor depends on it.

    ``useClientState`` re-renders its component on every change, so a writer
    that brought it along re-rendered on every write it made.

    Args:
        make_component: Builds a component whose trigger uses the var.
        reads: The accessors the trigger uses, in the order it declares them.
        name: A name makes the var global; ``None`` scopes it.
    """
    cs = client_state(0, name=name)
    component = make_component(cs)
    trigger = next(iter(component.event_triggers))
    with RegistrationContext.ensure_context().fork():
        wrapper = get_memoized_event_triggers(component)[trigger]
    var_data = wrapper._get_all_var_data()
    assert var_data is not None

    args = f'0, "{cs._state_name}"' + (", true" if name else "")
    declarations = {
        "value": (
            f"const [{cs._getter_name}] = useClientState({args})",
            cs._getter_name,
        ),
        "set": (
            f"const {cs._setter_name} = useClientStateSetter({args})",
            cs._setter_name,
        ),
    }
    deps = ", ".join(declarations[read][1] for read in reads)
    callback = (
        f"const {wrapper!s} = useCallback("
        f"{LiteralVar.create(component.event_triggers[trigger])!s}, [{deps}])"
    )
    assert list(var_data.hooks) == [
        *(declarations[read][0] for read in reads),
        callback,
    ]


@pytest.mark.parametrize(
    ("default", "fn", "expected"),
    [
        (
            0,
            lambda v: v + 1,
            "(() => (xRxClientStateSet(((prev{n}RxClientStateArg) => (prev{n}RxClientStateArg + 1)))))",
        ),
        (
            False,
            lambda v: ~v,  # noqa: FURB118 - a lambda is what is under test
            "(() => (xRxClientStateSet(((prev{n}RxClientStateArg) => !(prev{n}RxClientStateArg)))))",
        ),
        (
            "",
            lambda v: v.upper(),
            "(() => (xRxClientStateSet(((prev{n}RxClientStateArg) => prev{n}RxClientStateArg.toUpperCase()))))",
        ),
    ],
)
def test_set_functional_updater_is_typed(default: Any, fn: Any, expected: str) -> None:
    """A lambda is traced against a placeholder typed like the var."""
    cs = client_state(default, name="x")
    rendered = str(cs.set(fn))
    # The placeholder counter is process-global; recover it from the output.
    n = rendered.split("prev", 1)[1].split("RxClientState", 1)[0]
    assert rendered == expected.format(n=n)


def test_set_zero_arg_callable_is_plain_value() -> None:
    """A zero-argument callable is treated as the value, not an updater."""
    cs = client_state(0, name="x")
    assert str(cs.set(lambda: 7)) == "(() => (xRxClientStateSet(7)))"


def test_set_rejects_multi_arg_callable() -> None:
    """An updater may only take the current value."""
    cs = client_state(0, name="x")
    with pytest.raises(VarTypeError):
        cs.set(lambda a, b: a + b)  # pyright: ignore [reportCallIssue]  # noqa: FURB118 - a lambda is what is under test


def test_set_passes_function_var_through() -> None:
    """A FunctionVar is passed straight through as a runtime updater."""
    cs = client_state(0, name="x")
    updater = Var("(p) => p + 1").to(FunctionVar)
    assert str(cs.set(updater)) == "(() => (xRxClientStateSet((p) => p + 1)))"


def test_set_declares_event_arg() -> None:
    """A value built from a trigger argument makes the wrapper declare it."""
    from reflex_base.event import EventChain, input_event

    cs = client_state("", name="x")
    # ``input_event`` hands the lambda ``_e.target.value``, built on the
    # trigger's ``_e`` placeholder.
    fn: Any = lambda value: cs.set(value)  # noqa: E731
    chain = str(Var.create(EventChain.create(fn, args_spec=cast("Any", input_event))))
    assert '((_e) => (xRxClientStateSet(_e?.["target"]?.["value"])))' in chain


def _bound(fn: Any, *arg_types: type) -> str:
    """Render ``fn`` bound to a trigger whose arguments have ``arg_types``.

    Args:
        fn: The event lambda.
        *arg_types: The trigger's argument types, in order.

    Returns:
        The compiled event chain.
    """
    from reflex_base.event import EventChain, passthrough_event_spec

    return str(
        Var.create(EventChain.create(fn, args_spec=passthrough_event_spec(*arg_types)))
    )


def test_set_declares_event_arg_read_through_an_operation() -> None:
    """A trigger argument used in a compound value is declared by the wrapper."""
    cs = client_state(0, name="x")
    assert "((_ev_0) => (xRxClientStateSet((_ev_0 + 42))))" in _bound(
        lambda x: cs.set(x + 42), int
    )


def test_set_declares_every_trigger_arg_up_to_the_last_one_read() -> None:
    """Arguments arrive positionally, so the declaration keeps the trigger's order."""
    cs = client_state(0, name="x")
    assert "((_ev_0, _ev_1) => (xRxClientStateSet((_ev_1 - _ev_0))))" in _bound(
        lambda a, b: cs.set(b - a), int, int
    )
    # A skipped leading argument is still declared, or the one read would bind
    # to the wrong position.
    assert "((_ev_0, _ev_1) => (xRxClientStateSet(_ev_1)))" in _bound(
        lambda a, b: cs.set(b), int, int
    )
    assert "((_ev_0) => (xRxClientStateSet(_ev_0)))" in _bound(
        lambda a, b: cs.set(a), int, int
    )


def test_trigger_arg_inside_a_nested_lambda_is_declared() -> None:
    """A value mapping over a list with a lambda that reads the arg declares it."""
    cs = client_state(0, name="x")
    items = Var.create([1, 2]).to(list[int])
    chain = _bound(lambda e: cs.set(items.map(lambda item: item + e).length()), int)
    assert re.search(
        r"\(\(_ev_0\) => \(xRxClientStateSet\(\[1, 2\]\.map\(\(\(\w+\) => \(\w+ \+ _ev_0\)\)\)\.length\)\)\)",
        chain,
    ), chain


def test_updater_closing_over_a_trigger_arg_declares_it() -> None:
    """A functional updater reading a trigger argument gets it from the wrapper."""
    cs = client_state(0, name="x")
    chain = _bound(lambda e: cs.set(lambda prev: prev + e), int)
    assert re.search(
        r"\(\(_ev_0\) => \(xRxClientStateSet\(\(\((prev\d+RxClientStateArg)\) => \(\1 \+ _ev_0\)\)\)\)\)",
        chain,
    ), chain


def test_underscore_named_var_is_not_mistaken_for_event_arg() -> None:
    """A marked identifier is an in-scope binding, never a trigger parameter."""
    private = client_state("", name="_private")
    other = client_state("", name="other")
    assert (
        str(other.set(private.value))
        == "(() => (otherRxClientStateSet(_privateRxClientState)))"
    )


@pytest.mark.parametrize(
    "reserved",
    [
        "class",
        "const",
        "let",
        "var",
        "function",
        "return",
        "new",
        "delete",
        "default",
        "typeof",
        "await",
        "if",
        "for",
    ],
)
def test_reserved_words_are_safe(reserved: str) -> None:
    """A JS reserved word is a legal name; the marker keeps the codegen valid."""
    cs = client_state(1, name=reserved)
    # The store key stays the bare word so the backend can still address it.
    assert _hook(cs) == (
        f'const [{reserved}RxClientState] = useClientState(1, "{reserved}", true)'
    )
    assert _setter_hook(cs) == (
        f"const {reserved}RxClientStateSet = "
        f'useClientStateSetter(1, "{reserved}", true)'
    )
    assert cs._state_name == reserved


def test_camel_case_names_get_distinct_setters() -> None:
    """``myVar`` and ``myvar`` must not collapse onto one setter binding."""
    assert (
        client_state(name="myVar")._setter_name
        != client_state(name="myvar")._setter_name
    )


def test_var_name_rejects_var() -> None:
    """A Var name would only exist at runtime, so it is rejected."""
    with pytest.raises(ValueError, match="not a Var"):
        client_state(name=Var("dynamic"))  # pyright: ignore [reportArgumentType]


@pytest.mark.parametrize("bad", ["1foo", "my-name", "a b", "", "a.b", "count\n"])
def test_var_name_must_be_identifier(bad: str) -> None:
    """The name is emitted as a JS identifier, so it has to be one."""
    with pytest.raises(ValueError, match="identifier"):
        client_state(name=bad)


def test_generated_names_are_sequential_and_distinct() -> None:
    """Unnamed vars get distinct, counter-derived names."""
    names = [client_state()._state_name for _ in range(3)]
    assert len(set(names)) == 3
    assert all(name.startswith("cs$") for name in names)
    numbers = [int(name.removeprefix("cs$")) for name in names]
    assert numbers == sorted(numbers)


def test_generated_names_unaffected_by_unrelated_var_names() -> None:
    """An unrelated placeholder draw must not shift the client state sequence."""
    from reflex_base.vars.base import get_unique_variable_name

    before = int(client_state()._state_name.removeprefix("cs$"))
    get_unique_variable_name()
    rx.Var.create([1, 2, 3]).to(list).map(lambda x: x)  # pyright: ignore [reportAttributeAccessIssue]
    after = int(client_state()._state_name.removeprefix("cs$"))
    assert after == before + 1


def test_push_builds_wire_event() -> None:
    """``push`` sends a first-class client-state event, not an eval'd script."""
    cs = client_state(0, name="counter")
    spec = cs.push(5)
    assert spec.handler.fn.__qualname__ == "_client_state_set"
    assert {str(k): str(v) for k, v in spec.args} == {
        "var_name": '"counter"',
        "value": "5",
    }


def test_retrieve_builds_wire_event() -> None:
    """``retrieve`` sends a first-class client-state event with a callback slot."""
    cs = client_state(0, name="counter")
    args = {str(k): str(v) for k, v in cs.retrieve().args}
    assert cs.retrieve().handler.fn.__qualname__ == "_client_state_get"
    assert args["var_name"] == '"counter"'
    assert "callback" in args


def test_global_accessors_render_module_functions() -> None:
    """The escape hatch reads and writes through the module-level functions."""
    cs = client_state(0, name="counter")
    assert str(cs.global_value) == 'getClientState("counter")'
    assert str(cs.global_set) == '((value) => setClientState("counter", value))'


def test_global_accessors_carry_no_hook() -> None:
    """The escape hatch must work in any scope, so it drags in no hook."""
    cs = client_state(0, name="counter")
    for accessor in (cs.global_value, cs.global_set):
        var_data = accessor._get_all_var_data()
        assert var_data is not None
        assert not var_data.hooks
        assert f"$/{Dirs.CLIENT_STATE_PATH}" in dict(var_data.imports)
        assert _app_wraps(var_data) == [
            (CLIENT_STATE_APP_WRAP_PRIORITY, "ClientStateProvider")
        ]


@pytest.mark.parametrize(
    "accessor",
    ["push", "retrieve", "global_value", "global_set"],
)
def test_name_addressed_paths_require_global(accessor: str) -> None:
    """An anonymous slot has no name, so nothing can address it."""
    cs = client_state(default=0)
    with pytest.raises(ValueError, match="scoped to the component tree"):
        if accessor == "push":
            cs.push(1)
        elif accessor == "retrieve":
            cs.retrieve()
        else:
            getattr(cs, accessor)


def test_set_value_delegates_and_deprecates(caplog: pytest.LogCaptureFixture) -> None:
    """``set_value`` still works, and says to use ``set``."""
    cs = client_state(0, name="counter")
    assert str(cs.set_value(42)) == str(cs.set(42))
    assert "set_value" in caplog.text


def test_var_renders_as_null() -> None:
    """The var object itself renders as null so it can sit in a component tree."""
    assert str(client_state(0, name="x")) == "null"


def test_acceptance_throttle_controlled_input_compiles() -> None:
    """A memo composing local client state, `.set` bare and bound, and chains.

    This is the target ergonomics for the promoted API: two unnamed local vars
    in one component, `.set` attached bare to a trigger and called with a memo
    prop Var, and both forms mixed in one event-chain list.
    """
    created: list[ClientStateVar] = []

    @rx.memo
    def debounce_controlled_input(
        value: rx.Var[str],
        on_change: rx.EventHandler,
        debounce_ms: rx.Var[int],
        rest: rx.RestProp,
    ) -> rx.Component:
        lc_var = rx.client_state()
        lc_last_var = rx.client_state()
        created.extend((lc_var, lc_last_var))
        return rx.el.input(
            rest,
            rx.cond(
                value != lc_var.value,
                rx.fragment(),
            ),
            rx.fragment(
                key=value,
                on_mount=[lc_var.set(value), lc_last_var.set(value)],
            ),
            value=lc_var.value,
            on_change=[lc_last_var.set(lc_var.value), lc_var.set],
        )

    component = debounce_controlled_input(
        value="hello", on_change=rx.noop(), debounce_ms=200, class_name="x"
    )
    assert component.render()

    definition = MEMOS["DebounceControlledInput", __name__]
    files, _ = compiler.compile_memo_components((definition,))
    code = "\n".join(c for _, c in files)

    lc, lc_last = created
    declarations = [
        line
        for line in map(str.strip, code.splitlines())
        if line.startswith("const ") and "useClientState" in line
    ]
    # Only the read var subscribes, and neither escapes to the root scope (a
    # named var would pass a trailing `true`).
    assert sorted(declarations) == sorted([
        f'const [{lc._getter_name}] = useClientState(undefined, "{lc._state_name}")',
        f'const {lc._setter_name} = useClientStateSetter(undefined, "{lc._state_name}")',
        (
            f"const {lc_last._setter_name} = "
            f'useClientStateSetter(undefined, "{lc_last._state_name}")'
        ),
    ])
    assert 'from "$/utils/client_state"' in code


def test_set_binds_memo_prop_var_without_declaring_an_arg() -> None:
    """A memo prop is an in-scope binding, so the wrapper takes no parameter."""
    captured: dict[str, rx.Var] = {}

    @rx.memo
    def comp(value: rx.Var[str]) -> rx.Component:
        captured["value"] = value
        return rx.el.input(value=value)

    comp(value="x")
    cs = rx.client_state("", name="target")
    assert (
        str(cs.set(captured["value"]))
        == "(() => (targetRxClientStateSet(valueRxMemo)))"
    )


def test_set_with_no_argument_is_the_bare_setter() -> None:
    """``cs.set()`` is the same forwarding setter as ``cs.set``."""
    cs = client_state(0, name="counter")
    assert str(cs.set()) == str(cs.set) == "counterRxClientStateSet"


def test_hash_distinguishes_vars() -> None:
    """Vars are hashable and distinct names hash differently."""
    a = client_state(0, name="a")
    b = client_state(0, name="b")
    assert hash(a) != hash(b)
    assert len({a, b, a}) == 2


def test_var_name_rejects_non_string() -> None:
    """A non-string, non-Var name is rejected."""
    with pytest.raises(ValueError, match="must be a string"):
        client_state(name=5)  # pyright: ignore [reportArgumentType]


def test_var_default_is_used_directly() -> None:
    """A Var default is embedded as-is and sets the var's type."""
    cs = client_state(Var("someExpr").to(int), name="x")
    assert "useClientState(someExpr" in _hook(cs)
    assert cs._var_type is int


def test_derived_var_default_brings_its_hook_and_import() -> None:
    """A default whose var data is only reachable through the operation graph.

    ``Var.guess_type()`` returns a cast wrapper whose own ``_var_data`` is
    ``None``; the hook and import live on the var it wraps and must still be
    collected, or the default compiles to a dangling identifier.
    """
    from reflex_base.utils.imports import ImportVar
    from reflex_base.vars.base import Var, VarData

    seed = Var(
        _js_expr="seed",
        _var_type=int,
        _var_data=VarData(
            hooks={"const seed = useSeed()": None},
            imports={"$/utils/seed": [ImportVar(tag="useSeed")]},
        ),
    ).guess_type()
    cs = client_state(seed, name="seeded")

    # The declaration comes first; ``useClientState`` reading it comes last.
    assert _hooks_ending_with_client_state(cs) == [
        "const seed = useSeed()",
        'const [seededRxClientState] = useClientState(seed, "seeded", true)',
    ]
    var_data = cs._get_all_var_data()
    assert var_data is not None
    assert "useSeed" in str(dict(var_data.imports))


def test_state_var_default_brings_its_state_wiring() -> None:
    """A state var default carries its own hook too, not just loop vars."""

    class ClientStateDefaultState(rx.State):
        seed: str = "from state"

    cs = client_state(ClientStateDefaultState.seed, name="seeded_from_state")

    hooks = _hooks_ending_with_client_state(cs)
    # The state's context declaration precedes the ``useClientState`` line that
    # reads the field off it, whatever hook the state layer renders it with.
    declared = [hook.split(" = ")[0].removeprefix("const ") for hook in hooks[:-1]]
    assert any(f"useClientState({name}.seed" in hooks[-1] for name in declared), hooks

    # Every accessor compiled into its own memo body needs the state context
    # too, or a setter-only sibling emits ``useClientState(<state>.seed)`` with
    # nothing declaring ``<state>``.
    default_var_data = cast("Var", ClientStateDefaultState.seed)._get_all_var_data()
    assert default_var_data is not None
    for var in (cs, cs.value, cs.set, cs.set("changed")):
        var_data = var._get_all_var_data()
        assert var_data is not None
        assert var_data.state == default_var_data.state
        assert set(default_var_data.hooks) <= set(var_data.hooks)


def test_retrieve_with_callback_serializes_the_handler() -> None:
    """``retrieve(callback)`` embeds the queued-events callback in the payload."""

    class RetrieveState(rx.State):
        value: str = ""

        def got(self, value: str):
            self.value = value

    cs = client_state(0, name="counter")
    args = {str(k): str(v) for k, v in cs.retrieve(RetrieveState.got).args}
    assert args["var_name"] == '"counter"'
    assert "addEvents" in args["callback"]
    assert "got" in args["callback"]


def test_push_plain_value_uses_json_payload() -> None:
    """A concrete value crosses the wire as JSON, not as JS source."""
    from reflex_base.event import fix_events

    cs = client_state(0, name="counter")
    event = fix_events([cs.push({"a": 1})], token="tok")[0]
    assert event.name.endswith("_client_state_set")
    assert event.payload == {"var_name": "counter", "value": {"a": 1}}


def test_push_var_is_evaluated_on_the_client() -> None:
    """A Var is a client-side expression, so it must not be sent as its text.

    A JSON payload would deliver the literal source, so a Var keeps the evaluated
    path, reaching the store through ``refs``. The imports of both sides come
    along, for a page that compiles the push into a trigger instead of receiving
    it as a script.
    """
    cs = client_state(0, name="counter")
    other = client_state("", name="other")
    spec = cs.push(other.global_value.to(str) + "!")
    (event,) = Event.from_event_type(spec)
    assert event.name == "_call_function"
    assert event.payload == {
        "function": '(() => (refs["__client_state"].set("counter", (getClientState("other")+"!"))))',
        "callback": None,
    }
    (_, function), _ = spec.args
    assert function._get_all_var_data() == VarData.merge(
        VarData(imports={f"$/{Dirs.STATE_PATH}": [ImportVar(tag="refs")]}),
        other.global_value._get_all_var_data(),
    )


def test_backend_events_use_the_shared_store() -> None:
    """``push`` and ``retrieve`` work for a var no component renders.

    Asserted against the shipped ``runtime.js``: the backend event branches go
    to the store singleton, and the store is published on ``refs`` at import
    for ``run_script`` code, so neither depends on a provider being mounted.
    """
    from reflex_base.constants import Templates

    state_js = (Templates.Dirs.WEB_TEMPLATE / "utils" / "runtime.js").read_text()
    assert "refs[CLIENT_STATE_REF] = getClientStore()" in state_js
    set_branch = state_js.split("  _client_state_set: ")[1].split("\n\n")[0]
    assert set_branch == (
        "(event) => {\n"
        "    setClientState(event.payload.var_name, event.payload.value);\n"
        "  },"
    )
    get_branch = state_js.split("  _client_state_get: ")[1].split("\n\n")[0]
    assert get_branch == (
        "(event, navigate, runScript) =>\n"
        "    applyCodeEvent(\n"
        "      event,\n"
        "      () => getClientState(event.payload.var_name),\n"
        "      runScript,\n"
        "    ),"
    )


def test_each_construction_gets_its_own_name() -> None:
    """A plain helper called N times yields N independent states.

    ``rx.client_state()`` runs once per call at compile time, so a helper
    function that constructs one gives every call site its own slot -- no memo,
    no keys, no configuration.
    """
    names = [client_state(0)._state_name for _ in range(3)]
    assert len(set(names)) == 3


def test_all_consumers_of_one_var_share_the_name() -> None:
    """Every consumer names the same slot, so an auto-memo split still shares.

    This is the property the redesign exists for: reading and writing a var
    compile to separate memo modules, and they must resolve the same slot.
    """
    cs = client_state(0)
    hooks = {
        hook
        for accessor in (cs, cs.value, cs.set, cs.set(1))
        for hook in (accessor._get_all_var_data() or VarData()).hooks
    }
    assert hooks == {
        f'const [{cs._getter_name}] = useClientState(0, "{cs._state_name}")',
        f'const {cs._setter_name} = useClientStateSetter(0, "{cs._state_name}")',
    }


def test_prefix_customizes_the_generated_name() -> None:
    """A prefix keeps the compiled javascript readable for internal use."""
    cs = client_state(0, prefix="counter")
    assert cs._state_name.startswith("counter")
    assert _hook(cs).startswith("const [counter")


def test_prefix_is_ignored_when_named() -> None:
    """An explicit name wins; the prefix only shapes generated names."""
    cs = client_state(0, name="explicit", prefix="ignored")
    assert cs._state_name == "explicit"


def test_generated_names_stay_unique_across_prefixes() -> None:
    """One shared counter, so mixing prefixes can never collide."""
    names = [
        client_state(0, prefix="a")._state_name,
        client_state(0, prefix="b")._state_name,
        client_state(0)._state_name,
    ]
    assert len(set(names)) == 3


def test_generated_name_separates_prefix_from_counter() -> None:
    """``$`` sits between prefix and counter, so ``row1`` + 0 is never ``row`` + 10."""
    assert re.fullmatch(r"row1\$\d+", client_state(0, prefix="row1")._state_name)
    assert re.fullmatch(r"row\$\d+", client_state(0, prefix="row")._state_name)
    # The identifiers derived from it stay valid javascript.
    cs = client_state(0, prefix="row")
    assert _hook(cs) == (
        f'const [{cs._state_name}RxClientState] = useClientState(0, "{cs._state_name}")'
    )
    assert _setter_hook(cs) == (
        f"const {cs._state_name}RxClientStateSet = "
        f'useClientStateSetter(0, "{cs._state_name}")'
    )
    with pytest.raises(ValueError, match=r"must not contain '\$'"):
        client_state(0, prefix="row$1")


@pytest.mark.parametrize("bad", ["1bad", "my-prefix", "", "a b"])
def test_prefix_must_be_an_identifier(bad: str) -> None:
    """The prefix is emitted as part of a JS identifier, so it has to be one."""
    with pytest.raises(ValueError, match="prefix"):
        client_state(0, prefix=bad)


def test_client_state_inside_a_memo_body_reaches_the_app_wraps() -> None:
    """A var used only inside an ``@rx.memo`` body still mounts its provider.

    The body compiles into its own module, so nothing in the page tree ever
    sees the ``useClientState`` hook; the wrapper has to surface the provider
    its ``VarData`` requests.
    """

    @rx.memo
    def toggle() -> rx.Component:
        local = client_state(False)
        return rx.el.button("toggle", on_click=local.set(True))

    assert (
        CLIENT_STATE_APP_WRAP_PRIORITY,
        "ClientStateProvider",
    ) in toggle()._get_app_wrap_components()


@pytest.mark.parametrize("accessor", ["push", "retrieve", "global_value", "global_set"])
def test_not_global_hint_names_the_var_by_keyword(accessor: str) -> None:
    """The hint must show a call that names the var.

    Regression: it said ``rx.client_state("my_name")``, which passes the
    default, so following it made another unnamed var and the same error.

    Args:
        accessor: The name-addressed path to exercise.
    """
    cs = client_state(0)
    with pytest.raises(ValueError) as err:
        if accessor == "push":
            cs.push(1)
        elif accessor == "retrieve":
            cs.retrieve()
        else:
            getattr(cs, accessor)
    message = str(err.value)
    assert 'rx.client_state(default, name="my_name")' in message
    assert 'rx.client_state("my_name")' not in message


def test_create_docstring_names_the_var_by_keyword() -> None:
    """The docstring's global example names the var with ``name=``."""
    doc = ClientStateVar.create.__doc__
    assert doc is not None
    assert 'rx.client_state("my_name")' not in doc
    assert 'rx.client_state(default, name="my_name")' in doc


def test_name_passed_as_the_default_is_pointed_out() -> None:
    """The old name-first order makes the name the default; the error says so."""
    trap = ClientStateVar.create("user_input")
    with pytest.raises(ValueError, match="default") as err:
        trap.push("x")
    assert 'name="user_input"' in str(err.value)


def test_non_identifier_string_default_gets_no_name_hint() -> None:
    """Only a default that could be a name gets the name-first hint."""
    with pytest.raises(ValueError) as err:
        client_state("hello world").push("x")
    assert 'name="hello world"' not in str(err.value)
    assert "first positional" not in str(err.value)


def _declared_identifiers(code: str) -> list[str]:
    """Get every identifier a client state hook line declares.

    Args:
        code: Compiled javascript.

    Returns:
        The identifiers, in order, duplicates kept.
    """
    return re.findall(r"const \[?([\w$]+)\]? = useClientState", code)


def test_case_only_names_get_distinct_identifiers() -> None:
    """``item`` and ``Item`` must not share a setter binding.

    Regression: the setter was ``set`` plus the capitalized name, so both
    became ``setItem`` and the module failed with a duplicate declaration.
    """
    lower = client_state("lower", name="item")
    upper = client_state("upper", name="Item")
    identifiers = {
        lower._getter_name,
        lower._setter_name,
        upper._getter_name,
        upper._setter_name,
    }
    assert len(identifiers) == 4
    # Derived from the getter, which is the name plus a fixed marker.
    assert lower._setter_name.startswith(lower._getter_name)
    assert upper._setter_name.startswith(upper._getter_name)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_case_only_names_compile_without_duplicate_declarations() -> None:
    """Both setters on one element compile into one body without a clash."""
    lower = client_state("lower", name="item_cc")
    upper = client_state("upper", name="Item_cc")

    @rx.memo
    def both_setters() -> rx.Component:
        return rx.el.button(
            lower.value,
            upper.value,
            on_click=[lower.set("a"), upper.set("b")],
        )

    files, _ = compiler.compile_memo_components((MEMOS["BothSetters", __name__],))
    code = "\n".join(c for _, c in files)
    identifiers = _declared_identifiers(code)
    assert lower._setter_name in identifiers
    assert upper._setter_name in identifiers
    assert len(identifiers) == len(set(identifiers)), identifiers


def test_updater_placeholder_never_shadows_a_getter() -> None:
    """A lambda's placeholder must not be spelled like another var's getter."""
    cs = client_state(0, name="x")
    rendered = str(cs.set(lambda v: v + 1))
    placeholder = re.search(r"\(\(([\w$]+)\) =>", rendered)
    assert placeholder is not None
    # The name the next placeholder would draw, as a var name.
    n = int(re.sub(r"\D", "", placeholder[1].split("RxClientState")[0])) + 1
    other = client_state(1, name=f"prev{n}")
    rendered = str(cs.set(lambda v: v + other.value))
    placeholder = re.search(r"\(\(([\w$]+)\) =>", rendered)
    assert placeholder is not None
    assert placeholder[1] != other._getter_name
    assert other._getter_name in rendered


@pytest.mark.parametrize(
    "good",
    ["color", "search_query", "picker_color", "icon_search", "_private", "myVar", "a1"],
)
def test_documented_names_stay_valid(good: str) -> None:
    """The names the docs use, and ordinary identifiers, are accepted.

    Args:
        good: A valid name.
    """
    assert client_state("", name=good)._state_name == good


@pytest.mark.parametrize("bad", ["a$b", "cs$0", "$x", "é"])
def test_name_rejects_dollar_and_non_ascii(bad: str) -> None:
    """``$`` is reserved for generated names, so a chosen name cannot equal one.

    Regression: ``name="cs$0"`` was accepted and declared the same bindings as
    the first unnamed var.

    Args:
        bad: An invalid name.
    """
    with pytest.raises(ValueError, match=re.escape(repr(bad))) as err:
        client_state(0, name=bad)
    assert "letter or underscore" in str(err.value)


def test_name_type_error_names_the_bad_value() -> None:
    """A non-string name is rejected with the offending value in the message."""
    with pytest.raises(ValueError, match=r"must be a string, got int: 5"):
        client_state(name=5)  # pyright: ignore [reportArgumentType]


@pytest.mark.usefixtures("preserve_memo_registries")
@pytest.mark.parametrize("second_writes", [False, True])
def test_same_body_conflicting_defaults_fail_at_compile(second_writes: bool) -> None:
    """One name declared twice with two defaults in one body is a clear error.

    Regression: with ``auto_memoize=False`` this emitted two ``const``
    declarations of the same binding and every route failed to load.
    Creating the vars must not raise; only compiling them does. Reading one
    and writing the other conflicts as well: the slot's default would depend
    on which component mounts first.

    Args:
        second_writes: Whether the second var is written instead of read.
    """
    first = client_state(False, name="open_cc")
    second = client_state(True, name="open_cc")

    @rx.memo
    def conflicting() -> rx.Component:
        if second_writes:
            return rx.el.button(first.value, on_click=second.set(False))
        return rx.el.div(first.value, second.value)

    with pytest.raises(ClientStateConflictError, match="'open_cc'") as err:
        compiler.compile_memo_components((MEMOS["Conflicting", __name__],))
    message = str(err.value)
    assert "`false`" in message
    assert "`true`" in message
    # Both declaration sites are named.
    assert message.count(f"{__file__}:") == 2


@pytest.mark.usefixtures("preserve_memo_registries")
@pytest.mark.parametrize("second_writes", [False, True])
def test_same_body_identical_declarations_compile(second_writes: bool) -> None:
    """Declaring one name twice with the same default stays allowed.

    Args:
        second_writes: Whether the second var is written instead of read.
    """
    first = client_state(False, name="same_cc")
    second = client_state(False, name="same_cc")

    @rx.memo
    def identical() -> rx.Component:
        if second_writes:
            return rx.el.button(first.value, on_click=second.set(True))
        return rx.el.div(first.value, second.value)

    files, _ = compiler.compile_memo_components((MEMOS["Identical", __name__],))
    identifiers = _declared_identifiers("\n".join(c for _, c in files))
    expected = [first._getter_name]
    if second_writes:
        expected.append(second._setter_name)
    assert sorted(identifiers) == sorted(expected)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_multiline_default_conflict_fails_at_compile() -> None:
    """A default whose javascript spans lines is still compared.

    Regression: the declaration pattern did not match across newlines, so
    such a default skipped the check.
    """
    multiline = client_state(Var("(1 +\n2)").to(int), name="multi_cc")
    plain = client_state(0, name="multi_cc")

    @rx.memo
    def multiline_conflict() -> rx.Component:
        return rx.el.div(multiline.value, plain.value)

    with pytest.raises(ClientStateConflictError, match="'multi_cc'"):
        compiler.compile_memo_components((MEMOS["MultilineConflict", __name__],))


def test_generated_global_names_record_no_declaration_site() -> None:
    """Only chosen names can conflict, so only they keep a declaration site.

    Regression: every legacy unnamed global var added an entry that was never
    released.
    """
    from reflex_base import client_state as client_state_module

    before = len(client_state_module._declaration_sites)
    for _ in range(3):
        rx._x.client_state(default=0)
    assert len(client_state_module._declaration_sites) == before
