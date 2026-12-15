import copy

from pytest_codspeed import BenchmarkFixture
from reflex_base.components.component import Component
from reflex_base.plugins import CompileContext, CompilerHooks, PageContext

import reflex as rx
from reflex.app import UnevaluatedPage
from reflex.compiler import compiler
from reflex.compiler.plugins import DefaultCollectorPlugin, default_page_plugins
from reflex.compiler.plugins.memoize import MemoizeStatefulPlugin

RADIX_CARD_COUNT = 50


class RadixPageState(rx.State):
    """State that makes the Radix page's components stateful."""

    label: rx.Field[str] = rx.field("label")

    @rx.event
    def noop(self):
        """Do nothing."""


def import_templates():
    # Importing the templates module to avoid the import time in the benchmark
    import reflex.compiler.templates  # noqa: F401


def _compile_page_context(component: Component) -> PageContext:
    # The compiler mutates the tree in place when it inserts memo wrappers, so
    # benchmark iterations need an isolated copy of the input.
    component = copy.deepcopy(component)
    page_ctx = PageContext(
        name="benchmark",
        route="/benchmark",
        root_component=component,
    )
    hooks = CompilerHooks(
        plugins=(MemoizeStatefulPlugin(), DefaultCollectorPlugin()),
    )
    compile_ctx = CompileContext(pages=[], hooks=hooks)

    with compile_ctx, page_ctx:
        page_ctx.root_component = hooks.compile_component(
            page_ctx.root_component,
            page_context=page_ctx,
            compile_context=compile_ctx,
        )
        hooks.compile_page(page_ctx, compile_context=compile_ctx)

    return page_ctx


def _compile_page(component: Component) -> str:
    page_ctx = _compile_page_context(component)
    page_ctx.frontend_imports = page_ctx.merged_imports(collapse=True)
    return compiler.compile_page_from_context(page_ctx)[1]


def _compile_page_full_context(unevaluated_page) -> str:
    page = UnevaluatedPage(route="/benchmark", component=unevaluated_page)
    compile_ctx = CompileContext(
        pages=[page],
        hooks=CompilerHooks(plugins=default_page_plugins()),
    )

    with compile_ctx:
        compiled_pages = compile_ctx.compile()

    output_code = compiled_pages["/benchmark"].output_code
    if output_code is None:
        msg = "CompileContext did not produce output code for the benchmark page."
        raise RuntimeError(msg)
    return output_code


def test_compile_page(
    evaluated_page: Component,
    benchmark: BenchmarkFixture,
):
    import_templates()

    benchmark(lambda: _compile_page(evaluated_page))


def test_compile_page_full_context(
    unevaluated_page,
    benchmark: BenchmarkFixture,
):
    import_templates()

    benchmark(lambda: _compile_page_full_context(unevaluated_page))


def _many_radix_components_page() -> Component:
    """Build a stateful page made of many Radix Themes components.

    Returns:
        The page's root component.
    """
    return rx.box(*[
        rx.card(
            rx.flex(
                rx.heading("Title"),
                rx.text(RadixPageState.label),
                rx.badge("badge"),
                rx.button("Go", on_click=RadixPageState.noop),
            )
        )
        for _ in range(RADIX_CARD_COUNT)
    ])


def test_compile_many_radix_components(benchmark: BenchmarkFixture):
    """Compile a page where every card repeats several Radix Themes components.

    Args:
        benchmark: The codspeed benchmark fixture.
    """
    import_templates()

    benchmark(lambda: _compile_page_full_context(_many_radix_components_page))


def test_compile_all_artifacts(
    evaluated_page: Component,
    benchmark: BenchmarkFixture,
):
    """Compile a page collecting every artifact (imports, hooks, code, app_wrap).

    Exercises the full single walk of the component tree that produces imports,
    hooks, custom code, and app_wrap components together.
    """
    benchmark(
        lambda: _compile_page_context(evaluated_page).merged_imports(collapse=True)
    )
