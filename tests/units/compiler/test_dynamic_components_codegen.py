"""Code generation tests for dynamic components."""

import dataclasses
from pathlib import Path

import pytest
from reflex_base.components.component import field
from reflex_base.components.dynamic import (
    _reset_bundled_libraries_for_compile,
    bundle_library,
)
from reflex_base.constants import Templates
from reflex_base.registry import RegistrationContext
from reflex_base.utils import serializers
from reflex_base.utils.imports import ImportVar, ParsedImportDict
from reflex_base.vars.base import Var
from reflex_components_core.base.bare import Bare

import reflex as rx
from reflex.compiler import compiler
from reflex.state import State

STATE_JS_TEMPLATE = Templates.Dirs.WEB_TEMPLATE / "utils" / "state.js"


def app_root_loaders(code: str) -> list[str]:
    """Get the loaders an app root gives its optional libraries.

    Args:
        code: The source of the app root.

    Returns:
        Every entry of its ``loaders`` object, in order.
    """
    lines = code.splitlines()
    start = lines.index("  const loaders = {")
    return [line.strip() for line in lines[start + 1 : lines.index("  };", start)]]


def loader(library: str, alias: str) -> str:
    """Write the loader an app root gives an optional library.

    Args:
        library: The library.
        alias: The name of the module the library is loaded from.

    Returns:
        The entry of the ``loaders`` object.
    """
    return (
        f'"{library}": () => import("$/utils/dynamic_libraries/{alias}")'
        ".then((module) => module.default),"
    )


def test_dynamic_component_codegen_rewrites_bundled_library_subpath() -> None:
    """Bundled Lucide subpaths resolve through their own window namespaces."""
    with RegistrationContext():
        bundle_library("lucide-react")
        code = serializers.serialize(rx.icon("apple"))
        dynamic_code = serializers.serialize(rx.icon(Var("icon_name").to(str)))
        _, app_root_code = compiler.compile_app_root(rx.el.div())

    assert isinstance(code, str)
    assert 'from "lucide-react/dist/esm/icons/apple.mjs"' not in code
    assert (
        "const LucideApple = "
        "window.__reflex['lucide-react/dist/esm/icons/apple.mjs'].default"
    ) in code
    assert isinstance(dynamic_code, str)
    assert 'from "lucide-react/dynamic.mjs"' not in dynamic_code
    assert (
        "const {DynamicIcon} = window.__reflex['lucide-react/dynamic.mjs']"
    ) in dynamic_code
    assert app_root_loaders(app_root_code) == [
        loader("@emotion/react", "emotion_react"),
        loader("lucide-react", "lucide_react"),
        loader(
            "lucide-react/dist/esm/icons/apple.mjs",
            "lucide_react_dist_esm_icons_apple_mjs",
        ),
        loader("lucide-react/dynamic.mjs", "lucide_react_dynamic_mjs"),
    ]


def test_lazy_dynamic_component_lists_only_its_optional_libraries(mocker) -> None:
    """List the optional libraries a dynamic component reads on its first line."""
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(
            app_name="lazy_dynamic_component",
            frontend_lazy_bundled_libraries=True,
        ),
    )
    with RegistrationContext():
        bundle_library("unused-library")
        bundle_library("lucide-react")
        icon_code = serializers.serialize(rx.icon("apple"))
        default_only_code = serializers.serialize(rx.el.div("default libraries"))
        _, app_root_code = compiler.compile_app_root(rx.el.div())
    assert isinstance(icon_code, str)
    assert isinstance(default_only_code, str)
    # Default libraries are always in window.__reflex, so they are not listed.
    assert icon_code.split("\n", 1)[0] == (
        '//__reflex_evaluate:["lucide-react/dist/esm/icons/apple.mjs"]'
    )
    assert default_only_code.split("\n", 1)[0] == "//__reflex_evaluate:[]"
    # The app can load the unused library, but the icon does not request it.
    assert app_root_loaders(app_root_code) == [
        loader("@emotion/react", "emotion_react"),
        loader("unused-library", "unused_library"),
        loader("lucide-react", "lucide_react"),
        loader(
            "lucide-react/dist/esm/icons/apple.mjs",
            "lucide_react_dist_esm_icons_apple_mjs",
        ),
    ]


@pytest.mark.parametrize("reactive", [False, True])
@pytest.mark.parametrize("placement", ["direct", "nested", "libraryless", "prop"])
def test_component_registration_bundles_subpaths_before_serialization(
    reactive: bool, placement: str
):
    """Prebundle a component that is absent from the initial state.

    Args:
        reactive: Whether the component uses a named dynamic-icon import.
        placement: Where the icon appears in the registered prototype.
    """
    icon = rx.icon(Var("icon_name").to(str)) if reactive else rx.icon("apple")
    if placement == "nested":
        prototype = rx.hstack(rx.el.div(icon))
    elif placement == "libraryless":
        prototype = rx.el.div(rx.hstack(icon))
    elif placement == "prop":

        class ComponentWithSlot(rx.Component):
            """A component accepting a tree through a component-valued prop."""

            tag = "ComponentWithSlot"
            library = "slot-library"
            slot: rx.Component | None = field(default=None)

        prototype = ComponentWithSlot.create(slot=rx.hstack(rx.el.div(icon)))
    else:
        prototype = icon
    subpath, alias = (
        ("lucide-react/dynamic.mjs", "lucide_react_dynamic_mjs")
        if reactive
        else (
            "lucide-react/dist/esm/icons/apple.mjs",
            "lucide_react_dist_esm_icons_apple_mjs",
        )
    )
    libraries = {
        "direct": [],
        "nested": [loader("@radix-ui/themes", "radix_ui_themes")],
        "libraryless": [loader("@radix-ui/themes", "radix_ui_themes")],
        "prop": [
            loader("slot-library", "slot_library"),
            loader("@radix-ui/themes", "radix_ui_themes"),
        ],
    }[placement]
    with RegistrationContext() as context:
        bundle_library(prototype)
        bundle_library(prototype)
        assert context.bundled_libraries.count(subpath) == 1
        with context.fork():
            _reset_bundled_libraries_for_compile()
            _, app_root_code = compiler.compile_app_root(rx.el.div())
            assert app_root_loaders(app_root_code) == [
                loader("@emotion/react", "emotion_react"),
                *libraries,
                loader(subpath, alias),
            ]
            assert RegistrationContext.get().bundled_libraries.count(subpath) == 1
            code = serializers.serialize(prototype)
        assert isinstance(code, str)
        assert f"window.__reflex['{subpath}']" in code
        assert "cdn.jsdelivr.net/npm/" not in code


@pytest.mark.parametrize("reactive", [False, True])
def test_explicit_subpath_registration_does_not_require_package_root(reactive: bool):
    """Honor an exact subpath registration without sending it to a CDN.

    Args:
        reactive: Whether the component uses a named dynamic-icon import.
    """
    icon = rx.icon(Var("icon_name").to(str)) if reactive else rx.icon("apple")
    subpath, alias = (
        ("lucide-react/dynamic.mjs", "lucide_react_dynamic_mjs")
        if reactive
        else (
            "lucide-react/dist/esm/icons/apple.mjs",
            "lucide_react_dist_esm_icons_apple_mjs",
        )
    )
    with RegistrationContext() as context:
        bundle_library(subpath)
        assert "lucide-react" not in context.bundled_libraries
        _, app_root_code = compiler.compile_app_root(rx.el.div())
        code = serializers.serialize(icon)
        assert "lucide-react" not in context.bundled_libraries
    assert app_root_loaders(app_root_code) == [
        loader("@emotion/react", "emotion_react"),
        loader(subpath, alias),
    ]
    assert isinstance(code, str)
    assert f"window.__reflex['{subpath}']" in code
    assert "cdn.jsdelivr.net/npm/lucide-react" not in code


@pytest.mark.parametrize("lazy", [False, True])
def test_initial_state_components_bundle_their_imports(lazy: bool, mocker):
    """Discover initial component imports without registering a package root.

    Args:
        lazy: Whether optional bundled libraries load lazily.
        mocker: Fixture for configuring library loading.
    """
    with RegistrationContext() as context:

        class InitialOnlyComponent(rx.Component):
            """A default export from a package used only by initial state."""

            library = "initial-only-library@1.0.0"
            lib_dependencies = ["initial-only-helper@1.0.0"]
            tag = "InitialWidget"
            is_default = True

        class InitialComponentState(rx.State):
            """Initial dynamic components with imports absent from the page tree."""

            component: rx.Component = rx.icon("lamp")
            widget: rx.Component = InitialOnlyComponent.create()

            @rx.var
            def counter_ui(self) -> rx.Component:
                """Return an icon nested in a dynamic component tree.

                Returns:
                    The initial counter placeholder.
                """
                return rx.hstack(rx.icon("tag", color="red"))

            @rx.var
            async def nested_components(self) -> list[rx.Component]:
                """Return a component nested in an asynchronously resolved value.

                Returns:
                    An initial component list.
                """
                return [rx.icon("book")]

        mocker.patch(
            "reflex_base.config._get_config",
            return_value=rx.Config(
                app_name="initial_components", frontend_lazy_bundled_libraries=lazy
            ),
        )
        bundle_library(rx.text())
        bundle_library(rx.icon("apple"))
        component_imports: ParsedImportDict = {}
        _, context_code = compiler.compile_contexts(
            InitialComponentState, None, component_imports=component_imports
        )
        _, root_code = compiler.compile_app_root(rx.el.div())
        lucide_imports = next(
            fields
            for library, fields in component_imports.items()
            if library.startswith("lucide-react@")
        )
        for icon in ("tag", "lamp", "book"):
            subpath = f"lucide-react/dist/esm/icons/{icon}.mjs"
            assert subpath in context.bundled_libraries
            assert f"window.__reflex['{subpath}'].default" in context_code
            assert subpath not in context._explicit_bundled_libraries
            assert any(
                field.package_path == f"/dist/esm/icons/{icon}.mjs" and field.install
                for field in lucide_imports
            )
        libraries = [
            ("@emotion/react", "emotion_react"),
            ("@radix-ui/themes", "radix_ui_themes"),
            *(
                (
                    f"lucide-react/dist/esm/icons/{icon}.mjs",
                    f"lucide_react_dist_esm_icons_{icon}_mjs",
                )
                for icon in ("apple", "lamp", "tag", "book")
            ),
            ("initial-only-library", "initial_only_library"),
        ]
        if lazy:
            assert app_root_loaders(root_code) == [
                loader(library, alias) for library, alias in libraries
            ]
        else:
            assert [
                line
                for line in root_code.splitlines()
                if line.startswith("import * as")
            ] == [
                'import * as React from "react";',
                'import * as emotion_react from "@emotion/react";',
                'import * as utils_context from "$/utils/context";',
                'import * as utils_context_registry from "$/utils/context-registry";',
                'import * as utils_state from "$/utils/state";',
                'import * as utils_refs from "$/utils/refs";',
                *(
                    f'import * as {alias} from "{library}";'
                    for library, alias in libraries[1:]
                ),
            ]
        assert "cdn.jsdelivr.net/npm/lucide-react" not in context_code
        assert (
            "const InitialWidget = window.__reflex['initial-only-library'].default"
            in context_code
        )
        assert component_imports["initial-only-library@1.0.0"][0].install
        assert component_imports["initial-only-helper@1.0.0"][0].install
        assert "initial-only-helper" not in context.bundled_libraries
        assert "lucide-react" not in context.bundled_libraries
        _reset_bundled_libraries_for_compile()
        assert "lucide-react/dist/esm/icons/apple.mjs" in context.bundled_libraries
        assert "lucide-react/dist/esm/icons/tag.mjs" not in context.bundled_libraries


@pytest.mark.parametrize("with_backend_dir", [False, True])
def test_backend_startup_discovers_initial_component_imports(
    with_backend_dir: bool, tmp_path: Path, monkeypatch, mocker
):
    """Reconstruct initial component bundles in a fresh backend registration context.

    Args:
        with_backend_dir: Whether startup uses the saved stateful-page marker.
        tmp_path: Directory for backend metadata.
        monkeypatch: Fixture for changing the application directory.
        mocker: Fixture for selecting backend-only startup.
    """
    monkeypatch.chdir(tmp_path)
    with RegistrationContext() as context:

        class BackendComponentState(rx.State):
            """A backend initialized without frontend compilation."""

            @rx.var
            def initial_icon(self) -> rx.Component:
                """Return the icon that must already be bundled in the frontend.

                Returns:
                    The initial tag icon.
                """
                return rx.icon("tag")

        mocker.patch(
            "reflex_base.config._get_config",
            return_value=rx.Config(app_name="backend_components", plugins=[]),
        )
        bundle_library(rx.icon("apple"))
        app = rx.App()
        app.add_page(
            lambda: rx.el.div(BackendComponentState.initial_icon), route="index"
        )
        mocker.patch.object(app, "_should_compile", return_value=False)
        backend_dir = tmp_path / "backend"
        mocker.patch.object(
            compiler.prerequisites, "get_backend_dir", return_value=backend_dir
        )
        if with_backend_dir:
            backend_dir.mkdir()
            (backend_dir / rx.constants.Dirs.STATEFUL_PAGES).write_text('["index"]')
        compile_root = mocker.patch.object(compiler, "compile_app_root")
        assert "lucide-react/dist/esm/icons/tag.mjs" not in context.bundled_libraries
        assert compiler.compile_app(app, use_rich=False) is False
        code = serializers.serialize(rx.icon("tag"))
        assert isinstance(code, str)
        assert "window.__reflex['lucide-react/dist/esm/icons/tag.mjs'].default" in code
        assert "cdn.jsdelivr.net/npm/lucide-react" not in code
        assert "lucide-react" not in context.bundled_libraries
        compile_root.assert_not_called()


@pytest.mark.parametrize("library", ["test-library@1.0.0", "@test/library@1.0.0"])
@pytest.mark.parametrize("is_default", [False, True])
def test_component_registration_uses_import_var_subpath(library: str, is_default: bool):
    """Bundle a specialized component's module without its unused package root.

    Args:
        library: The versioned package containing the component.
        is_default: Whether the specialized module exports the component by default.
    """

    class SubpathComponent(rx.Component):
        """A component that declares its deep import through import_var."""

        tag = "Widget"
        alias = "DeepWidget"

        @property
        def import_var(self) -> ImportVar:
            """Import the component directly from its specialized module.

            Returns:
                The component's default or named subpath import.
            """
            return ImportVar(
                self.tag,
                alias=self.alias,
                is_default=is_default,
                package_path="/deep.mjs",
            )

    component = SubpathComponent.create(library=library)
    root = library.removesuffix("@1.0.0")
    subpath = f"{root}/deep.mjs"
    with RegistrationContext() as context:
        bundle_library(component)
        with context.fork() as forked:
            _reset_bundled_libraries_for_compile()
            _, app_root_code = compiler.compile_app_root(rx.el.div())
            assert app_root_loaders(app_root_code) == [
                loader("@emotion/react", "emotion_react"),
                loader(subpath, "test_library_deep_mjs"),
            ]
            assert root not in forked.bundled_libraries
            code = serializers.serialize(component)
            assert root not in forked.bundled_libraries
    assert isinstance(code, str)
    declaration = (
        f"const DeepWidget = window.__reflex['{subpath}'].default"
        if is_default
        else f"const {{Widget: DeepWidget}} = window.__reflex['{subpath}']"
    )
    assert declaration in code
    assert "cdn.jsdelivr.net/npm/" not in code


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (
            [ImportVar("Widget", is_default=True, alias="DeepWidget")],
            ["const DeepWidget = {window}.default"],
        ),
        (
            [ImportVar("Widget", alias="DeepWidget")],
            ["const {Widget: DeepWidget} = {window}"],
        ),
        ([ImportVar("*", alias="DeepNamespace")], ["const DeepNamespace = {window}"]),
        (
            [
                ImportVar("Widget", is_default=True),
                ImportVar("value", alias="deepValue"),
            ],
            ["const Widget = {window}.default", "const {value: deepValue} = {window}"],
        ),
    ],
)
@pytest.mark.parametrize("bundle_root", [False, True])
def test_dynamic_component_bundled_subpath_import_forms(
    fields: list[ImportVar], expected: list[str], bundle_root: bool
):
    """Preserve default, named, namespace and mixed bindings from exact subpaths.

    Args:
        fields: Import bindings requested from the subpath.
        expected: Declarations expected in the dynamic module.
        bundle_root: Whether the root package or only the subpath is registered.
    """
    test_library = "test-library@1.0.0"

    class SubpathComponent(rx.Component):
        """A component with an additional bundled subpath dependency."""

        library = test_library
        tag = "RootComponent"

        def add_imports(self) -> ParsedImportDict:
            """Import bindings from a module below the package root.

            Returns:
                The requested versioned subpath imports.
            """
            return {
                test_library: [
                    dataclasses.replace(field, package_path="/deep.mjs")
                    for field in fields
                ]
            }

    with RegistrationContext() as context:
        bundle_library("test-library" if bundle_root else "test-library/deep.mjs")
        code = serializers.serialize(SubpathComponent.create())
        assert isinstance(code, str)
        assert 'from "test-library/deep.mjs"' not in code
        for declaration in expected:
            assert (
                declaration.replace(
                    "{window}", "window.__reflex['test-library/deep.mjs']"
                )
                in code
            )
        assert context.bundled_libraries.count("test-library/deep.mjs") == 1
        if not bundle_root:
            assert 'from "https://cdn.jsdelivr.net/npm/test-library@1.0.0/+esm"' in code


@pytest.mark.parametrize("is_default", [False, True])
def test_dynamic_component_unbundled_subpath_falls_back_to_cdn_subpath(
    is_default: bool,
):
    """Send an unbundled subpath import to the CDN url of that subpath.

    Args:
        is_default: Whether the subpath binding is a default import.
    """
    test_library = "test-library@1.0.0"

    class UnbundledSubpathComponent(rx.Component):
        """A component importing from a module below an unbundled package root."""

        library = test_library
        tag = "RootComponent"

        def add_imports(self) -> ParsedImportDict:
            """Import a binding from a module below the package root.

            Returns:
                The requested versioned subpath import.
            """
            return {
                test_library: [
                    ImportVar("Widget", is_default=is_default, package_path="/deep.mjs")
                ]
            }

    with RegistrationContext():
        code = serializers.serialize(UnbundledSubpathComponent.create())

    assert isinstance(code, str)
    # `/+esm` has to end the path; jsdelivr answers 404 for anything after it.
    assert "/+esm/deep.mjs" not in code
    assert (
        'from "https://cdn.jsdelivr.net/npm/test-library@1.0.0/deep.mjs/+esm"' in code
    )


def test_dynamic_component_codegen_wires_event_handlers() -> None:
    """Dynamic component codegen should preserve backend event handlers."""
    state = State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    component = rx.el.div(
        rx.el.button("hydrate", on_click=State.set_is_hydrated(True)),
        rx.el.span(state.is_hydrated),
        rx.el.button("unhydrate", on_click=State.set_is_hydrated(False)),
    )
    code = serializers.serialize(component)

    assert isinstance(code, str)
    assert code.startswith("//__reflex_evaluate")
    assert "const {Fragment,createElement: jsx,useEffect}" in code
    # ``addEvents`` is now a module-level callable in ``$/utils/context``;
    # no more ``useContext(EventLoopContext)`` hoist needed for dispatch.
    assert "const {addEvents} = window.__reflex['$/utils/context']" in code
    assert (
        "const {ReflexEvent,applyEventActions} = window.__reflex['$/utils/state']"
        in code
    )
    assert "useContext(EventLoopContext)" not in code
    assert code.count("onClick:") == 2
    assert code.count("addEvents(") == 2
    assert code.count("ReflexEvent(") == 2
    assert (
        'ReflexEvent("reflex___state____state.set_is_hydrated", '
        '({ ["value"] : true }), ({  }))'
    ) in code
    assert (
        'ReflexEvent("reflex___state____state.set_is_hydrated", '
        '({ ["value"] : false }), ({  }))'
    ) in code


def test_dynamic_component_codegen_wires_state_var_counter_events() -> None:
    """Dynamic component codegen should preserve stateful counter event handlers."""

    class DynamicCounterCodegenState(rx.State):
        count: int = 0

        @rx.event
        def set_count(self, count: int):
            """Set the counter value.

            Args:
                count: The new counter value.
            """
            self.count = count

        @rx.var
        def counter_ui(self) -> rx.Component:
            """Get a dynamic counter component.

            Returns:
                The dynamic counter component.
            """
            return rx.hstack(
                rx.button(
                    "-",
                    on_click=DynamicCounterCodegenState.set_count(self.count - 1),
                ),
                rx.text(self.count, size="9"),
                rx.button(
                    "+",
                    on_click=DynamicCounterCodegenState.set_count(self.count + 1),
                ),
                spacing="5",
                justify="center",
            )

    state = DynamicCounterCodegenState(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    code = serializers.serialize(state.counter_ui)

    assert isinstance(code, str)
    assert code.startswith("//__reflex_evaluate")
    assert "RadixThemesFlex" in code
    assert "RadixThemesButton" in code
    assert "RadixThemesText" in code
    assert 'justify:"center"' in code
    assert 'gap:"5"' in code
    assert "const {Fragment,createElement: jsx,useEffect}" in code
    assert "const {addEvents} = window.__reflex['$/utils/context']" in code
    assert (
        "const {ReflexEvent,applyEventActions} = window.__reflex['$/utils/state']"
        in code
    )
    assert "useContext(EventLoopContext)" not in code
    assert code.count("onClick:") == 2
    assert code.count("addEvents(") == 2
    assert code.count("ReflexEvent(") == 2
    assert code.count(".set_count") == 2
    assert '({ ["count"] : -1 }), ({  })' in code
    assert '({ ["count"] : 1 }), ({  })' in code
    assert 'jsx(RadixThemesText, ({as:"p",size:"9"}), 0)' in code


def test_dynamic_component_reads_the_registry_of_refs_from_the_window(mocker) -> None:
    """A dynamic element with an id registers its ref through a default library.

    Every app root puts the default libraries in window.__reflex, so the
    component lists nothing to load and its ref hook is always defined.
    """
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(
            app_name="dynamic_refs", frontend_lazy_bundled_libraries=True
        ),
    )
    with RegistrationContext():
        code = serializers.serialize(rx.el.section("Docs", id="docs"))
        _, app_root_code = compiler.compile_app_root(rx.el.div())
    assert code == (
        "//__reflex_evaluate:[]\n"
        "const React = window.__reflex.react;\n"
        "\n"
        "const {Fragment,createElement: jsx,useEffect} = window.__reflex['react']\n"
        "const {useRegisteredRef} = window.__reflex['$/utils/refs']\n"
        "\n"
        "export default function MySSRComponent () {\n"
        '  const ref_docs = useRegisteredRef("ref_docs");\n'
        "  return (\n"
        '    (jsx("section", ({id:"docs",ref:ref_docs}), "Docs"))\n'
        "  )\n"
        "}"
    )
    assert app_root_loaders(app_root_code) == [
        loader("@emotion/react", "emotion_react")
    ]
    assert [
        line.strip() for line in app_root_code.splitlines() if "utils_refs" in line
    ] == ['import * as utils_refs from "$/utils/refs";', '"$/utils/refs": utils_refs,']


def test_dynamic_component_codegen_sorts_dynamic_imports(mocker) -> None:
    """A serialized component emits its dynamic imports sorted.

    ``_get_all_dynamic_imports`` returns a set of strings, which iterates in an
    order that varies with PYTHONHASHSEED, and a component in a state's initial
    value is serialized into the compiled ``context.js``.

    Args:
        mocker: Makes the component's dynamic imports come in reverse order.
    """
    chart = 'const Chart = ClientSide(lazy(() => import("chart")));'
    player = 'const Player = ClientSide(lazy(() => import("player")));'
    mocker.patch.object(Bare, "_get_all_dynamic_imports", return_value=[player, chart])

    with RegistrationContext():
        code = serializers.serialize(rx.el.div())

    assert code == "\n".join([
        "//__reflex_evaluate:[]",
        "const React = window.__reflex.react;",
        "",
        "const {Fragment,createElement: jsx,useEffect} = window.__reflex['react']",
        chart,
        player,
        "",
        "export default function MySSRComponent () {",
        "  ",
        "  return (",
        '    (jsx("div", ({})))',
        "  )",
        "}",
    ])
