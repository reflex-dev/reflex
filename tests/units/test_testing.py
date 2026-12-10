"""Unit tests for the included testing tools."""

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import pytest
import reflex_base.config
from reflex_base.components.memo import MEMOS
from reflex_base.constants import IS_WINDOWS
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext

import reflex.app
import reflex.constants
import reflex.reflex as reflex_cli
import reflex.testing as reflex_testing
import reflex.utils.prerequisites
from reflex.state import State
from reflex.testing import AppHarness, AppHarnessProd
from reflex.utils.exec import should_prerender_routes


def test_testing_module_does_not_import_uvicorn_at_module_load():
    """Importing reflex.testing does not require the AppHarness backend runtime."""
    assert "uvicorn" not in reflex_testing.__dict__


def test_prod_backend_restart_preserves_settings(tmp_path, monkeypatch, mocker):
    """Rebinding a production backend preserves workers and compile suppression.

    Args:
        tmp_path: Temporary directory for the harness.
        monkeypatch: Pytest fixture for temporary environment changes.
        mocker: Fixture for mocking backend startup and worker settings.
    """
    monkeypatch.setenv(environment.REFLEX_SKIP_COMPILE.name, "false")
    assert not environment.REFLEX_SKIP_COMPILE.get()
    harness = AppHarnessProd.create(root=tmp_path)
    harness.app_asgi = mock.AsyncMock()
    uvicorn = mocker.patch("reflex.testing._get_uvicorn").return_value
    thread = mocker.patch("reflex.testing.threading.Thread").return_value
    mocker.patch("reflex.utils.processes.get_num_workers", return_value=3)
    harness._start_backend(port=8123)
    uvicorn.Config.assert_called_once_with(
        app=harness.app_asgi,
        host="127.0.0.1",
        port=8123,
        workers=3,
    )
    assert environment.REFLEX_SKIP_COMPILE.get()
    thread.start.assert_called_once()


@pytest.mark.skip("Slow test that makes network requests.")
def test_app_harness(tmp_path):
    """Ensure that AppHarness can compile and start an app.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    # Skip in Windows CI.
    if IS_WINDOWS:
        return

    def BasicApp():
        import reflex as rx

        class State(rx.State):
            pass

        app = rx.App(_state=State)
        app.add_page(lambda: rx.text("Basic App"), route="/", title="index")
        app._compile()

    with AppHarness.create(
        root=tmp_path,
        app_source=BasicApp,
    ) as harness:
        assert harness.app_instance is not None
        assert harness.backend is not None
        assert harness.frontend_url is not None
        assert harness.frontend_process is not None
        assert harness.frontend_process.poll() is None

    assert harness.frontend_process.poll() is not None


@pytest.fixture
def harness_mocks(monkeypatch):
    """Common mocks for AppHarness initialization tests.

    Args:
        monkeypatch: pytest monkeypatch fixture

    Yields:
        Namespace with fake_config and get_and_validate_app mock.
    """
    fake_config = SimpleNamespace(loglevel=None, module="test_app.test_app")
    fake_app = mock.Mock(
        _state_manager=None, _registration_context=RegistrationContext()
    )
    get_and_validate_app = mock.Mock(
        return_value=reflex.utils.prerequisites.AppInfo(
            app=fake_app,
            module=ModuleType(fake_config.module),
        )
    )

    monkeypatch.setattr(reflex_testing, "get_config", lambda: fake_config)
    monkeypatch.setattr(reflex_testing, "reload_config", lambda: fake_config)
    monkeypatch.setattr(reflex_base.config, "get_config", lambda: fake_config)
    monkeypatch.setattr(reflex_base.config, "reload_config", lambda: fake_config)
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "get_and_validate_app",
        get_and_validate_app,
    )

    # _initialize_app() sets a context that only stop() resets.
    token = RegistrationContext.set(RegistrationContext.ensure_context())
    yield SimpleNamespace(
        config=fake_config,
        get_and_validate_app=get_and_validate_app,
    )
    RegistrationContext.reset(token)


def test_app_harness_initialize_isolates_memo_registries(
    tmp_path, harness_mocks, monkeypatch
):
    """Each AppHarness initialization yields a fresh registration context.

    The global memo registry is also cleared so entries registered by a prior
    app do not leak into the new harness's registrations.

    Args:
        tmp_path: pytest tmp_path fixture
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)

    outer = RegistrationContext.ensure_context()
    # Pin a clean base so pollution on the outer context does not seed new harnesses.
    base = RegistrationContext()
    monkeypatch.setattr(AppHarness, "_base_registration_context", base)

    MEMOS["format_value", None] = mock.sentinel.memo

    harness = AppHarness.create(
        root=tmp_path / "memo_app",
        app_source="import reflex as rx\napp = rx.App()",
        app_name="memo_app",
    )
    harness.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        harness._initialize_app()

        new_ctx = RegistrationContext.get()
        assert new_ctx is not outer
        assert ("format_value", None) not in MEMOS
        harness_mocks.get_and_validate_app.assert_called_once_with(reload=True)
    finally:
        # `_initialize_app` attaches a new context without a matching __exit__.
        # Restore the outer context so other tests do not observe the leaked one.
        if harness._registry_token is not None:
            RegistrationContext.reset(harness._registry_token)


def test_app_harness_initialize_resets_leaked_prod_env_mode(
    tmp_path, preserve_memo_registries, harness_mocks, monkeypatch
):
    """A leaked prod REFLEX_ENV_MODE must not affect the next dev harness.

    ``AppHarnessProd`` runs ``export()``, which sets ``REFLEX_ENV_MODE=prod``
    process-wide and never restores it. A dev ``AppHarness`` compiling later in
    the same process would then write ``prerender: true`` into its dev
    react-router config, making the dev server serve prerendered page HTML
    whose hydration failures break event delivery.

    Args:
        tmp_path: pytest tmp_path fixture
        preserve_memo_registries: restores global memo registries after the test
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)
    monkeypatch.setenv("REFLEX_ENV_MODE", reflex.constants.Env.PROD.value)

    harness = AppHarness.create(
        root=tmp_path / "env_mode_app",
        app_source="import reflex as rx\napp = rx.App()",
        app_name="env_mode_app",
    )
    harness.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    harness._initialize_app()

    assert environment.REFLEX_ENV_MODE.get() == reflex.constants.Env.DEV
    assert not should_prerender_routes()


def test_app_harness_initialize_preserves_existing_imported_app(
    tmp_path, preserve_memo_registries, harness_mocks, monkeypatch
):
    """A real (``app_source is None``) app is imported with ``reload=False`` and
    its registrations (incl. memos) are kept, not reset.

    Args:
        tmp_path: pytest tmp_path fixture
        preserve_memo_registries: restores global memo registries after the test
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "initialize_frontend_dependencies",
        lambda: None,
    )
    monkeypatch.setitem(
        sys.modules,
        harness_mocks.config.module,
        ModuleType(harness_mocks.config.module),
    )
    MEMOS["existing_memo", None] = mock.sentinel.memo

    harness = AppHarness.create(root=tmp_path / "plain_app")
    harness._initialize_app()

    harness_mocks.get_and_validate_app.assert_called_once_with(reload=False)
    # The real app's registrations (incl. memos) are preserved, not reset.
    assert ("existing_memo", None) in MEMOS


def test_app_harness_initialize_loads_real_app_config_before_frontend(
    tmp_path, harness_mocks, monkeypatch
):
    """A real app's ``.web`` is initialized from its own config, not a stale one.

    Args:
        tmp_path: pytest tmp_path fixture
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    calls = []
    monkeypatch.setattr(
        reflex_testing, "reload_config", lambda: calls.append("reload_config")
    )
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "initialize_frontend_dependencies",
        lambda: calls.append("initialize_frontend_dependencies"),
    )

    AppHarness.create(root=tmp_path / "plain_app")._initialize_app()

    assert calls == ["reload_config", "initialize_frontend_dependencies"]


def _write_app_package(app_root: Path, name: str, modules: dict[str, str]) -> None:
    """Write an app's rxconfig and package below ``app_root``.

    Args:
        app_root: The app's root directory.
        name: The app name, which is also its package.
        modules: The source of each package module, by module name.
    """
    (app_root / name).mkdir(parents=True)
    (app_root / "rxconfig.py").write_text(
        f"import reflex as rx\n\nconfig = rx.Config(app_name={name!r})\n"
    )
    (app_root / name / "__init__.py").write_text("")
    for module, source in modules.items():
        (app_root / name / f"{module}.py").write_text(source)


def _write_real_app(root: Path, name: str) -> Path:
    """Write a real app whose states live in its top module and a submodule.

    Args:
        root: The directory to create the app in.
        name: The app name.

    Returns:
        The app's root directory.
    """
    _write_app_package(
        root / name,
        name,
        {
            "sub": (
                "import reflex as rx\n\n\n"
                "class SubState(rx.State):\n"
                "    value: int = 1\n\n"
                "    @rx.var(cache=False)\n"
                "    def doubled(self) -> int:\n"
                "        return self.value * 2\n"
            ),
            name: (
                "import reflex as rx\n\n"
                f"from {name}.sub import SubState\n\n\n"
                "class TopState(rx.State):\n"
                "    @rx.var\n"
                "    def hydrated(self) -> bool:\n"
                "        return self.is_hydrated\n\n\n"
                "app = rx.App()\n"
                "app.add_page(lambda: rx.text(SubState.doubled, TopState.hydrated), route='/')\n"
            ),
        },
    )
    return root / name


def _start_harness(harness: AppHarness) -> AppHarness:
    """Initialize ``harness``'s app without starting any server.

    Args:
        harness: The harness to initialize.

    Returns:
        The initialized harness.
    """
    harness._initialize_app()
    return harness


def _real_app_registrations(package: str) -> tuple:
    """Snapshot what the active context and the root state hold for ``package``.

    Args:
        package: The app package.

    Returns:
        The package's substates of the root state and its root dependency tracking.
    """
    states = {
        state
        for state in RegistrationContext.get().get_substates(State)
        if state.__module__.partition(".")[0] == package
    }
    full_names = {state.get_full_name() for state in states}
    return (
        states,
        {
            var: {dep for dep in deps if dep[0] in full_names}
            for var, deps in State._var_dependencies.items()
            if any(dep[0] in full_names for dep in deps)
        },
        State._potentially_dirty_states & full_names,
        State._always_dirty_substates & {state.get_name() for state in states},
    )


@pytest.fixture
def real_app_harness_env(monkeypatch):
    """Let apps written to disk go through ``AppHarness._initialize_app`` and ``stop``.

    Args:
        monkeypatch: pytest monkeypatch fixture

    Yields:
        Nothing; the app modules the test imported are removed afterwards.
    """
    monkeypatch.setattr(
        reflex.utils.prerequisites, "initialize_frontend_dependencies", lambda: None
    )
    # Other unit tests subclass BaseState directly, which App() rejects outside
    # tests, and leave states behind that a compile of the whole tree rejects.
    monkeypatch.setattr(reflex.app, "is_testing_env", lambda: True)
    monkeypatch.setattr(reflex.app.App, "__call__", lambda self: None)
    monkeypatch.setattr(
        AppHarness,
        "_base_registration_context",
        RegistrationContext.ensure_context().fork(),
    )
    monkeypatch.setattr(AppHarness, "_stripped_app_states", {})
    # stop() rewrites the root state's dependency tracking; keep the original.
    monkeypatch.setattr(
        State,
        "_var_dependencies",
        {var: set(deps) for var, deps in State._var_dependencies.items()},
    )
    for attr in ("_potentially_dirty_states", "_always_dirty_substates"):
        monkeypatch.setattr(State, attr, set(getattr(State, attr)))
    monkeypatch.setattr(sys, "path", list(sys.path))
    yield
    for name in [
        n for n in sys.modules if n.startswith(("real_app_", "generated_app"))
    ]:
        del sys.modules[name]


@pytest.mark.usefixtures("real_app_harness_env")
def test_app_harness_keeps_real_app_states_across_harnesses(tmp_path):
    """A real app's states come back for its next harness; real apps never share a context.

    A real app is imported only once, so ``stop()`` must not lose the states it
    strips, the next harness must still read its config from disk, and a second
    real app must not register into the first one's context.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    roots = [_write_real_app(tmp_path, name) for name in ("real_app_a", "real_app_b")]

    def start(root: Path) -> AppHarness:
        return _start_harness(AppHarness.create(root=root))

    def expected(name: str) -> tuple:
        top, sub = sys.modules[f"{name}.{name}"].TopState, sys.modules[f"{name}.sub"]
        return (
            {top, sub.SubState},
            {"is_hydrated": {(top.get_full_name(), "hydrated")}},
            {top.get_full_name()},
            {sub.SubState.get_name()},
        )

    first = start(roots[0])
    assert _real_app_registrations("real_app_a") == expected("real_app_a")
    first.stop()
    assert _real_app_registrations("real_app_a") == (set(), {}, set(), set())

    (roots[0] / "rxconfig.py").write_text(
        "import reflex as rx\n\n"
        "config = rx.Config(app_name='real_app_a', frontend_path='/next')\n"
    )
    again = start(roots[0])
    assert again.app_instance is first.app_instance
    assert reflex_base.config.get_config().frontend_path == "/next"
    assert _real_app_registrations("real_app_a") == expected("real_app_a")
    again.stop()

    other = start(roots[1])
    assert other.app_instance is not None
    assert first.app_instance is not None
    assert (
        other.app_instance._registration_context
        is not first.app_instance._registration_context
    )
    assert _real_app_registrations("real_app_a") == (set(), {}, set(), set())
    assert _real_app_registrations("real_app_b") == expected("real_app_b")
    other.stop()


@pytest.mark.usefixtures("real_app_harness_env", "preserve_memo_registries")
def test_generated_app_harness_gives_back_the_memo_registry(tmp_path, monkeypatch):
    """A generated app's harness restores the memo registry it cleared when it stops.

    A real app is imported only once, so a memo it renders into a page at import
    time is registered only then. A generated app run in between must neither
    drop that memo nor leave its own behind for the real app's next compile.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    memo_source = (
        "import reflex as rx\n\n\n"
        "@rx.memo\n"
        "def {name}(label: rx.Var[str]) -> rx.Component:\n"
        "    return rx.text(label)\n\n\n"
        "app = rx.App()\n"
    )
    real_root = tmp_path / "real_app_memo"
    _write_app_package(
        real_root,
        "real_app_memo",
        {
            "real_app_memo": memo_source.format(name="card")
            + "app.add_page(card(label='Hello'), route='/')\n"
        },
    )
    monkeypatch.setattr(
        reflex_cli,
        "_init",
        lambda name, template: _write_app_package(Path.cwd(), name, {}),
    )

    real = _start_harness(AppHarness.create(root=real_root))
    real.stop()
    registry = dict(MEMOS)

    generated = _start_harness(
        AppHarness.create(
            root=tmp_path / "generated_app",
            app_source=memo_source.format(name="badge"),
            app_name="generated_app",
        )
    )
    assert {
        ("Badge", "generated_app.generated_app"): sys.modules[
            "generated_app.generated_app"
        ].badge._definition
    } == MEMOS
    generated.stop()

    assert registry == MEMOS
    real = _start_harness(AppHarness.create(root=real_root))
    assert registry == MEMOS
    assert (
        MEMOS["Card", "real_app_memo.real_app_memo"]
        is sys.modules["real_app_memo.real_app_memo"].card._definition
    )
    real.stop()


def test_app_harness_frontend_env_has_development_condition(
    tmp_path, monkeypatch: pytest.MonkeyPatch, harness_mocks
) -> None:
    """The frontend dev server env enables the `development` export condition."""
    harness = AppHarness(
        app_name="testapp",
        app_source=None,
        app_path=tmp_path,
        app_module_path=tmp_path / "testapp.py",
    )
    monkeypatch.setattr(
        reflex_testing, "_frontend_dev_command", lambda: ["bun", "run", "dev"]
    )
    fake_socket = mock.Mock(getsockname=lambda: ("127.0.0.1", 8000))
    monkeypatch.setattr(
        AppHarness, "_poll_for_servers", lambda self, timeout: fake_socket
    )
    monkeypatch.setattr(
        reflex_testing.reflex.utils.build, "setup_frontend", lambda path: None
    )
    captured: dict = {}

    def fake_new_process(args, **kwargs):
        captured.update(kwargs, args=args)
        return mock.Mock()

    monkeypatch.setattr(
        reflex_testing.reflex.utils.processes, "new_process", fake_new_process
    )
    harness._start_frontend()
    assert captured["args"] == ["bun", "run", "dev"]
    assert "--conditions=development" in captured["env"]["NODE_OPTIONS"]
    assert harness_mocks.config.api_url == "http://localhost:8000"


def test_app_harness_reload_forgets_states_of_every_app_module(tmp_path, monkeypatch):
    """Reloading drops the states of every module of the app's package.

    A state defined outside the app module, with an always dirty var (as
    ``rx.dynamic`` adds), must not reach the deltas of the next harness app.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "harnessapp", ModuleType("harnessapp"))
    monkeypatch.setitem(
        sys.modules, "harnessapp.states", ModuleType("harnessapp.states")
    )
    widget_state = type(
        "HarnessWidgetState",
        (rx.State,),
        {"__module__": "harnessapp.states"},
    )
    widget_state._evaluate(lambda state: rx.text("widget"))
    name = widget_state.get_name()
    assert name in rx.State._always_dirty_substates

    AppHarness.create(root=tmp_path, app_name="harnessapp")._reload_state_module()

    assert name not in rx.State._always_dirty_substates
    assert widget_state not in rx.State.get_substates()


def _harness_state(module: str) -> type:
    """Define a state class whose ``__module__`` is the given module.

    Args:
        module: The module name.

    Returns:
        The state class.
    """
    import reflex as rx

    return type("HarnessPackageState", (rx.State,), {"__module__": module})


def test_app_harness_reload_forgets_states_of_the_package_module(tmp_path, monkeypatch):
    """Reloading drops the states of the app package's own ``__init__``.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "harnesspkg", ModuleType("harnesspkg"))
    state = _harness_state("harnesspkg")

    AppHarness.create(root=tmp_path, app_name="harnesspkg")._reload_state_module()

    assert state not in rx.State.get_substates()


def test_app_harness_reload_forgets_states_of_a_custom_app_module_package(
    tmp_path, monkeypatch
):
    """Reloading follows the package of the imported app module, not the app name.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "customapp", ModuleType("customapp"))
    monkeypatch.setitem(sys.modules, "customapp.main", ModuleType("customapp.main"))
    monkeypatch.setitem(sys.modules, "customapp.states", ModuleType("customapp.states"))
    state = _harness_state("customapp.states")
    harness = AppHarness.create(root=tmp_path, app_name="harnessapp")
    harness.app_module = sys.modules["customapp.main"]

    harness._reload_state_module()

    assert state not in rx.State.get_substates()
