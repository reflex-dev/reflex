"""reflex.testing - tools for testing reflex apps."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import functools
import gc
import importlib
import inspect
import logging
import os
import platform
import re
import signal
import socket
import subprocess
import sys
import textwrap
import threading
import time
import types
from collections import defaultdict
from collections.abc import Callable, Coroutine, Iterator, Sequence
from graphlib import CycleError, TopologicalSorter
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, TypeVar

from reflex_base.components.memo import MEMOS
from reflex_base.config import get_config, reload_config
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext
from reflex_base.utils.types import ASGIApp

import reflex
import reflex.reflex
import reflex.utils.build
import reflex.utils.exec
import reflex.utils.format
import reflex.utils.prerequisites
import reflex.utils.processes
from reflex.istate.shared import SharedState as SharedState  # To register it.
from reflex.state import BaseState, all_base_state_classes, reload_state_module
from reflex.utils.exec import _frontend_dev_command, _with_development_condition
from reflex.utils.export import export
from reflex.utils.token_manager import TokenManager

logger = logging.getLogger(__name__)

try:
    from selenium import webdriver
    from selenium.webdriver.remote.webdriver import WebDriver

    if TYPE_CHECKING:
        from selenium.webdriver.common.options import ArgOptions
        from selenium.webdriver.remote.webelement import WebElement

    has_selenium = True
except ImportError:
    has_selenium = False

if TYPE_CHECKING:
    import uvicorn

# The timeout (minutes) to check for the port.
DEFAULT_TIMEOUT = 15
POLL_INTERVAL = 0.25
FRONTEND_POPEN_ARGS = {}
T = TypeVar("T")
TimeoutType = int | float | None


def _get_uvicorn():
    """Import uvicorn for an AppHarness server.

    Returns:
        The imported uvicorn module.
    """
    try:
        import uvicorn
    except ImportError as exc:
        msg = (
            "AppHarness backend support requires `uvicorn`. Install it with "
            "`pip install 'reflex[testing]'`."
        )
        raise ImportError(msg) from exc
    return uvicorn


if platform.system() == "Windows":
    FRONTEND_POPEN_ARGS["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # pyright: ignore [reportAttributeAccessIssue]
    FRONTEND_POPEN_ARGS["shell"] = True
else:
    FRONTEND_POPEN_ARGS["start_new_session"] = True


# borrowed from py3.11
class chdir(contextlib.AbstractContextManager):  # noqa: N801
    """Non thread-safe context manager to change the current working directory."""

    def __init__(self, path: str | Path):
        """Prepare contextmanager.

        Args:
            path: the path to change to
        """
        self.path = path
        self._old_cwd = []

    def __enter__(self):
        """Save current directory and perform chdir."""
        self._old_cwd.append(Path.cwd())
        os.chdir(self.path)

    def __exit__(self, *excinfo):
        """Change back to previous directory on stack.

        Args:
            excinfo: sys.exc_info captured in the context block
        """
        os.chdir(self._old_cwd.pop())


@dataclasses.dataclass
class AppHarness:
    """AppHarness executes a reflex app in-process for testing."""

    app_name: str
    app_source: (
        Callable[[], None] | types.ModuleType | str | functools.partial[Any] | None
    )
    app_path: Path
    app_module_path: Path
    app_module: types.ModuleType | None = None
    app_instance: reflex.App | None = None
    app_asgi: ASGIApp | None = None
    frontend_process: subprocess.Popen | None = None
    frontend_url: str | None = None
    frontend_output_thread: threading.Thread | None = None
    backend_thread: threading.Thread | None = None
    backend: uvicorn.Server | None = None
    _frontends: list[WebDriver] = dataclasses.field(default_factory=list)
    _registry_token: contextvars.Token[RegistrationContext] | None = None
    _modules_before_app_load: set[str] | None = dataclasses.field(
        default=None, repr=False
    )
    _previous_harness_flag: str | None = dataclasses.field(default=None, init=False)
    _froze_heap: bool = False
    _base_registration_context: ClassVar[RegistrationContext] | None = None

    _cached_app_state_modules: ClassVar[dict[tuple[str, str], set[str]]] = {}

    @classmethod
    def create(
        cls,
        root: Path,
        app_source: (
            Callable[[], None] | types.ModuleType | str | functools.partial[Any] | None
        ) = None,
        app_name: str | None = None,
    ) -> Self:
        """Create an AppHarness instance at root.

        Args:
            root: the directory that will contain the app under test.
            app_source: if specified, the source code from this function or module is used
                as the main module for the app. It may also be the raw source code text, as a str.
                If unspecified, then root must already contain a working reflex app and will be used directly.
            app_name: provide the name of the app, otherwise will be derived from app_source or root.

        Returns:
            AppHarness instance

        Raises:
            ValueError: when app_source is a string and app_name is not provided.
        """
        if app_name is None:
            if app_source is None:
                app_name = root.name
            elif isinstance(app_source, functools.partial):
                keywords = app_source.keywords
                slug_suffix = "_".join([str(v) for v in keywords.values()])
                func_name = app_source.func.__name__
                app_name = f"{func_name}_{slug_suffix}"
                app_name = re.sub(r"[^a-zA-Z0-9_]", "_", app_name)
            elif isinstance(app_source, str):
                msg = "app_name must be provided when app_source is a string."
                raise ValueError(msg)
            else:
                app_name = app_source.__name__

            app_name = app_name.lower()
            while "__" in app_name:
                app_name = app_name.replace("__", "_")
        return cls(
            app_name=app_name,
            app_source=app_source,
            app_path=root,
            app_module_path=root / app_name / f"{app_name}.py",
        )

    def get_state_name(self, state_cls_name: str) -> str:
        """Get the state name for the given state class name.

        Args:
            state_cls_name: The state class name

        Returns:
            The state name
        """
        return reflex.utils.format.to_snake_case(
            f"{self.app_name}___{self.app_name}___" + state_cls_name
        )

    def get_full_state_name(self, path: list[str]) -> str:
        """Get the full state name for the given state class name.

        Args:
            path: A list of state class names

        Returns:
            The full state name
        """
        # NOTE: using State.get_name() somehow causes trouble here
        # path = [State.get_name()] + [self.get_state_name(p) for p in path] # noqa: ERA001
        path = ["reflex___state____state"] + [self.get_state_name(p) for p in path]
        return ".".join(path)

    def _get_globals_from_signature(self, func: Any) -> dict[str, Any]:
        """Get the globals from a function or module object.

        Args:
            func: function or module object

        Returns:
            dict of globals
        """
        overrides = {}
        glbs = {}
        if not callable(func):
            return glbs
        if isinstance(func, functools.partial):
            overrides = func.keywords
            func = func.func
        for param in inspect.signature(func).parameters.values():
            if param.default is not inspect.Parameter.empty:
                glbs[param.name] = param.default
        glbs.update(overrides)
        return glbs

    def _get_source_from_app_source(self, app_source: Any) -> str:
        """Get the source from app_source.

        Args:
            app_source: function or module or str

        Returns:
            source code
        """
        if isinstance(app_source, str):
            return app_source
        source = inspect.getsource(app_source)
        source = re.sub(
            r"^\s*def\s+\w+\s*\(.*?\)(\s+->\s+\w+)?:", "", source, flags=re.DOTALL
        )
        return textwrap.dedent(source)

    def _initialize_app(self):
        # disable telemetry reporting for tests
        os.environ["REFLEX_TELEMETRY_ENABLED"] = "false"
        # Pin dev mode like `reflex run` does. A previous AppHarnessProd in
        # this process ran export(), which sets REFLEX_ENV_MODE=prod for the
        # whole process; compiling a dev app in leaked prod mode enables route
        # prerendering, so the dev server serves prerendered page HTML whose
        # hydration failures break event delivery (notably under vite >= 8.2).
        environment.REFLEX_ENV_MODE.set(reflex.constants.Env.DEV)
        # Reset the global memo registry so previous AppHarness apps do not
        # leak compiled component definitions into the next test app.
        MEMOS.clear()
        self.app_path.mkdir(parents=True, exist_ok=True)
        if self.app_source is not None:
            app_globals = self._get_globals_from_signature(self.app_source)
            if isinstance(self.app_source, functools.partial):
                self.app_source = self.app_source.func
            # get the source from a function or module object
            source_code = "\n".join([
                "\n".join([
                    self.get_app_global_source(k, v) for k, v in app_globals.items()
                ]),
                self._get_source_from_app_source(self.app_source),
            ])
            get_config().loglevel = reflex.constants.LogLevel.INFO
            with chdir(self.app_path):
                reflex.reflex._init(
                    name=self.app_name,
                    template=reflex.constants.Templates.DEFAULT,
                )
                self.app_module_path.write_text(source_code)
        else:
            # Just initialize the web folder.
            with chdir(self.app_path):
                reflex.utils.prerequisites.initialize_frontend_dependencies()
        with chdir(self.app_path):
            # Use a new registration context for a new app.
            if AppHarness._base_registration_context is None:
                # Save the initial RegistrationContext for the app if we haven't already
                AppHarness._base_registration_context = (
                    RegistrationContext.ensure_context()
                )
            new_registration_context = AppHarness._base_registration_context.fork()
            self._registry_token = RegistrationContext.set(new_registration_context)
            self._modules_before_app_load = set(sys.modules)
            self._previous_harness_flag = os.environ.get(
                reflex.constants.APP_HARNESS_FLAG
            )
            # ensure config and app are reloaded when testing different app
            config = reload_config()
            # Ensure the AppHarness test does not skip State assignment due to running via pytest
            os.environ.pop(reflex.constants.PYTEST_CURRENT_TEST, None)
            os.environ[reflex.constants.APP_HARNESS_FLAG] = "true"
            app_module_name = config.module
            app_package = app_module_name.partition(".")[0]
            cached_classes = self._get_cached_app_module_classes(app_package)
            reload_order, has_cycle = self._get_stale_state_module_order(
                cached_classes,
                new_registration_context,
                reloading_module=app_module_name,
            )
            # Let Python import interdependent modules together so main creates one App.
            reimport_app = has_cycle or app_module_name in reload_order
            if not reimport_app:
                self._restore_cached_app_module_states(
                    app_package, initialize_var_dependencies=False
                )
            # Ensure we compile generated apps, and reload pre-existing app modules
            # that were already imported so they can re-register memo definitions.
            should_reload_app = not reimport_app and (
                self.app_source is not None or app_module_name in sys.modules
            )
            with (
                self._uncache_app_package(app_package)
                if reimport_app
                else contextlib.nullcontext()
            ):
                self.app_instance, self.app_module = (
                    reflex.utils.prerequisites.get_and_validate_app(
                        reload=should_reload_app
                    )
                )
                if not reimport_app:
                    self._restore_cached_app_module_states(app_package)
                self.app_asgi = self.app_instance()

    @staticmethod
    def _get_app_package_module_names(app_package: str) -> list[str]:
        """Find all loaded modules belonging to the app package.

        Args:
            app_package: Top-level package of the app.

        Returns:
            Loaded module names for the package.
        """
        prefix = f"{app_package}."
        return [
            name
            for name in sys.modules
            if name == app_package or name.startswith(prefix)
        ]

    @contextlib.contextmanager
    def _uncache_app_package(self, app_package: str) -> Iterator[None]:
        """Let the app package import afresh, restoring the cache on failure.

        Args:
            app_package: Top-level package of the app.

        Yields:
            Control while the package is being imported.
        """
        saved = {
            name: sys.modules.pop(name)
            for name in self._get_app_package_module_names(app_package)
        }
        try:
            yield
        except BaseException:
            for name in self._get_app_package_module_names(app_package):
                sys.modules.pop(name, None)
            sys.modules.update(saved)
            raise

    def _reload_state_module(self):
        """Forget the states of every module of the app's package, so they never reach the next app."""
        package = (
            self.app_module.__name__ if self.app_module else self.app_name
        ).partition(".")[0]
        for module in self._get_app_package_module_names(package):
            reload_state_module(module=module)

    def _cache_app_state_modules(self, app_package: str) -> None:
        """Remember state submodules to restore when this app is restarted."""
        current_context = RegistrationContext.get()
        prefix = f"{app_package}."
        module_names = {
            state_cls.__module__
            for state_cls in current_context.base_states.values()
            if (
                state_cls.__module__ == app_package
                or state_cls.__module__.startswith(prefix)
            )
            and state_cls.__qualname__ == state_cls.__name__
            and (module := sys.modules.get(state_cls.__module__)) is not None
            and getattr(module, state_cls.__name__, None) is state_cls
        }
        if module_names:
            key = (str(self.app_path.resolve()), app_package)
            self._cached_app_state_modules.setdefault(key, set()).update(module_names)

    def _get_cached_app_module_classes(
        self, app_package: str
    ) -> dict[str, tuple[type[BaseState], ...]]:
        """Find state definitions in the cached modules for this app.

        Args:
            app_package: Top-level package of the app.

        Returns:
            State classes by cached module name.
        """
        key = (str(self.app_path.resolve()), app_package)
        return {
            name: self._get_app_module_state_classes(name)
            for name in self._cached_app_state_modules.get(key, ())
        }

    @staticmethod
    def _get_stale_state_module_order(
        module_classes: dict[str, tuple[type[BaseState], ...]],
        context: RegistrationContext,
        *,
        reloading_module: str | None = None,
    ) -> tuple[list[str], bool]:
        """Find stale modules and their descendants in parent-first order.

        Args:
            module_classes: Cached state classes defined in each app module.
            context: The current app registration context.
            reloading_module: A module whose states are about to be replaced.

        Returns:
            The modules to reload and whether their inheritance dependencies cycle.
        """
        parent_modules: dict[str, set[str]] = defaultdict(set)
        child_modules: dict[str, set[str]] = defaultdict(set)
        stale_modules: set[str] = set()
        for module_name, state_classes in module_classes.items():
            for state_cls in state_classes:
                parent = state_cls.get_parent_state()
                if parent is None:
                    continue
                parent_module = parent.__module__
                if parent_module != module_name and parent_module in module_classes:
                    parent_modules[module_name].add(parent_module)
                    child_modules[parent_module].add(module_name)
                registered_parent = context.base_states.get(parent.get_full_name())
                if (
                    registered_parent is not None and registered_parent is not parent
                ) or (
                    parent_module == reloading_module and parent_module != module_name
                ):
                    stale_modules.add(module_name)

        if not stale_modules:
            return [], False

        pending = list(stale_modules)
        while pending:
            children = child_modules[pending.pop()] - stale_modules
            stale_modules.update(children)
            pending.extend(children)

        sorter = TopologicalSorter({
            name: sorted(parent_modules[name] & stale_modules)
            for name in sorted(stale_modules)
        })
        # Dependencies between modules can cycle even though class inheritance cannot.
        # Keep reloading any remaining modules if no parent-first order exists.
        try:
            sorter.prepare()
        except CycleError:
            has_cycle = True
        else:
            has_cycle = False
        order: list[str] = []
        while sorter.is_active():
            ready = sorter.get_ready()
            order.extend(ready)
            sorter.done(*ready)
        order.extend(sorted(stale_modules.difference(order)))
        return order, has_cycle

    def _restore_cached_app_module_states(
        self, app_package: str, *, initialize_var_dependencies: bool = True
    ) -> None:
        """Re-register cached state classes from this app's submodules.

        Args:
            app_package: Top-level package name for the app being initialized.
            initialize_var_dependencies: Whether to rebuild cached var dependencies.
        """
        module_classes = self._get_cached_app_module_classes(app_package)
        if not module_classes:
            return

        context = RegistrationContext.get()
        reload_order, _ = self._get_stale_state_module_order(module_classes, context)
        if reload_order:
            app_modules = [
                module
                for name in self._get_app_package_module_names(app_package)
                if (module := sys.modules.get(name)) is not None
            ]
            for module_name in reload_order:
                reload_state_module(module=module_name)
                importlib.reload(sys.modules[module_name])
                reloaded_classes = {
                    state_cls.__name__: state_cls
                    for state_cls in self._get_app_module_state_classes(module_name)
                }
                replacements = {
                    id(old_class): replacement
                    for old_class in module_classes[module_name]
                    if (replacement := reloaded_classes.get(old_class.__name__))
                    is not None
                }
                # The next module may import a newly reloaded state via an alias.
                for module in app_modules:
                    for name, value in vars(module).items():
                        if (replacement := replacements.get(id(value))) is not None:
                            setattr(module, name, replacement)

                if self.app_instance is not None:
                    app_state = getattr(self.app_instance, "_state", None)
                    if (replacement := replacements.get(id(app_state))) is not None:
                        self.app_instance._state = replacement
                module_classes[module_name] = tuple(reloaded_classes.values())

        cached_classes = {
            state_cls.get_full_name(): state_cls
            for state_classes in module_classes.values()
            for state_cls in state_classes
        }
        restored: dict[str, type[BaseState]] = {}
        for state_cls in cached_classes.values():
            parent_state: type[BaseState] | None = state_cls
            while parent_state is not None:
                full_name = parent_state.get_full_name()
                if full_name not in context.base_states:
                    restored[full_name] = parent_state
                parent_state = parent_state.get_parent_state()

        if restored:
            for state_cls in sorted(restored.values(), key=lambda cls: len(cls.mro())):
                context._register_base_state(state_cls)
        if restored or initialize_var_dependencies:
            BaseState.get_class_substate.cache_clear()
            for full_name in restored:
                all_base_state_classes[full_name] = None
            if initialize_var_dependencies:
                dependency_states = {
                    state_cls.get_full_name(): state_cls
                    for state_cls in context.base_states.values()
                }
                dependency_states.update(cached_classes)
                dependency_states.update(restored)
                for state_cls in dependency_states.values():
                    state_cls._var_dependencies = {}
                for state_cls in sorted(
                    dependency_states.values(), key=lambda cls: len(cls.mro())
                ):
                    state_cls._init_var_dependency_dicts()

    @staticmethod
    def _get_app_module_state_classes(module_name: str) -> tuple[type[BaseState], ...]:
        """Return top-level, registered state classes defined by a cached app module.

        Args:
            module_name: Fully qualified module name to inspect.

        Returns:
            State classes defined in the loaded module, excluding mixins and aliases.
        """
        module = sys.modules.get(module_name)
        if module is None:
            return ()
        return tuple(
            state_cls
            for state_cls in vars(module).values()
            if isinstance(state_cls, type)
            and issubclass(state_cls, BaseState)
            and not state_cls._mixin
            and state_cls.__module__ == module_name
            and state_cls.__qualname__ == state_cls.__name__
            and getattr(module, state_cls.__name__, None) is state_cls
        )

    def _preserve_new_shared_module_states(self) -> None:
        """Keep module-level shared states registered for later harness apps.

        States imported while this app was loading live only in its forked
        registration context. Preserve top-level states from newly imported
        modules outside the app package before the app's registrations are
        removed.
        """
        base_context = self._base_registration_context
        if (
            base_context is None
            or self._registry_token is None
            or self._modules_before_app_load is None
        ):
            return

        app_package = (
            self.app_module.__name__ if self.app_module else self.app_name
        ).partition(".")[0]
        newly_imported_modules = set(sys.modules).difference(
            self._modules_before_app_load
        )
        current_context = RegistrationContext.get()
        for state_name, state_cls in current_context.base_states.items():
            module_name = state_cls.__module__
            if (
                state_name in base_context.base_states
                or module_name not in newly_imported_modules
                or module_name == app_package
                or module_name.startswith(f"{app_package}.")
                or state_cls.__qualname__ != state_cls.__name__
            ):
                continue
            module = sys.modules.get(module_name)
            if (
                module is not None
                and getattr(module, state_cls.__name__, None) is state_cls
            ):
                base_context._register_base_state(state_cls)

    def _get_backend_shutdown_handler(self):
        if self.backend is None:
            msg = "Backend was not initialized."
            raise RuntimeError(msg)

        original_shutdown = self.backend.shutdown

        async def _shutdown(*args, **kwargs) -> None:
            # ensure redis is closed before event loop
            if (
                self.app_instance is not None
                and self.app_instance._state_manager is not None
            ):
                with contextlib.suppress(ValueError):
                    await self.app_instance._state_manager.close()

            # socketio shutdown handler
            if self.app_instance is not None and self.app_instance.sio is not None:
                with contextlib.suppress(TypeError):
                    await self.app_instance.sio.shutdown()

            # sqlalchemy async engine shutdown handler
            if find_spec("sqlmodel"):
                try:
                    async_engine = reflex.model.get_async_engine(None)
                except ValueError:
                    pass
                else:
                    await async_engine.dispose()

            await original_shutdown(*args, **kwargs)

        return _shutdown

    def _start_backend(self, port: int = 0):
        if self.app_asgi is None:
            msg = "App was not initialized."
            raise RuntimeError(msg)
        uvicorn = _get_uvicorn()
        self.backend = uvicorn.Server(
            uvicorn.Config(
                app=self.app_asgi,
                host="127.0.0.1",
                port=port,
            )
        )
        self.backend.shutdown = self._get_backend_shutdown_handler()

        def _run_backend(context: contextvars.Context) -> None:
            if self.backend is not None:
                context.run(self.backend.run)

        with chdir(self.app_path):
            print(  # noqa: T201
                "Creating backend in a new thread..."
            )  # for pytest diagnosis
            self.backend_thread = threading.Thread(
                target=_run_backend, args=(contextvars.copy_context(),)
            )
        self.backend_thread.start()
        print("Backend started.")  # for pytest diagnosis #noqa: T201

    def _start_frontend(self):
        # Set up the frontend.
        with chdir(self.app_path):
            config = get_config()
            print("Polling for servers...")  # for pytest diagnosis #noqa: T201
            # Match the dev frontend's hostname so browser cookies are same-site.
            config.api_url = f"http://localhost:{self._poll_for_servers(timeout=30).getsockname()[1]}"
            print("Building frontend...")  # for pytest diagnosis #noqa: T201
            reflex.utils.build.setup_frontend(self.app_path)

        print("Frontend starting...")  # for pytest diagnosis #noqa: T201

        # Start the frontend.
        self.frontend_process = reflex.utils.processes.new_process(
            _frontend_dev_command(),
            cwd=self.app_path / reflex.utils.prerequisites.get_web_dir(),
            # The development condition lets react-router's dev CLI skip the
            # relaunch it otherwise needs to enable that condition.
            env=_with_development_condition({
                **os.environ,
                "PORT": "0",
                "NO_COLOR": "1",
            }),
            **FRONTEND_POPEN_ARGS,
        )

    def _wait_frontend(self):
        if self.frontend_process is None or self.frontend_process.stdout is None:
            msg = "Frontend process has no stdout."
            raise RuntimeError(msg)
        while self.frontend_url is None:
            line = self.frontend_process.stdout.readline()
            if not line:
                break
            print(line)  # for pytest diagnosis #noqa: T201
            m = re.search(reflex.constants.ReactRouter.FRONTEND_LISTENING_REGEX, line)
            if m is not None:
                self.frontend_url = m.group(1)
                config = get_config()
                config.deploy_url = self.frontend_url
                break
        if self.frontend_url is None:
            msg = "Frontend did not start"
            raise RuntimeError(msg)

        def consume_frontend_output():
            while True:
                try:
                    line = (
                        self.frontend_process.stdout.readline()  # pyright: ignore [reportOptionalMemberAccess]
                    )
                # catch I/O operation on closed file.
                except ValueError as e:
                    logger.debug(str(e))
                    break
                if not line:
                    break

        self.frontend_output_thread = threading.Thread(target=consume_frontend_output)
        self.frontend_output_thread.start()

    def start(self) -> Self:
        """Start the backend in a new thread and dev frontend as a separate process.

        If a step fails, whatever the earlier steps started is stopped: a failure
        in ``__enter__`` never reaches ``__exit__``. Once the app is up, the heap
        is frozen until ``stop()``, unless something else has frozen objects
        already: the ``gc.unfreeze()`` in ``stop()`` would thaw those too.

        Returns:
            self
        """
        # A URL left by a previous run would pass for the new frontend being up.
        self.frontend_url = None
        try:
            self._initialize_app()
            self._start_backend()
            self._start_frontend()
            self._wait_frontend()
            # The app lives until stop(): full collections skip it instead of walking
            # it, which stalls the backend's event loop in a large app.
            if not gc.get_freeze_count():
                # Collect first, so the startup's garbage is freed rather than frozen.
                gc.collect()
                # Flag first: an interrupt in between leaves stop() unfreezing an
                # empty freeze, not a freeze that nothing thaws.
                self._froze_heap = True
                gc.freeze()
        except BaseException as start_error:
            try:
                self.stop()
            except Exception as stop_error:
                # The startup failure is the one to report.
                start_error.add_note(
                    f"Stopping the harness after it failed to start also failed: {stop_error!r}"
                )
            raise
        return self

    @staticmethod
    def get_app_global_source(key: str, value: Any):
        """Get the source code of a global object.
        If value is a function or class we render the actual
        source of value otherwise we assign value to key.

        Args:
            key: variable name to assign value to.
            value: value of the global variable.

        Returns:
            The rendered app global code.
        """
        if not isinstance(value, type) and not inspect.isfunction(value):
            return f"{key} = {value!r}"
        return inspect.getsource(value)

    def __enter__(self) -> Self:
        """Contextmanager protocol for `start()`.

        Returns:
            Instance of AppHarness after calling start()
        """
        return self.start()

    def stop(self) -> None:
        """Stop the frontend and backend servers.

        Safe to call more than once, and after a ``start()`` that failed part
        way: only what is still running is stopped, and the heap is unfrozen only
        once after the ``start()`` that froze it.

        Raises:
            ExceptionGroup: If a browser failed to quit, once everything else is
                stopped.
        """
        # First, so the collector can free this app even if a step below raises.
        if self._froze_heap:
            self._froze_heap = False
            gc.unfreeze()
        try:
            import psutil
        except ImportError as exc:
            msg = (
                "AppHarness cleanup requires `psutil`. Install it with "
                "`pip install 'reflex[testing]'`."
            )
            raise ImportError(msg) from exc

        # Quit browsers first to avoid any lingering events being sent during shutdown.
        # A browser that already crashed can fail to quit; the rest of the teardown
        # still runs, and the errors are raised once it is done.
        quit_errors = []
        for driver in self._frontends:
            try:
                driver.quit()
            except Exception as exc:
                quit_errors.append(exc)
        self._frontends.clear()

        # Only a harness that registered an app of its own has states to forget;
        # otherwise they would be the caller's.
        if self._registry_token is not None:
            app_package = (
                self.app_module.__name__ if self.app_module else self.app_name
            ).partition(".")[0]
            self._cache_app_state_modules(app_package)
            self._preserve_new_shared_module_states()
            if self._previous_harness_flag is None:
                os.environ.pop(reflex.constants.APP_HARNESS_FLAG, None)
            else:
                os.environ[reflex.constants.APP_HARNESS_FLAG] = (
                    self._previous_harness_flag
                )
            self._reload_state_module()
            RegistrationContext.reset(self._registry_token)
            self._registry_token = None

        if self.backend is not None:
            self.backend.should_exit = True
        # A reaped process has a returncode: it was stopped already.
        if (
            self.frontend_process is not None
            and self.frontend_process.returncode is None
        ):
            # https://stackoverflow.com/a/70565806
            try:
                frontend_children = psutil.Process(self.frontend_process.pid).children(
                    recursive=True
                )
            except psutil.NoSuchProcess:
                # It exited on its own, e.g. the frontend failed to start.
                frontend_children = []
            if sys.platform == "win32":
                self.frontend_process.terminate()
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(self.frontend_process.pid), signal.SIGTERM)
            # kill any remaining child processes
            for child in frontend_children:
                # It's okay if the process is already gone.
                with contextlib.suppress(psutil.NoSuchProcess):
                    child.terminate()
            _, still_alive = psutil.wait_procs(frontend_children, timeout=3)
            for child in still_alive:
                # It's okay if the process is already gone.
                with contextlib.suppress(psutil.NoSuchProcess):
                    child.kill()
            # wait for main process to exit
            self.frontend_process.communicate()
        if self.backend_thread is not None:
            self.backend_thread.join()
        if self.frontend_output_thread is not None:
            self.frontend_output_thread.join()
        if quit_errors:
            msg = "Quitting the browsers of the harness failed"
            raise ExceptionGroup(msg, quit_errors)

    def __exit__(self, *excinfo) -> None:
        """Contextmanager protocol for `stop()`.

        Args:
            excinfo: sys.exc_info captured in the context block
        """
        self.stop()

    @staticmethod
    def _poll_for(
        target: Callable[[], T],
        timeout: TimeoutType = None,
        step: TimeoutType = None,
    ) -> T | Literal[False]:
        """Generic polling logic.

        Args:
            target: callable that returns truthy if polling condition is met.
            timeout: max polling time
            step: interval between checking target()

        Returns:
            return value of target() if truthy within timeout
            False if timeout elapses
        """
        if timeout is None:
            timeout = DEFAULT_TIMEOUT
        if step is None:
            step = POLL_INTERVAL
        deadline = time.time() + timeout
        while time.time() < deadline:
            with contextlib.suppress(Exception):
                success = target()
                if success:
                    return success
            time.sleep(step)
        return False

    @staticmethod
    async def _poll_for_async(
        target: Callable[[], Coroutine[None, None, T]],
        timeout: TimeoutType = None,
        step: TimeoutType = None,
    ) -> T | bool:
        """Generic polling logic for async functions.

        Args:
            target: callable that returns truthy if polling condition is met.
            timeout: max polling time
            step: interval between checking target()

        Returns:
            return value of target() if truthy within timeout
            False if timeout elapses
        """
        if timeout is None:
            timeout = DEFAULT_TIMEOUT
        if step is None:
            step = POLL_INTERVAL
        deadline = time.time() + timeout
        while time.time() < deadline:
            success = await target()
            if success:
                return success
            await asyncio.sleep(step)
        return False

    def _poll_for_servers(self, timeout: TimeoutType = None) -> socket.socket:
        """Poll backend server for listening sockets.

        Args:
            timeout: how long to wait for listening socket.

        Returns:
            first active listening socket on the backend

        Raises:
            RuntimeError: when the backend hasn't started running
            TimeoutError: when server or sockets are not ready
        """
        if self.backend is None:
            msg = "Backend is not running."
            raise RuntimeError(msg)
        backend = self.backend
        # check for servers to be initialized
        if not self._poll_for(
            target=lambda: getattr(backend, "servers", False),
            timeout=timeout,
        ):
            msg = "Backend servers are not initialized."
            raise TimeoutError(msg)
        # check for sockets to be listening
        if not self._poll_for(
            target=lambda: getattr(backend.servers[0], "sockets", False),
            timeout=timeout,
        ):
            msg = "Backend is not listening."
            raise TimeoutError(msg)
        return backend.servers[0].sockets[0]

    def frontend(
        self,
        driver_clz: type[WebDriver] | None = None,
        driver_kwargs: dict[str, Any] | None = None,
        driver_options: ArgOptions | None = None,
        driver_option_args: list[str] | None = None,
        driver_option_capabilities: dict[str, Any] | None = None,
    ) -> WebDriver:
        """Get a selenium webdriver instance pointed at the app.

        Args:
            driver_clz: webdriver.Chrome (default), webdriver.Firefox, webdriver.Safari,
                webdriver.Edge, etc
            driver_kwargs: additional keyword arguments to pass to the webdriver constructor
            driver_options: selenium ArgOptions instance to pass to the webdriver constructor
            driver_option_args: additional arguments for the webdriver options
            driver_option_capabilities: additional capabilities for the webdriver options

        Returns:
            Instance of the given webdriver navigated to the frontend url of the app.

        Raises:
            RuntimeError: when selenium is not importable or frontend is not running
        """
        if not has_selenium:
            msg = (
                "Frontend functionality requires `selenium` to be installed, "
                "and it could not be imported."
            )
            raise RuntimeError(msg)
        if self.frontend_url is None:
            msg = "Frontend is not running."
            raise RuntimeError(msg)
        want_headless = False
        if environment.APP_HARNESS_HEADLESS.get():
            want_headless = True
        if driver_clz is None:
            requested_driver = environment.APP_HARNESS_DRIVER.get()
            driver_clz = getattr(webdriver, requested_driver)  # pyright: ignore [reportPossiblyUnboundVariable]
            if driver_options is None:
                driver_options = getattr(webdriver, f"{requested_driver}Options")()  # pyright: ignore [reportPossiblyUnboundVariable]
        if driver_clz is webdriver.Chrome:  # pyright: ignore [reportPossiblyUnboundVariable]
            if driver_options is None:
                from selenium.webdriver.chrome.options import Options

                driver_options = Options()  # pyright: ignore [reportPossiblyUnboundVariable]
            driver_options.add_argument("--class=AppHarness")
            if want_headless:
                driver_options.add_argument("--headless=new")
        elif driver_clz is webdriver.Firefox:  # pyright: ignore [reportPossiblyUnboundVariable]
            if driver_options is None:
                from selenium.webdriver.firefox.options import Options

                driver_options = Options()  # pyright: ignore [reportPossiblyUnboundVariable]
            if want_headless:
                driver_options.add_argument("-headless")
        elif driver_clz is webdriver.Edge:  # pyright: ignore [reportPossiblyUnboundVariable]
            if driver_options is None:
                from selenium.webdriver.edge.options import Options

                driver_options = Options()  # pyright: ignore [reportPossiblyUnboundVariable]
            if want_headless:
                driver_options.add_argument("headless")
        if driver_options is None:
            msg = f"Could not determine options for {driver_clz}"
            raise RuntimeError(msg)
        if args := environment.APP_HARNESS_DRIVER_ARGS.get():
            for arg in args.split(","):
                driver_options.add_argument(arg)
        if driver_option_args is not None:
            for arg in driver_option_args:
                driver_options.add_argument(arg)
        if driver_option_capabilities is not None:
            for key, value in driver_option_capabilities.items():
                driver_options.set_capability(key, value)
        if driver_kwargs is None:
            driver_kwargs = {}
        driver = driver_clz(options=driver_options, **driver_kwargs)  # pyright: ignore [reportOptionalCall, reportArgumentType]
        driver.get(self.frontend_url)
        self._frontends.append(driver)
        return driver

    def token_manager(self) -> TokenManager:
        """Get the token manager for the app instance.

        Returns:
            The current token_manager attached to the app's EventNamespace.
        """
        assert self.app_instance is not None
        app_event_namespace = self.app_instance.event_namespace
        assert app_event_namespace is not None
        app_token_manager = app_event_namespace._token_manager
        assert app_token_manager is not None
        return app_token_manager

    def poll_for_content(
        self,
        element: WebElement,
        timeout: TimeoutType = None,
        exp_not_equal: str = "",
    ) -> str:
        """Poll element.text for change.

        Args:
            element: selenium webdriver element to check
            timeout: how long to poll element.text
            exp_not_equal: exit the polling loop when the element text does not match

        Returns:
            The element text when the polling loop exited

        Raises:
            TimeoutError: when the timeout expires before text changes
        """
        if not self._poll_for(
            target=lambda: element.text != exp_not_equal,
            timeout=timeout,
        ):
            msg = f"{element} content remains {exp_not_equal!r} while polling."
            raise TimeoutError(msg)
        return element.text

    def poll_for_value(
        self,
        element: WebElement,
        timeout: TimeoutType = None,
        exp_not_equal: str | Sequence[str] = "",
    ) -> str | None:
        """Poll element.get_attribute("value") for change.

        Args:
            element: selenium webdriver element to check
            timeout: how long to poll element value attribute
            exp_not_equal: exit the polling loop when the value does not match

        Returns:
            The element value when the polling loop exited

        Raises:
            TimeoutError: when the timeout expires before value changes
        """
        exp_not_equal = (
            (exp_not_equal,) if isinstance(exp_not_equal, str) else exp_not_equal
        )
        if not self._poll_for(
            target=lambda: element.get_attribute("value") not in exp_not_equal,
            timeout=timeout,
        ):
            msg = f"{element} content remains {exp_not_equal!r} while polling."
            raise TimeoutError(msg)
        return element.get_attribute("value")

    @staticmethod
    def poll_for_or_raise_timeout(
        target: Callable[[], T],
        timeout: TimeoutType = None,
        step: TimeoutType = None,
    ) -> T:
        """Poll target callable for a truthy return value.

        Like `_poll_for`, but raises a `TimeoutError` if the target does not
        return a truthy value within the timeout.

        Args:
            target: callable that returns truthy if polling condition is met.
            timeout: max polling time
            step: interval between checking target()

        Returns:
            return value of target() if truthy within timeout

        Raises:
            TimeoutError: when target does not return a truthy value within timeout
        """
        result = AppHarness._poll_for(
            target=target,
            timeout=timeout,
            step=step,
        )
        if result is False:
            msg = "Target did not return a truthy value while polling."
            raise TimeoutError(msg)
        return result

    @staticmethod
    def expect(
        target: Callable[[], T],
        timeout: TimeoutType = None,
        step: TimeoutType = None,
    ):
        """Expect a target callable to return a truthy value within the timeout.

        Args:
            target: callable that returns truthy if polling condition is met.
            timeout: max polling time
            step: interval between checking target()
        """
        AppHarness.poll_for_or_raise_timeout(
            target=target,
            timeout=timeout,
            step=step,
        )


class AppHarnessProd(AppHarness):
    """AppHarnessProd executes a reflex app in-process for testing.

    In prod mode, instead of running `react-router dev` the app is exported as static
    files and served via Starlette StaticFiles in a dedicated Uvicorn server.
    Additionally, the backend runs in multi-worker mode.
    """

    frontend_thread: threading.Thread | None = None
    frontend_server: uvicorn.Server | None = None

    def _run_frontend(self):
        uvicorn = _get_uvicorn()
        with chdir(self.app_path):
            frontend_app = reflex.utils.exec._frontend_prod_app()
        self.frontend_server = uvicorn.Server(
            uvicorn.Config(
                app=frontend_app,
                host="127.0.0.1",
                port=0,
            )
        )
        self.frontend_server.run()

    def _start_frontend(self):
        # Set up the frontend.
        with chdir(self.app_path):
            config = get_config()
            print("Polling for servers...")  # for pytest diagnosis #noqa: T201
            config.api_url = "http://{}:{}".format(
                *self._poll_for_servers(timeout=30).getsockname(),
            )
            print("Building frontend...")  # for pytest diagnosis #noqa: T201

            get_config().loglevel = reflex.constants.LogLevel.INFO

            reflex.utils.prerequisites.assert_in_reflex_dir()

            if reflex.utils.prerequisites.needs_reinit():
                reflex.reflex._init(name=get_config().app_name)

            export(
                zipping=False,
                frontend=True,
                backend=False,
                loglevel=reflex.constants.LogLevel.INFO,
                env=reflex.constants.Env.PROD,
            )

        print("Frontend starting...")  # for pytest diagnosis #noqa: T201

        self.frontend_thread = threading.Thread(target=self._run_frontend)
        self.frontend_thread.start()

    def _wait_frontend(self):
        self._poll_for(
            lambda: (
                self.frontend_server is not None
                and getattr(self.frontend_server, "servers", [])
                and self.frontend_server.servers[0].sockets
            )
        )
        if (
            self.frontend_server is None
            or not self.frontend_server.servers[0].sockets
            or not self.frontend_server.servers[0].sockets[0].fileno()
        ):
            msg = "Frontend did not start"
            raise RuntimeError(msg)
        frontend_socket = self.frontend_server.servers[0].sockets[0]
        config = get_config()
        self.frontend_url = "http://{}:{}".format(
            *frontend_socket.getsockname()
        ) + config.prepend_frontend_path("/")
        config.deploy_url = self.frontend_url

    def _start_backend(self, port: int = 0):
        """Start a production backend with its worker settings on the requested port.

        Args:
            port: Backend port, or zero to choose an available port.
        """
        if self.app_asgi is None:
            msg = "App was not initialized."
            raise RuntimeError(msg)
        environment.REFLEX_SKIP_COMPILE.set(True)
        uvicorn = _get_uvicorn()
        self.backend = uvicorn.Server(
            uvicorn.Config(
                app=self.app_asgi,
                host="127.0.0.1",
                port=port,
                workers=reflex.utils.processes.get_num_workers(),
            ),
        )
        self.backend.shutdown = self._get_backend_shutdown_handler()

        def _run_backend(context: contextvars.Context) -> None:
            if self.backend is not None:
                context.run(self.backend.run)

        print(  # noqa: T201
            "Creating backend in a new thread..."
        )
        self.backend_thread = threading.Thread(
            target=_run_backend, args=(contextvars.copy_context(),)
        )
        self.backend_thread.start()
        print("Backend started.")  # for pytest diagnosis #noqa: T201

    def _poll_for_servers(self, timeout: TimeoutType = None) -> socket.socket:
        try:
            return super()._poll_for_servers(timeout)
        finally:
            environment.REFLEX_SKIP_COMPILE.set(None)

    def stop(self):
        """Stop the frontend and backend servers."""
        if self.frontend_server is not None:
            self.frontend_server.should_exit = True
        try:
            super().stop()
        finally:
            if self.frontend_thread is not None:
                self.frontend_thread.join()
