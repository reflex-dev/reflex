"""A pagination: links to the pages of a long list, and steps between them.

The parts are those of ``@ui-sdk/react/pagination``: UI SDK works out which
pages to show and where the gaps go, marks the current page with
``aria-current``, disables a step at its end and changes the page. A list
given no children renders UI SDK's range: a step back, the pages with an
ellipsis for each gap, and a step forward.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    Component,
    ComponentNamespace,
    LiteralComponentVar,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.base import Part
from reflex_components_ui.components._as_child import AsChildPart
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components._template import TemplatePart
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.pagination import (
    PAGINATION,
    PAGINATION_BUTTON,
    PAGINATION_ELLIPSIS,
    PAGINATION_ITEM,
    PAGINATION_LIST,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("pagination")

# How the stubs type a page or a count: any number, as JavaScript has one, and
# the NumberVar arithmetic on a Var of state gives.
_NUMBER_STUB = "Var[int | float] | NumberVar | int | float | None"
_NUMBER_STUB_IMPORTS = {"reflex_base.vars.number": ["NumberVar"]}

LiteralPaginationSize = Literal["1", "2", "3"]
LiteralPaginationVariant = Literal["solid", "soft", "surface", "outline"]

# The chevron of Radix Icons, pointing back, on its grid of fifteen units.
_CHEVRON = (
    "M8.84182 3.13514C9.04327 3.32401 9.05348 3.64042 8.86462 3.84188L5.43521 "
    "7.49991L8.86462 11.1579C9.05348 11.3594 9.04327 11.6758 8.84182 11.8647C8.64036 "
    "12.0535 8.32394 12.0433 8.13508 11.8419L4.38508 7.84188C4.20477 7.64955 4.20477 "
    "7.35027 4.38508 7.15794L8.13508 3.15794C8.32394 2.95648 8.64036 2.94628 8.84182 "
    "3.13514Z"
)

# The double arrow of Radix Icons, pointing back.
_DOUBLE = (
    "M6.85355 3.85355C7.04882 3.65829 7.04882 3.34171 6.85355 3.14645C6.65829 "
    "2.95118 6.34171 2.95118 6.14645 3.14645L2.14645 7.14645C1.95118 7.34171 1.95118 "
    "7.65829 2.14645 7.85355L6.14645 11.8536C6.34171 12.0488 6.65829 12.0488 6.85355 "
    "11.8536C7.04882 11.6583 7.04882 11.3417 6.85355 11.1464L3.20711 7.5L6.85355 "
    "3.85355ZM12.8536 3.85355C13.0488 3.65829 13.0488 3.34171 12.8536 3.14645C12.6583 "
    "2.95118 12.3417 2.95118 12.1464 3.14645L8.14645 7.14645C7.95118 7.34171 7.95118 "
    "7.65829 8.14645 7.85355L12.1464 11.8536C12.3417 12.0488 12.6583 12.0488 12.8536 "
    "11.8536C13.0488 11.6583 13.0488 11.3417 12.8536 11.1464L9.20711 7.5L12.8536 "
    "3.85355Z"
)


def _icon(path: str, forward: bool) -> Component:
    """Create the icon of a step, which is nothing to assistive technology.

    Args:
        path: The outline of the icon, pointing back.
        forward: Whether it points forward, mirrored.

    Returns:
        The icon.
    """
    attributes: dict[str, Any] = {"fillRule": "evenodd", "clipRule": "evenodd"}
    if forward:
        attributes["transform"] = "matrix(-1 0 0 1 15 0)"
    return Part.create(
        elements.svg.path(d=path, custom_attrs=attributes),
        part="icon",
        tag="svg",
        custom_attrs={
            "width": "15",
            "height": "15",
            "viewBox": "0 0 15 15",
            "fill": "currentcolor",
            "xmlns": "http://www.w3.org/2000/svg",
            "aria-hidden": True,
        },
    )


class PaginationRoot(SDKPart, elements.Nav):
    """The navigation between pages. Name it with aria_label."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "page",
            "page",
            "onPageChange",
            "on_page_change",
        ),
    )

    library = _LIBRARY

    tag = "Pagination"

    styles: ClassVar[ComponentStyles] = PAGINATION

    _sdk_names: ClassVar[dict[str, str]] = {"href": "getHref"}

    _pyi_overwrite_types: ClassVar[dict[str, str]] = {
        # The stub of the base class leaves its private members out.
        **SDKPart._pyi_overwrite_types,  # pyright: ignore[reportAttributeAccessIssue]
        **dict.fromkeys(
            (
                "page",
                "default_page",
                "page_count",
                "total",
                "page_size",
                "siblings",
                "boundaries",
            ),
            _NUMBER_STUB,
        ),
    }
    _pyi_imports: ClassVar[dict[str, list[str]]] = {
        # The stub of the base class leaves its private members out.
        **SDKPart._pyi_imports,  # pyright: ignore[reportAttributeAccessIssue]
        **_NUMBER_STUB_IMPORTS,
    }

    page: Var[int | float] = field(
        doc="The current page, from 1. Pass it with on_page_change to control the pagination."
    )

    default_page: Var[int | float] = field(
        doc="The page it starts on, when uncontrolled."
    )

    page_count: Var[int | float] = field(
        doc="How many pages there are. Or pass total and page_size."
    )

    total: Var[int | float] = field(
        doc="How many items there are, for the page count from page_size."
    )

    page_size: Var[int | float] = field(
        doc="How many items fit on a page, with total. 10 by default."
    )

    siblings: Var[int | float] = field(
        doc="How many pages show on each side of the current one."
    )

    boundaries: Var[int | float] = field(doc="How many pages always show at each end.")

    href: Var[str] = field(
        doc='The URL of a page, with "{page}" where its number goes, such as "/results?page={page}". With it the pages are links that navigate and work before JavaScript loads; without it they are buttons.'  # noqa: RUF027
    )

    disabled: Var[bool] = field(
        doc="Whether every page and step does nothing, like a step at its end."
    )

    size: Var[Responsive[LiteralPaginationSize]] = field(
        doc='The size of the pages: "1" - "3".'
    )

    variant: Var[LiteralPaginationVariant] = field(
        doc='How the current page is drawn: "soft", "solid", "outline" or "surface".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the current page."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the current page has a higher contrast color."
    )

    on_page_change: EventHandler[with_details(passthrough_event_spec(int))] = field(
        doc="Fired when the page changes, with the new page."
    )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the pagination, its URL template as UI SDK's function of a page.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if self.href is None:
            return tag
        href = LiteralVar.create(self.href)
        return tag.add_props(
            getHref=Var(
                f'((page) => ({href!s}).replaceAll("{{page}}", String(page)))',
                _var_data=href._get_all_var_data(),
            )
        )

    def _exclude_props(self) -> list[str]:
        """Keep the URL template off the props as it is given.

        Returns:
            The props read as styles, and ``href``, which renders as a function.
        """
        return [*super()._exclude_props(), "href"]


class PaginationList(TemplatePart):
    """The list of pages and steps. Given no children, it renders UI SDK's range."""

    library = _LIBRARY

    tag = "PaginationList"

    styles: ClassVar[ComponentStyles] = PAGINATION_LIST

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the list, of the given items or of the range UI SDK works out.

        Args:
            *children: The items, or none for the range of the pagination.
            **props: The properties of the list.

        Returns:
            The list.
        """
        part = super().create(*children, **props)
        if not children:
            # The step back, a page, a gap and the step forward: rendered with
            # the page, once the app's plugin and theme are known.
            item = Var("item", _var_type=int)
            part._template = Fragment.create(  # pyright: ignore[reportAttributeAccessIssue]
                PaginationItem.create(PaginationPrevious.create(), key="previous"),
                PaginationItem.create(PaginationLink.create(page=item), key=item),
                PaginationItem.create(PaginationEllipsis.create(), key=item),
                PaginationItem.create(PaginationNext.create(), key="next"),
            )
        return part

    def render(self) -> dict:
        """Render the list, with UI SDK's range as the function of its items.

        Returns:
            The dictionary for template of the component.
        """
        template: Component | None = self._template  # pyright: ignore[reportAttributeAccessIssue]
        if template is None:
            return super().render()
        # The four parts the list was created with, each an element.
        previous, link, gap, following = (
            LiteralComponentVar.create(part)  # pyright: ignore[reportArgumentType]
            for part in template.children
        )
        function = Var(
            f"(({{ items }}) => [{previous!s}, ...items.map((item) => "
            f'(typeof item === "number" ? {link!s} : {gap!s})), {following!s}])',
            _var_data=VarData.merge(
                *(part._get_all_var_data() for part in (previous, link, gap, following))
            ),
        )
        rendered = self._render().render([Bare.create(function).render()])
        self._replace_prop_names(rendered)
        return rendered


class PaginationItem(SDKPart):
    """An item of the list, around a page, a step or an ellipsis."""

    library = _LIBRARY

    tag = "PaginationItem"

    styles: ClassVar[ComponentStyles] = PAGINATION_ITEM


class PaginationLink(AsChildPart):
    """A page. It shows its number unless given children."""

    library = _LIBRARY

    tag = "PaginationLink"

    styles: ClassVar[ComponentStyles] = PAGINATION_BUTTON

    _pyi_overwrite_types: ClassVar[dict[str, str]] = {
        # The stub of the base class leaves its private members out.
        **AsChildPart._pyi_overwrite_types,  # pyright: ignore[reportAttributeAccessIssue]
        "page": _NUMBER_STUB,
    }
    _pyi_imports: ClassVar[dict[str, list[str]]] = {
        # The stub of the base class leaves its private members out.
        **AsChildPart._pyi_imports,  # pyright: ignore[reportAttributeAccessIssue]
        **_NUMBER_STUB_IMPORTS,
    }

    page: Var[int | float] = field(doc="The page the link goes to, from 1.")


class PaginationStep(AsChildPart):
    """A step to another page, with an icon and a name when given no children."""

    library = _LIBRARY

    styles: ClassVar[ComponentStyles] = PAGINATION_BUTTON

    # The icon of the step, whether it points forward, and its name.
    _icon: ClassVar[tuple[str, bool, str]] = (_CHEVRON, False, "")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the step, with its icon and its name when given no children.

        Args:
            *children: What the step shows.
            **props: The properties of the step.

        Returns:
            The step.
        """
        if not children:
            path, forward, name = cls._icon
            children = (_icon(path, forward),)
            props.setdefault("aria_label", name)
        return super().create(*children, **props)


class PaginationPrevious(PaginationStep):
    """The step to the previous page."""

    tag = "PaginationPrevious"

    _icon: ClassVar[tuple[str, bool, str]] = (_CHEVRON, False, "Previous page")


class PaginationNext(PaginationStep):
    """The step to the next page."""

    tag = "PaginationNext"

    _icon: ClassVar[tuple[str, bool, str]] = (_CHEVRON, True, "Next page")


class PaginationFirst(PaginationStep):
    """The step to the first page."""

    tag = "PaginationFirst"

    _icon: ClassVar[tuple[str, bool, str]] = (_DOUBLE, False, "First page")


class PaginationLast(PaginationStep):
    """The step to the last page."""

    tag = "PaginationLast"

    _icon: ClassVar[tuple[str, bool, str]] = (_DOUBLE, True, "Last page")


class PaginationEllipsis(SDKPart):
    """A gap in the range of pages. It shows "…" and is hidden from screen readers."""

    library = _LIBRARY

    tag = "PaginationEllipsis"

    styles: ClassVar[ComponentStyles] = PAGINATION_ELLIPSIS


class HighLevelPagination(PaginationRoot):
    """A pagination of UI SDK's range, in one call."""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the pagination and its list.

        Args:
            *children: The items of the list, or none for UI SDK's range.
            **props: The properties of the root, such as page_count and
                on_page_change, and aria_label, "Pagination" by default.

        Returns:
            The pagination.
        """
        props.setdefault("aria_label", "Pagination")
        return super().create(PaginationList.create(*children), **props)


class Pagination(ComponentNamespace):
    """Links to the pages of a long list, and steps between them."""

    root = staticmethod(PaginationRoot.create)
    list = staticmethod(PaginationList.create)
    item = staticmethod(PaginationItem.create)
    link = staticmethod(PaginationLink.create)
    previous = staticmethod(PaginationPrevious.create)
    next = staticmethod(PaginationNext.create)
    first = staticmethod(PaginationFirst.create)
    last = staticmethod(PaginationLast.create)
    ellipsis = staticmethod(PaginationEllipsis.create)

    __call__ = staticmethod(HighLevelPagination.create)


pagination = Pagination()
