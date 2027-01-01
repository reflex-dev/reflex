"""Markdown component."""

from __future__ import annotations

import textwrap
from collections.abc import Callable, Sequence
from functools import cached_property, lru_cache
from hashlib import md5
from types import SimpleNamespace
from typing import Any

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    MemoizationLeaf,
    field,
)
from reflex_base.components.tags.tag import CommonTag
from reflex_base.utils.imports import ImportDict, ImportTypes, ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.number import ternary_operation
from reflex_base.vars.sequence import LiteralArrayVar
from reflex_components_core.core.markdown_component_map import MarkdownComponentMap
from reflex_components_core.el.elements.typography import Div

# Special vars used in the component map.
_CHILDREN = Var(_js_expr="children", _var_type=str)
_PROPS = Var(_js_expr="props")
_PROPS_SPREAD = Var(_js_expr="...props")
_REST = Var(_js_expr="rest")
_REST_SPREAD = Var(_js_expr="...rest")
_MOCK_ARG = Var(_js_expr="", _var_type=str)
_LANGUAGE = Var(_js_expr="_language", _var_type=str)


class Plugin(SimpleNamespace):
    """Create new remark/rehype plugin or access pre-wrapped plugins."""

    @staticmethod
    def create(
        package: str,
        tag: str,
        additional_imports: dict[str, ImportTypes] | None = None,
        **import_var_kwargs,
    ) -> Var:
        """Create a plugin Var.

        Args:
            package: The package to import the plugin from.
            tag: The imported identifier.
            additional_imports: Additional imports to include in the VarData, such as CSS.
            **import_var_kwargs: Additional kwargs to pass to the ImportVar.

        Returns:
            The plugin Var.
        """
        import_var_kwargs.setdefault("is_default", True)
        return Var(
            _js_expr=tag,
            _var_data=VarData(
                imports={
                    package: ImportVar(
                        tag=tag,
                        **import_var_kwargs,
                    ),
                    **(additional_imports or {}),
                }
            ),
        )

    __call__ = create

    math = create("remark-math@6.0.0", "remarkMath")
    gfm = create("remark-gfm@4.0.1", "remarkGfm")
    unwrap_images = create("rehype-unwrap-images@1.0.0", "rehypeUnwrapImages")
    katex = create(
        "rehype-katex@7.0.1",
        "rehypeKatex",
        additional_imports={
            "": "katex/dist/katex.min.css",
        },
    )
    raw = create("rehype-raw@7.0.0", "rehypeRaw")
    sanitize = create("rehype-sanitize@6.0.0", "rehypeSanitize")
    _undefined = Var(_js_expr="() => undefined")


# Sanitize raw HTML with GitHub's schema, plus the classes remark-math puts on
# code for rehype-katex. rehype-sanitize prefixes every id against DOM
# clobbering, so the second plugin collapses the double prefix it gives the
# footnote ids remark-rehype already prefixed, which their links point to.
_SANITIZE_PLUGINS = (
    LiteralArrayVar.create([
        Plugin.sanitize,
        Var(
            _js_expr='{...defaultSchema, attributes: {...defaultSchema.attributes, code: [["className", /^language-./, "math-inline", "math-display"]]}}',
            _var_data=VarData(
                imports={"rehype-sanitize@6.0.0": ImportVar(tag="defaultSchema")}
            ),
        ),
    ]),
    Var(
        _js_expr='(() => (tree) => {const p = "user-content-"; const visit = (node) => {const id = node.properties?.id; if (typeof id === "string" && id.startsWith(p + p)) node.properties.id = id.slice(p.length); node.children?.forEach(visit);}; visit(tree);})'
    ),
)


def _h1(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h1", size="6", margin_y="0.5em")


def _h2(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h2", size="5", margin_y="0.5em")


def _h3(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h3", size="4", margin_y="0.5em")


def _h4(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h4", size="3", margin_y="0.5em")


def _h5(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h5", size="2", margin_y="0.5em")


def _h6(value: object):
    from reflex_components_radix.themes.typography.heading import Heading

    return Heading.create(value, as_="h6", size="1", margin_y="0.5em")


def _p(value: object):
    from reflex_components_radix.themes.typography.text import Text

    return Text.create(value, margin_y="1em")


def _ul(value: object):
    from reflex_components_radix.themes.layout.list import UnorderedList

    return UnorderedList.create(value, margin_y="1em")


def _ol(value: object):
    from reflex_components_radix.themes.layout.list import OrderedList

    return OrderedList.create(value, margin_y="1em")


def _li(value: object):
    from reflex_components_radix.themes.layout.list import ListItem

    return ListItem.create(value, margin_y="0.5em")


def _a(value: object):
    from reflex_components_radix.themes.typography.link import Link

    return Link.create(value)


def _code(value: object):
    from reflex_components_radix.themes.typography.code import Code

    return Code.create(value)


def _codeblock(value: object, **props):
    from reflex_components_code.code import CodeBlock

    return CodeBlock.create(value, margin_y="1em", wrap_long_lines=True, **props)


# Component Mapping
@lru_cache
def get_base_component_map() -> dict[str, Callable]:
    """Get the base component map.

    Returns:
        The base component map.
    """
    return {
        "h1": _h1,
        "h2": _h2,
        "h3": _h3,
        "h4": _h4,
        "h5": _h5,
        "h6": _h6,
        "p": _p,
        "ul": _ul,
        "ol": _ol,
        "li": _li,
        "a": _a,
        "code": _code,
        "pre": _codeblock,
    }


class Markdown(MemoizationLeaf):
    """A markdown component.

    ``react-markdown`` requires its ``children`` prop to be a string. Acting as
    a memoization snapshot boundary keeps any Var child inlined inside the
    snapshot body, instead of letting the auto-memoize plugin hoist a state
    read into a separate ``Bare_comp_<hash>`` React element child (which would
    render as a JSX element, not a string).
    """

    library = "react-markdown@10.1.0"

    tag = "ReactMarkdown"

    is_default = True

    component_map: dict[str, Any] = field(
        doc="The component map from a tag to a lambda that creates a component.",
        default_factory=dict,
        is_javascript_property=False,
    )

    component_map_hash: str = field(
        doc="The hash of the component map, empty if it has custom functions.",
        default="",
        is_javascript_property=False,
    )

    remark_plugins: Var[Sequence[Var | tuple[Var, Var]]] = field(
        doc="Remark plugins to use when rendering the content. Provide (plugin, options) if the plugin requires options."
    )

    rehype_plugins: Var[Sequence[Var | tuple[Var, Var]]] = field(
        doc="Rehype (HTML processor) plugins to use when rendering the content. Provide (plugin, options) if the plugin requires options."
    )

    @classmethod
    def create(
        cls,
        *children,
        **props,
    ) -> Component:
        """Create a markdown component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The markdown component.

        Raises:
            ValueError: If the children are not valid.
        """
        if len(children) != 1 or not isinstance(children[0], (str, Var)):
            msg = "Markdown component must have exactly one child containing the markdown source."
            raise ValueError(msg)

        # Update the base component map with the custom component map.
        component_map = {**get_base_component_map(), **props.pop("component_map", {})}

        # Get the markdown source.
        src = children[0]

        # Dedent the source.
        if isinstance(src, str):
            src = textwrap.dedent(src)

        # Create the component.
        return super().create(
            src,
            component_map=component_map,
            component_map_hash=cls._component_map_hash(component_map),
            **props,
        )

    def add_imports(self) -> ImportDict | list[ImportDict]:
        """Add imports for the markdown component.

        Returns:
            The imports for the markdown component.
        """
        return [
            *[
                component(_MOCK_ARG)._get_all_imports()
                for component in self.component_map.values()
            ],
            *(
                [codeblock_var_data.old_school_imports()]
                if (
                    codeblock_var_data
                    := self._get_codeblock_fn_var()._get_all_var_data()
                )
                is not None
                else []
            ),
        ]

    def _get_tag_map_fn_var(self, tag: str) -> Var:
        return self._get_map_fn_var_from_children(self.get_component(tag), tag)

    def format_component_map(self) -> dict[str, Var]:
        """Format the component map for rendering.

        Returns:
            The formatted component map.
        """
        components = {
            tag: self._get_tag_map_fn_var(tag)
            for tag in self.component_map
            if tag != "pre"
        }

        # Special handling for code blocks to extract the language.
        components["pre"] = self._get_codeblock_fn_var()

        return components

    def _get_codeblock_fn_var(self) -> Var:
        """Get the function variable for codeblock.

        This function creates a Var that represents a function to handle
        both code blocks in markdown.

        Returns:
            The Var for pre code.
        """
        # Get any custom code from the code block "pre" component.
        custom_code_list = self._get_map_fn_custom_code_from_children(
            self.get_component("pre")
        )
        var_data = VarData.merge(*[
            code._get_all_var_data()
            for code in custom_code_list
            if isinstance(code, Var)
        ])
        codeblock_custom_code = "\n".join(map(str, custom_code_list))

        # Format the code to handle code block with language extraction.
        formatted_code = f"""
const {{node: childNode, className, children: components, {_PROPS_SPREAD._js_expr}}} = {_REST._js_expr}.children.props;
const {_CHILDREN._js_expr} = String(Array.isArray(components) ? components.join('\\n') : components).replace(/\\n$/, '');
const match = (className || '').match(/language-(?<lang>.*)/);
let {_LANGUAGE!s} = match ? match[1] : '';
{codeblock_custom_code};
            return {self.format_component("pre", language=_LANGUAGE)};
        """.replace("\n", " ")

        return MarkdownComponentMap.create_map_fn_var(
            fn_body=Var(_js_expr=formatted_code),
            fn_args=["node", _REST_SPREAD._js_expr],
            explicit_return=True,
            var_data=var_data,
        )

    def get_component(self, tag: str, **props) -> Component:
        """Get the component for a tag and props.

        Args:
            tag: The tag of the component.
            **props: The props of the component.

        Returns:
            The component.

        Raises:
            ValueError: If the tag is invalid.
        """
        # Check the tag is valid.
        if tag not in self.component_map:
            msg = f"No markdown component found for tag: {tag}."
            raise ValueError(msg)

        # If the children are set as a prop, don't pass them as children.
        children = [_CHILDREN] if props.get("children") is None else []
        # Get the component.
        return self.component_map[tag](*children, **props).set(special_props=[_PROPS])

    def format_component(self, tag: str, **props) -> str:
        """Format a component for rendering in the component map.

        Args:
            tag: The tag of the component.
            **props: Extra props to pass to the component function.

        Returns:
            The formatted component.
        """
        return str(self.get_component(tag, **props)).replace("\n", "")

    def _get_map_fn_var_from_children(self, component: Component, tag: str) -> Var:
        """Create a function Var for the component map for the specified tag.

        Args:
            component: The component to check for custom code.
            tag: The tag of the component.

        Returns:
            The function Var for the component map.
        """
        formatted_component = Var(
            _js_expr=f"({self.format_component(tag)})", _var_type=str
        )
        if isinstance(component, MarkdownComponentMap):
            return component.create_map_fn_var(fn_body=formatted_component)

        # fallback to the default fn Var creation if the component is not a MarkdownComponentMap.
        return MarkdownComponentMap.create_map_fn_var(fn_body=formatted_component)

    def _get_map_fn_custom_code_from_children(
        self, component: BaseComponent
    ) -> list[str | Var]:
        """Recursively get markdown custom code from children components.

        Args:
            component: The component to check for custom code.

        Returns:
            A list of markdown custom code strings.
        """
        custom_code_list: list[str | Var] = []
        if isinstance(component, MarkdownComponentMap):
            custom_code_list.append(component.get_component_map_custom_code())

        if isinstance(component, Component):
            for child in component.children:
                custom_code_list.extend(
                    self._get_map_fn_custom_code_from_children(child)
                )

        return custom_code_list

    @staticmethod
    def _component_map_hash(component_map: dict) -> str:
        # Only this module's own functions are identified by their name. Others can
        # share one, so _get_component_map_name hashes their code once it's needed.
        if any(
            globals().get(getattr(component, "__qualname__", "")) is not component
            for component in component_map.values()
        ):
            return ""
        inp = str({
            tag: f"{component.__module__}.{component.__qualname__}"
            for tag, component in component_map.items()
        }).encode()
        return md5(inp).hexdigest()

    def _get_component_map_name(self) -> str:
        component_map_hash = (
            self.component_map_hash
            or md5(self._component_map_body.encode()).hexdigest()
        )
        return f"ComponentMap_{component_map_hash}"

    @cached_property
    def _component_map_body(self) -> str:
        """The body of the component map function.

        Cached so that naming the function doesn't generate its code twice.
        """
        hooks = {}
        from reflex_base.compiler.templates import _render_hooks

        for component_factory in self.component_map.values():
            comp = component_factory(_MOCK_ARG)
            hooks.update(comp._get_all_hooks())
        formatted_hooks = _render_hooks(hooks)
        return f"""
            {formatted_hooks}
            return (
                {LiteralVar.create(self.format_component_map())!s}
            )
        """

    def _clear_compile_caches(self) -> None:
        """Clear the cached function body along with the other compile caches."""
        super()._clear_compile_caches()
        vars(self).pop("_component_map_body", None)

    def __deepcopy__(self, memo: dict[int, Any]) -> BaseComponent:
        """Return a deep copy without the cached function body.

        Args:
            memo: The deepcopy memo mapping object ids to their copies.

        Returns:
            A deep-copied instance with compile-time caches dropped.
        """
        new = super().__deepcopy__(memo)
        new._clear_compile_caches()
        return new

    def _get_custom_code(self) -> str | None:
        return f"""
        function {self._get_component_map_name()} () {{{self._component_map_body}}}
        """

    def _render(self) -> CommonTag:
        return (
            super()
            ._render()
            .add_props(
                components=Var(_js_expr=f"{self._get_component_map_name()}()"),
            )
            .remove_props("componentMap", "componentMapHash")
        )


def _plugins_if(enabled: bool | Var[bool], *plugins: Var) -> list[Var]:
    """Get the plugins to use when a flag is enabled.

    Args:
        enabled: Whether to use the plugins, possibly decided at runtime.
        *plugins: The plugins.

    Returns:
        The plugins, each switched off at runtime when enabled is a false Var.
    """
    if isinstance(enabled, Var):
        return [
            ternary_operation(enabled, plugin, markdown.plugin._undefined)
            for plugin in plugins
        ]
    return list(plugins) if enabled else []


class MarkdownWrapper(Div):
    """A markdown component, with optional div-wrapping when style props are given."""

    @classmethod
    def create(
        cls,
        *children,
        use_math: bool | Var[bool] = True,
        use_gfm: bool | Var[bool] = True,
        use_unwrap_images: bool | Var[bool] = True,
        use_katex: bool | Var[bool] = True,
        use_raw: bool | Var[bool] = True,
        sanitize: bool | None = None,
        **props,
    ) -> Component:
        """Create a markdown component.

        Args:
            *children: The children of the component.
            use_math: Whether to use the remark-math plugin.
            use_gfm: Whether to use the GitHub Flavored Markdown plugin.
            use_unwrap_images: Whether to use the unwrap images plugin.
            use_katex: Whether to use the KaTeX plugin.
            use_raw: Whether to use the raw HTML plugin.
            sanitize: Whether to sanitize raw HTML with rehype-sanitize, removing
                scripts, event handlers, iframes and other markup that can run
                code. Defaults to sanitizing markdown that depends on state, which
                may hold user input; literal markdown written in the app is
                trusted. Has no effect when use_raw is False.
            **props: The properties of the component.

        Returns:
            The markdown component or div wrapping markdown component.

        Raises:
            ValueError: If the children are not valid.
        """
        if sanitize is None:
            sanitize = (
                len(children) == 1
                and isinstance(children[0], (str, Var))
                and not isinstance(Var.create(children[0]), LiteralVar)
            )
        remark_plugins = LiteralArrayVar.create([
            *_plugins_if(use_math, markdown.plugin.math),
            *_plugins_if(use_gfm, markdown.plugin.gfm),
        ])
        if (user_remark_plugins := props.pop("remark_plugins", None)) is not None:
            if not isinstance(user_remark_plugins, Var):
                user_remark_plugins = Var.create(user_remark_plugins)
            remark_plugins = remark_plugins + user_remark_plugins.to(list)

        # Raw HTML is parsed and sanitized before KaTeX adds its own markup.
        builtin_rehype_plugins = [
            *_plugins_if(
                use_raw,
                markdown.plugin.raw,
                *(_SANITIZE_PLUGINS if sanitize else ()),
            ),
            *_plugins_if(use_katex, markdown.plugin.katex),
            *_plugins_if(use_unwrap_images, markdown.plugin.unwrap_images),
        ]
        rehype_plugins = LiteralArrayVar.create(builtin_rehype_plugins)
        if (user_rehype_plugins := props.pop("rehype_plugins", None)) is not None:
            if not isinstance(user_rehype_plugins, Var):
                user_rehype_plugins = Var.create(user_rehype_plugins)
            rehype_plugins = rehype_plugins + user_rehype_plugins.to(list)

        return super().create(
            Markdown.create(
                *children,
                component_map=props.pop("component_map", {}),
                remark_plugins=remark_plugins.to(list[Var | tuple[Var, Var]]),
                rehype_plugins=rehype_plugins.to(list[Var | tuple[Var, Var]]),
            ),
            **props,
        )


class MarkdownNamespace(ComponentNamespace):
    """A namespace for markdown components."""

    __call__ = staticmethod(MarkdownWrapper.create)
    root = staticmethod(Markdown.create)
    plugin = Plugin()


markdown = MarkdownNamespace()
