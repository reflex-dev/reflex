"""A html component."""

from reflex_base.components.component import field
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.function import FunctionStringVar

from reflex_components_core.el.elements.typography import Div

# DOMPurify needs a DOM, so prerendering a page at build time, which renders
# only the app's own default state, passes the HTML through. In the browser it
# is always sanitized; styles are dropped so the HTML can't restyle the page.
_SANITIZE_HTML = FunctionStringVar.create(
    '((html) => typeof window === "undefined" ? html : DOMPurify.sanitize(html, {FORBID_TAGS: ["style"], FORBID_ATTR: ["style"]}))',
    _var_data=VarData(
        imports={"dompurify@3.5.1": ImportVar(tag="DOMPurify", is_default=True)}
    ),
)


class Html(Div):
    """Render the html.

    Returns:
        The code to render the html component.
    """

    dangerouslySetInnerHTML: Var[dict[str, str]] = field(doc="The HTML to render.")  # noqa: N815

    @classmethod
    def create(cls, *children, sanitize: bool | None = None, **props):
        """Create a html component.

        Args:
            *children: The children of the component.
            sanitize: Whether to sanitize the HTML with DOMPurify in the browser,
                removing scripts, event handlers, styles and other markup that
                can run code or restyle the page. Defaults to sanitizing HTML that depends on state, which
                may hold user input; literal HTML written in the app is trusted.
            **props: The props to pass to the component.

        Returns:
            The html component.

        Raises:
            ValueError: If children are not provided or more than one child is provided.
        """
        # If children are not provided, throw an error.
        if len(children) != 1:
            msg = "Must provide children to the html component."
            raise ValueError(msg)
        content = Var.create(children[0])
        if sanitize is None:
            sanitize = not isinstance(content, LiteralVar)
        props["dangerouslySetInnerHTML"] = {
            "__html": _SANITIZE_HTML.call(content) if sanitize else content
        }

        # Apply the default classname
        given_class_name = props.pop("class_name", [])
        if isinstance(given_class_name, str):
            given_class_name = [given_class_name]
        props["class_name"] = ["rx-Html", *given_class_name]

        # Create the component.
        return super().create(**props)


html = Html.create
