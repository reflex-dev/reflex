import pytest
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var
from reflex_components_core.core.html import Html

from reflex.state import State

_DOMPURIFY_IMPORT = {
    "dompurify@3.5.1": [ImportVar(tag="DOMPurify", is_default=True)],
    "react": [ImportVar(tag="useCallback"), ImportVar(tag="useSyncExternalStore")],
}
_IN_BROWSER_HOOK = "const rx_html_in_browser = useSyncExternalStore(useCallback(() => () => {}, []), () => true, () => false);"


def _sanitized(html_js: str) -> str:
    """Get the JS expression that sanitizes HTML in the browser.

    Args:
        html_js: The JS expression of the HTML.

    Returns:
        The sanitizing JS expression.
    """
    return (
        "(((html) => rx_html_in_browser ? DOMPurify.sanitize(html, "
        f'{{FORBID_TAGS: ["style"], FORBID_ATTR: ["style"]}}) : "")({html_js}))'
    )


_STATE_CONTEXT_IMPORT = {
    "$/utils/context-registry": [ImportVar(tag="useStateContext")],
}


class HtmlState(State):
    """The app state."""

    myvar: str = "Blue"


def test_html_no_children():
    with pytest.raises(ValueError):
        _ = Html.create()


def test_html_many_children():
    with pytest.raises(ValueError):
        _ = Html.create("foo", "bar")


def test_html_create():
    """Literal HTML is written by the developer, so it is rendered as is."""
    html = Html.create("<p>Hello !</p>")
    assert str(html.dangerouslySetInnerHTML) == '({ ["__html"] : "<p>Hello !</p>" })'  # pyright: ignore [reportAttributeAccessIssue]
    assert (
        str(html)
        == 'jsx("div",{className:"rx-Html",dangerouslySetInnerHTML:({ ["__html"] : "<p>Hello !</p>" })},)'
    )
    assert html._get_all_imports() == {}
    assert html._get_all_hooks() == {}
    assert html._get_all_custom_code() == {}


def test_html_create_sanitize_literal():
    """Literal HTML is sanitized when explicitly requested."""
    html = Html.create("<p>Hello !</p>", sanitize=True)
    assert (
        str(html)
        == 'jsx("div",{className:"rx-Html",dangerouslySetInnerHTML:({ ["__html"] : '
        + _sanitized('"<p>Hello !</p>"')
        + " })},)"
    )
    assert html._get_all_imports() == _DOMPURIFY_IMPORT
    assert html._get_all_hooks() == {_IN_BROWSER_HOOK: None}
    assert html._get_all_custom_code() == {}


@pytest.mark.parametrize(
    ("sanitize", "expected_html", "expected_imports"),
    [
        (
            None,
            _sanitized(f'("<p>Hello "+{HtmlState.myvar!s}+"!</p>")'),
            {**_DOMPURIFY_IMPORT, **_STATE_CONTEXT_IMPORT},
        ),
        (
            True,
            _sanitized(f'("<p>Hello "+{HtmlState.myvar!s}+"!</p>")'),
            {**_DOMPURIFY_IMPORT, **_STATE_CONTEXT_IMPORT},
        ),
        (
            False,
            f'("<p>Hello "+{HtmlState.myvar!s}+"!</p>")',
            _STATE_CONTEXT_IMPORT,
        ),
    ],
)
def test_html_fstring_create(
    sanitize: bool | None, expected_html: str, expected_imports: dict
):
    """HTML that depends on state is sanitized unless explicitly opted out.

    Args:
        sanitize: The sanitize argument passed to create.
        expected_html: The expected JS expression of the rendered HTML.
        expected_imports: The expected imports of the component.
    """
    html = Html.create(f"<p>Hello {HtmlState.myvar}!</p>", sanitize=sanitize)
    assert (
        str(html)
        == f'jsx("div",{{className:"rx-Html",dangerouslySetInnerHTML:({{ ["__html"] : {expected_html} }})}},)'
    )
    assert html._get_all_imports() == expected_imports
    assert html._get_all_custom_code() == {}


def test_html_state_var_create():
    """A bare state var is sanitized by default."""
    html = Html.create(HtmlState.myvar)
    assert (
        str(html)
        == 'jsx("div",{className:"rx-Html",dangerouslySetInnerHTML:({ ["__html"] : '
        + _sanitized(str(HtmlState.myvar))
        + " })},)"
    )
    assert html._get_all_imports() == {**_DOMPURIFY_IMPORT, **_STATE_CONTEXT_IMPORT}


def test_html_class_name_var():
    """A Var is added to the default class name."""
    html = Html.create("<p>Hi</p>", class_name=Var(_js_expr="cls", _var_type=str))
    assert str(html.class_name) == '["rx-Html", cls].join(" ")'
