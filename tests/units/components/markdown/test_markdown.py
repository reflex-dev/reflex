import copy
import functools
import os
import re
import subprocess
import sys
from collections.abc import Callable

import pytest
from reflex_base.components.component import Component
from reflex_base.components.memo import memo
from reflex_base.plugins import CompileContext, CompilerHooks, PageContext
from reflex_base.utils import memo_paths
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData
from reflex_components_code.code import CodeBlock
from reflex_components_code.shiki_code_block import ShikiHighLevelCodeBlock
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.markdown_component_map import MarkdownComponentMap
from reflex_components_markdown.markdown import Markdown, get_base_component_map
from reflex_components_radix.themes.layout.box import Box
from reflex_components_radix.themes.typography.heading import Heading

import reflex as rx
from reflex.compiler import compiler
from reflex.compiler.plugins import default_page_plugins

# The ``code_block`` memo built by ``syntax_highlighter_memoized_component`` is
# defined in this module, so it compiles to a per-module-unique symbol.
_CODE_BLOCK_MEMO_SYM = memo_paths.mirrored_symbol("CodeBlock", __name__)


class CustomMarkdownComponent(Component, MarkdownComponentMap):
    """A custom markdown component."""

    tag = "CustomMarkdownComponent"
    library = "custom"

    @classmethod
    def get_fn_args(cls) -> tuple[str, ...]:
        """Return the function arguments.

        Returns:
            The function arguments.
        """
        return ("custom_node", "custom_children", "custom_props")

    @classmethod
    def get_fn_body(cls) -> Var:
        """Return the function body.

        Returns:
            The function body.
        """
        return Var(_js_expr="{return custom_node + custom_children + custom_props}")


def syntax_highlighter_memoized_component(codeblock: type[Component]):
    @memo
    def code_block(code: Var[str], language: Var[str]) -> Component:
        return Box.create(
            codeblock.create(
                code,
                language=language,
                class_name="code-block",
                can_copy=True,
            ),
            class_name="relative mb-4",
        )

    def code_block_markdown(*children, **props):
        return code_block(
            code=children[0], language=props.pop("language", "plain"), **props
        )

    return code_block_markdown


@pytest.mark.parametrize(
    ("fn_body", "fn_args", "explicit_return", "expected"),
    [
        (
            None,
            None,
            False,
            Var(_js_expr="(({node, children, ...props}) => undefined)"),
        ),
        ("return node", ("node",), True, Var(_js_expr="(({node}) => {return node})")),
        (
            "return node + children",
            ("node", "children"),
            True,
            Var(_js_expr="(({node, children}) => {return node + children})"),
        ),
        (
            "return node + props",
            ("node", "...props"),
            True,
            Var(_js_expr="(({node, ...props}) => {return node + props})"),
        ),
        (
            "return node + children + props",
            ("node", "children", "...props"),
            True,
            Var(
                _js_expr="(({node, children, ...props}) => {return node + children + props})"
            ),
        ),
    ],
)
def test_create_map_fn_var(fn_body, fn_args, explicit_return, expected):
    result = MarkdownComponentMap.create_map_fn_var(
        fn_body=Var(_js_expr=fn_body, _var_type=str) if fn_body else None,
        fn_args=fn_args,
        explicit_return=explicit_return,
    )
    assert result._js_expr == expected._js_expr


@pytest.mark.parametrize(
    ("cls", "fn_body", "fn_args", "explicit_return", "expected"),
    [
        (
            MarkdownComponentMap,
            None,
            None,
            False,
            Var(_js_expr="(({node, children, ...props}) => undefined)"),
        ),
        (
            MarkdownComponentMap,
            "return node",
            ("node",),
            True,
            Var(_js_expr="(({node}) => {return node})"),
        ),
        (
            CustomMarkdownComponent,
            None,
            None,
            True,
            Var(
                _js_expr="(({custom_node, custom_children, custom_props}) => {return custom_node + custom_children + custom_props})"
            ),
        ),
        (
            CustomMarkdownComponent,
            "return custom_node",
            ("custom_node",),
            True,
            Var(_js_expr="(({custom_node}) => {return custom_node})"),
        ),
    ],
)
def test_create_map_fn_var_subclass(cls, fn_body, fn_args, explicit_return, expected):
    result = cls.create_map_fn_var(
        fn_body=Var(_js_expr=fn_body, _var_type=int) if fn_body else None,
        fn_args=fn_args,
        explicit_return=explicit_return,
    )
    assert result._js_expr == expected._js_expr


@pytest.mark.parametrize(
    ("key", "component_map", "expected"),
    [
        (
            "code",
            {},
            r"""(({node, children, ...props}) => (jsx(RadixThemesCode,{...props},children)))""",
        ),
        (
            "pre",
            {
                "pre": lambda value, **props: ShikiHighLevelCodeBlock.create(
                    value, **props
                )
            },
            r"""(({node, ...rest}) => { const {node: childNode, className, children: components, ...props} = rest.children.props; const children = String(Array.isArray(components) ? components.join('\n') : components).replace(/\n$/, ''); const match = (className || '').match(/language-(?<lang>.*)/); let _language = match ? match[1] : ''; ;             return jsx(RadixThemesBox,{css:({ ["pre"] : ({ ["margin"] : "0", ["padding"] : "24px", ["background"] : "transparent", ["overflowX"] : "auto", ["borderRadius"] : "6px" }) }),...props},jsx(ShikiCode,{code:children,decorations:[],language:_language,theme:((resolvedColorMode?.valueOf?.() === "light"?.valueOf?.()) ? "one-light" : "one-dark-pro"),transformers:[]},));         })""",
        ),
        (
            "h1",
            {
                "h1": lambda value: CustomMarkdownComponent.create(
                    Heading.create(value, as_="h1", size="6", margin_y="0.5em")
                )
            },
            """(({custom_node, custom_children, custom_props}) => (jsx(CustomMarkdownComponent,{...props},jsx(RadixThemesHeading,{as:"h1",css:({ ["marginTop"] : "0.5em", ["marginBottom"] : "0.5em" }),size:"6"},children))))""",
        ),
        (
            "pre",
            {"pre": syntax_highlighter_memoized_component(CodeBlock)},
            r"""(({node, ...rest}) => { const {node: childNode, className, children: components, ...props} = rest.children.props; const children = String(Array.isArray(components) ? components.join('\n') : components).replace(/\n$/, ''); const match = (className || '').match(/language-(?<lang>.*)/); let _language = match ? match[1] : ''; ;             return jsx("""
            + _CODE_BLOCK_MEMO_SYM
            + r""",{code:children,language:_language,...props},);         })""",
        ),
        (
            "pre",
            {"pre": syntax_highlighter_memoized_component(ShikiHighLevelCodeBlock)},
            r"""(({node, ...rest}) => { const {node: childNode, className, children: components, ...props} = rest.children.props; const children = String(Array.isArray(components) ? components.join('\n') : components).replace(/\n$/, ''); const match = (className || '').match(/language-(?<lang>.*)/); let _language = match ? match[1] : ''; ;             return jsx("""
            + _CODE_BLOCK_MEMO_SYM
            + r""",{code:children,language:_language,...props},);         })""",
        ),
    ],
)
def test_markdown_format_component(key, component_map, expected):
    markdown = Markdown.create("# header", component_map=component_map)
    result = markdown.format_component_map()
    print(str(result[key]))
    assert str(result[key]) == expected


def _compile_page_output(root: Component) -> str:
    """Compile ``root`` through the full page pipeline and return the JSX.

    The result includes any per-memo wrapper modules emitted alongside the
    page, so callers can match against JSX wherever the auto-memoize plugin
    chose to place it.

    Reaches into compiler internals (``CompileContext.auto_memo_components``,
    ``compiler.compile_page_from_context``, ``compiler.compile_memo_components``)
    because no public driver returns the combined page+memo JSX text. If those
    APIs are renamed, update here.

    Args:
        root: The page root component to compile.

    Returns:
        The combined page-module JSX plus each per-memo module's JSX.
    """
    page_ctx = PageContext(name="page", route="/page", root_component=root)
    hooks = CompilerHooks(plugins=default_page_plugins())
    compile_ctx = CompileContext(pages=[], hooks=hooks)

    with compile_ctx, page_ctx:
        page_ctx.root_component = hooks.compile_component(
            page_ctx.root_component,
            page_context=page_ctx,
            compile_context=compile_ctx,
        )
        hooks.compile_page(page_ctx, compile_context=compile_ctx)
        _, page_code = compiler.compile_page_from_context(page_ctx)
        memo_files, _ = compiler.compile_memo_components(
            compile_ctx.auto_memo_components.values()
        )
    return "\n".join([page_code, *(code for _, code in memo_files)])


class MarkdownVarChildRegressionState(rx.State):
    """Module-scope state for the Var-child regression test.

    Defined at module scope (not inside the test function) so the state
    registry keys this class by a stable ``module.MarkdownVarChildRegressionState``
    full name, avoiding re-registration leaks under pytest-repeat or duplicate
    test collection.
    """

    some_text: str = "hello"


def test_markdown_var_child_inlined_not_wrapped():
    """``rx.markdown(State.var)`` must inline the Var as the JSX child.

    ``react-markdown`` asserts its ``children`` prop is a string. Without the
    snapshot-boundary wrapper on ``Markdown``, the auto-memoize plugin hoists
    the Bare(state-Var) child into its own ``Bare_comp_<hash>`` React element,
    which renders as ``[object Object]`` at runtime.
    """
    root = Fragment.create(Markdown.create(MarkdownVarChildRegressionState.some_text))
    output = _compile_page_output(root)

    assert "jsx(ReactMarkdown" in output
    assert "Bare_comp_" not in output, (
        "Markdown Var child was wrapped in a Bare_comp_<hash> memoized "
        f"component; ReactMarkdown requires a string child.\nOutput:\n{output}"
    )
    assert "some_text_rx_state_" in output


_SANITIZE_JS = '[rehypeSanitize, {...defaultSchema, attributes: {...defaultSchema.attributes, code: [["className", /^language-./, "math-inline", "math-display"]]}}]'
_COLLAPSE_PREFIX_JS = '(() => (tree) => {const p = "user-content-"; const visit = (node) => {const id = node.properties?.id; if (typeof id === "string" && id.startsWith(p + p)) node.properties.id = id.slice(p.length); node.children?.forEach(visit);}; visit(tree);})'
_SANITIZED_PLUGINS_JS = f"[rehypeRaw, {_SANITIZE_JS}, {_COLLAPSE_PREFIX_JS}, rehypeKatex, rehypeUnwrapImages]"
_RAW_PLUGINS_JS = "[rehypeRaw, rehypeKatex, rehypeUnwrapImages]"


@pytest.mark.parametrize(
    ("source", "kwargs", "expected"),
    [
        ("# literal", {}, _RAW_PLUGINS_JS),
        ("# literal", {"sanitize": True}, _SANITIZED_PLUGINS_JS),
        (MarkdownVarChildRegressionState.some_text, {}, _SANITIZED_PLUGINS_JS),
        (f"# {MarkdownVarChildRegressionState.some_text}", {}, _SANITIZED_PLUGINS_JS),
        (
            MarkdownVarChildRegressionState.some_text,
            {"sanitize": False},
            _RAW_PLUGINS_JS,
        ),
        (
            MarkdownVarChildRegressionState.some_text,
            {"use_raw": False},
            "[rehypeKatex, rehypeUnwrapImages]",
        ),
        (
            MarkdownVarChildRegressionState.some_text,
            {"use_raw": Var(_js_expr="raw", _var_type=bool)},
            (
                f"[(raw ? rehypeRaw : () => undefined), (raw ? {_SANITIZE_JS} : () => undefined), "
                f"(raw ? {_COLLAPSE_PREFIX_JS} : () => undefined), rehypeKatex, rehypeUnwrapImages]"
            ),
        ),
    ],
)
def test_markdown_sanitize_rehype_plugins(source, kwargs: dict, expected: str):
    """Raw HTML is sanitized by default only when the source depends on state.

    Args:
        source: The markdown source.
        kwargs: The keyword arguments for rx.markdown.
        expected: The expected rehype plugins JS expression.
    """
    md = rx.markdown(source, **kwargs).children[0]
    assert isinstance(md, Markdown)
    assert str(md.rehype_plugins) == expected  # pyright: ignore [reportAttributeAccessIssue]


def test_markdown_sanitize_imports():
    """The sanitize plugins import rehype-sanitize and its default schema."""
    md = rx.markdown(MarkdownVarChildRegressionState.some_text).children[0]
    assert md._get_all_imports()["rehype-sanitize@6.0.0"] == [
        ImportVar(tag="rehypeSanitize", is_default=True),
        ImportVar(tag="defaultSchema"),
    ]
    assert (
        "rehype-sanitize@6.0.0" not in rx.markdown("x").children[0]._get_all_imports()
    )


def test_markdown_invalid_child():
    """An invalid child reaches the markdown component's own validation."""
    with pytest.raises(ValueError) as err:
        rx.markdown(object())
    assert str(err.value) == (
        "Markdown component must have exactly one child containing the markdown source."
    )


def _colored_heading(value: Var[str], color: str) -> Component:
    return rx.heading(value, color=color)


def _heading_closure(color: str) -> Callable:
    def heading(value: Var[str]) -> Component:
        return _colored_heading(value, color)

    return heading


def _heading_lambda(color: str) -> Callable:
    return lambda value: _colored_heading(value, color)


def _heading_partial(color: str) -> Callable:
    return functools.partial(_colored_heading, color=color)


def _heading_from_module(color: str) -> Callable:
    heading = _heading_closure(color)
    heading.__module__ = f"{color}_headings"
    return heading


def _heading_with_hook(color: str) -> Callable:
    def heading(value: Var[str]) -> Component:
        hook = VarData(hooks={f"const headingColor = {color!r};": None})
        return rx.heading(value, color=Var("headingColor", _var_data=hook))

    return heading


def _pre_closure(language_color: str) -> Callable:
    def pre(value: Var[str], language: Var[str] | None = None) -> Component:
        if language is None:
            return rx.el.pre(value)
        return rx.el.pre(language, value, color=language_color)

    return pre


class _HeadingFactory:
    """A callable object that also offers its heading as a method."""

    def __init__(self, color: str):
        self.color = color

    def __call__(self, value: Var[str]) -> Component:
        return _colored_heading(value, self.color)

    def heading(self, value: Var[str]) -> Component:
        return _colored_heading(value, self.color)


def _heading_method(color: str) -> Callable:
    return _HeadingFactory(color).heading


class _PlainPre(rx.el.Pre, MarkdownComponentMap):
    """A pre element that customizes nothing."""


class _CustomArgsPre(_PlainPre):
    """The same element, generated with other function arguments."""

    @classmethod
    def get_fn_args(cls) -> tuple[str, ...]:
        return ("node", "children", "id", "...props")


class _CustomCodePre(_PlainPre):
    """The same element, generated with extra code in the ``pre`` function."""

    @classmethod
    def get_component_map_custom_code(cls) -> Var:
        return Var("_language = _language.toUpperCase()")


def _plain_pre(value: Var[str], language: Var[str] | None = None) -> Component:
    return _PlainPre.create(value)


def _custom_args_pre(value: Var[str]) -> Component:
    return _CustomArgsPre.create(value)


def _custom_code_pre(value: Var[str], language: Var[str] | None = None) -> Component:
    return _CustomCodePre.create(value)


def _hook_without_language_pre(
    value: Var[str], language: Var[str] | None = None
) -> Component:
    if language is not None:
        return _PlainPre.create(value)
    hook = VarData(hooks={"const preColor = 'red';": None})
    return _PlainPre.create(value, color=Var("preColor", _var_data=hook))


def _component_map_names(*component_maps: dict[str, Callable]) -> list[str]:
    """Compile one page with a markdown per map and list the functions it declares.

    Args:
        *component_maps: The component map of each markdown on the page.

    Returns:
        The name of every component map function declared in the output.
    """
    root = Fragment.create(*[
        rx.markdown("# header", component_map=component_map)
        for component_map in component_maps
    ])
    return re.findall(r"function (ComponentMap_\w+)", _compile_page_output(root))


_HEADING_FACTORIES = [
    pytest.param("h1", _heading_closure, id="closure"),
    pytest.param("h1", _heading_lambda, id="lambda"),
    pytest.param("h1", _heading_partial, id="partial"),
    pytest.param("h1", _HeadingFactory, id="callable-object"),
    pytest.param("h1", _heading_method, id="bound-method"),
    pytest.param("h1", _heading_from_module, id="same-name-other-module"),
    pytest.param("h1", _heading_with_hook, id="hook"),
    pytest.param("pre", _pre_closure, id="code-block-language"),
]


@pytest.mark.parametrize(("tag", "factory"), _HEADING_FACTORIES)
def test_markdown_component_map_different_output(tag: str, factory: Callable):
    """Maps that generate different code never declare the same function twice.

    Args:
        tag: The markdown tag to map.
        factory: Makes a component function for a color.
    """
    names = _component_map_names({tag: factory("red")}, {tag: factory("blue")})
    assert len(names) == 2
    assert len(set(names)) == 2


@pytest.mark.parametrize(("tag", "factory"), _HEADING_FACTORIES)
def test_markdown_component_map_same_output(tag: str, factory: Callable):
    """Maps that generate the same code share one function.

    Args:
        tag: The markdown tag to map.
        factory: Makes a component function for a color.
    """
    names = _component_map_names({tag: factory("red")}, {tag: factory("red")})
    assert len(names) == 1


@pytest.mark.parametrize(
    ("tag", "component"),
    [
        pytest.param("h1", _custom_args_pre, id="function-arguments"),
        pytest.param("pre", _custom_code_pre, id="custom-code"),
        pytest.param("pre", _hook_without_language_pre, id="hook-without-language"),
    ],
)
def test_markdown_component_map_same_element(tag: str, component: Callable):
    """Functions that only differ around the element they render are told apart.

    Args:
        tag: The markdown tag to map.
        component: Renders the same element as ``_plain_pre`` for that tag.
    """
    names = _component_map_names({tag: _plain_pre}, {tag: component})
    assert len(names) == 2
    assert len(set(names)) == 2


def test_markdown_component_map_not_called_on_create():
    """A custom function may use names defined after the markdown is created."""
    calls = []

    def heading(value: Var[str]) -> Component:
        calls.append(value)
        return rx.heading(value)

    rx.markdown("# header", component_map={"h1": heading})
    assert calls == []


def test_markdown_component_map_code_generated_once():
    """The code generated to name the function is reused when it is written out."""
    calls = []

    def heading(value: Var[str]) -> Component:
        calls.append(value)
        return rx.heading(value)

    markdown = Markdown.create("# header", component_map={"h1": heading})
    markdown.render()
    calls.clear()
    markdown._get_custom_code()
    assert calls == []


@pytest.mark.parametrize("copy_markdown", [copy.copy, copy.deepcopy])
def test_markdown_component_map_replaced_on_copy(copy_markdown: Callable):
    """A copy writes out its own component map, not the one already rendered.

    Args:
        copy_markdown: Makes the copy.
    """
    red, blue = (
        Markdown.create("# header", component_map={"h1": _heading_closure(color)})
        for color in ("red", "blue")
    )
    red.render()
    copied = copy_markdown(red).set(component_map=vars(blue)["component_map"])
    assert copied._get_custom_code() == blue._get_custom_code()


def test_markdown_equal_after_render():
    """Rendering a markdown doesn't change what it is equal to."""
    component_map = {"h1": _heading_closure("red")}
    markdown = Markdown.create("# header", component_map=component_map)
    markdown.render()
    assert markdown == Markdown.create("# header", component_map=component_map)


def test_markdown_component_map_default_replaced(monkeypatch: pytest.MonkeyPatch):
    """Functions put in the default map are told apart like custom ones.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    markdowns = []
    for color in ("red", "blue"):
        monkeypatch.setitem(get_base_component_map(), "h1", _heading_lambda(color))
        markdowns.append(rx.markdown("# header"))
    output = _compile_page_output(Fragment.create(*markdowns))
    names = re.findall(r"function (ComponentMap_\w+)", output)
    assert len(names) == 2
    assert len(set(names)) == 2


def test_markdown_component_map_inherited_create():
    """Components passed directly are told apart though they share one ``create``."""
    names = _component_map_names({"h1": rx.el.h1}, {"h1": rx.el.h2})
    assert len(names) == 2
    assert len(set(names)) == 2


def test_markdown_component_map_default_is_not_rendered(
    monkeypatch: pytest.MonkeyPatch,
):
    """Default maps share one function, and naming it renders no component.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    assert len(_component_map_names({}, {})) == 1

    rendered = []
    monkeypatch.setattr(Component, "render", rendered.append)
    Markdown.create("# header")._get_component_map_name()  # pyright: ignore [reportAttributeAccessIssue]
    assert rendered == []


def test_markdown_component_map_name_is_stable_across_processes():
    """The function name depends only on the component map, not on the process."""
    script = """
import reflex as rx
def heading_closure(color):
    def heading(value):
        return rx.heading(value, color=color, class_name="title", id="top")
    return heading
for component_map in ({}, {"h1": heading_closure("red")}):
    print(rx.markdown("# header", component_map=component_map).children[0]._get_component_map_name())
"""
    outputs = [
        subprocess.run(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        for seed in ("0", "1")
    ]
    assert len(set(outputs[0])) == 2
    assert outputs[0] == outputs[1]
