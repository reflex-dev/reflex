"""Table components."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from reflex_base.components.component import NoSSRComponent, field
from reflex_base.components.tags import CommonTag
from reflex_base.utils import types
from reflex_base.utils.imports import ImportDict
from reflex_base.utils.serializers import serialize
from reflex_base.vars.base import LiteralVar, Var, is_computed_var
from reflex_base.vars.number import ternary_operation
from reflex_base.vars.sequence import ArrayVar


class Gridjs(NoSSRComponent):
    """A component that wraps a nivo bar component."""

    library = "gridjs-react@6.1.1"

    lib_dependencies: list[str] = ["gridjs@6.2.0"]


# Colors from the Radix theme, so the table follows the app's appearance
# (light or dark) and gray scale. The fallbacks are the gridjs mermaid theme's
# own colors, used when the app has no Radix theme. Only colors are set, so
# mermaid keeps deciding which borders are drawn.
_BACKGROUND = "var(--color-panel-solid, #fff)"
_BORDER = "var(--gray-5, #e5e7eb)"
_CONTROL_BORDER = "var(--gray-7, #d2d6dc)"
_MUTED_TEXT = "var(--gray-11, #6b7280)"
_HOVER = "var(--gray-3, #f7f7f7)"

_THEME_STYLE = {
    # Sizing props such as height land on the wrapping div; scroll inside it
    # rather than spill over the content below.
    "overflow": "auto",
    "& .gridjs-container": {"color": "var(--gray-12, #000)"},
    "& .gridjs-wrapper": {"border_color": _BORDER},
    "& .gridjs-footer": {"background_color": _BACKGROUND, "border_color": _BORDER},
    "& input.gridjs-input": {
        "background_color": "var(--color-surface, #fff)",
        "border_color": _CONTROL_BORDER,
        "color": "var(--gray-12, #000)",
    },
    "& input.gridjs-input:focus": {"border_color": "var(--accent-8, #9bc2f7)"},
    "& .gridjs-pagination": {"color": "var(--gray-12, #3d4044)"},
    "& .gridjs-pagination .gridjs-pages button": {
        "background_color": _BACKGROUND,
        "border_color": _CONTROL_BORDER,
    },
    # mermaid redraws these borders in its own gray.
    "& .gridjs-pagination .gridjs-pages button:focus, "
    "& .gridjs-pagination .gridjs-pages button:last-child": {
        "border_color": _CONTROL_BORDER,
    },
    "& .gridjs-pagination .gridjs-pages button:hover": {
        "background_color": _HOVER,
        "color": "var(--gray-12, rgb(60, 66, 87))",
    },
    "& .gridjs-pagination .gridjs-pages button.gridjs-currentPage": {
        "background_color": _HOVER,
    },
    "& .gridjs-pagination .gridjs-pages button.gridjs-spread": {
        "background_color": _BACKGROUND,
    },
    "& .gridjs-pagination .gridjs-pages button:disabled, "
    "& .gridjs-pagination .gridjs-pages button:hover:disabled": {
        "background_color": _BACKGROUND,
        "color": _MUTED_TEXT,
    },
    "& table.gridjs-table, & .gridjs-tbody, & td.gridjs-td": {
        "background_color": _BACKGROUND,
    },
    "& td.gridjs-td": {"border_color": _BORDER},
    "& th.gridjs-th": {
        # A light gray tint over the panel color: a shade off the rows in light
        # and dark mode, and still solid under a fixed header.
        "background_color": "var(--color-panel-solid, #f9fafb)",
        "background_image": (
            "linear-gradient(var(--gray-a2, transparent), var(--gray-a2, transparent))"
        ),
        "border_color": _BORDER,
        "color": _MUTED_TEXT,
    },
    "& th.gridjs-th-fixed": {"box_shadow": f"0 1px 0 0 {_BORDER}"},
    # mermaid draws the whole outline of a fixed header in Firefox.
    "@supports (-moz-appearance: none)": {
        "& th.gridjs-th-fixed": {"box_shadow": f"0 0 0 1px {_BORDER}"},
    },
    "& th.gridjs-th-sort:hover, & th.gridjs-th-sort:focus": {
        "background_color": "var(--gray-5, #e5e7eb)",
    },
    "& .gridjs-tr-selected td": {"background_color": "var(--accent-3, #ebf5ff)"},
    "& .gridjs-loading-bar": {"background_color": _BACKGROUND},
    # The sort arrows are black images; turn them white on a dark theme.
    ".dark & button.gridjs-sort, .dark-theme & button.gridjs-sort": {
        "filter": "invert(1)",
    },
}


class DataTable(Gridjs):
    """A data table component."""

    tag = "Grid"

    alias = "DataTableGrid"

    data: Any = field(
        doc="The data to display. Either a list of lists or a pandas dataframe."
    )

    columns: Var[Sequence] = field(
        doc="The list of columns to display. Required if data is a list and should not be provided if the data field is a dataframe"
    )

    search: Var[bool] = field(doc="Enable a search bar.")

    sort: Var[bool] = field(doc="Enable sorting on columns.")

    resizable: Var[bool] = field(doc="Enable resizable columns.")

    pagination: Var[bool | dict] = field(doc="Enable pagination.")

    @classmethod
    def create(cls, *children, **props):
        """Create a datatable component.

        Args:
            *children: The children of the component.
            **props: The props to pass to the component.

        Returns:
            The datatable component.

        Raises:
            ValueError: If a pandas dataframe is passed in and columns are also provided.
        """
        data = props.get("data")
        columns = props.get("columns")

        # The annotation should be provided if data is a computed var. We need this to know how to
        # render pandas dataframes.
        if is_computed_var(data) and data._var_type == Any:
            msg = "Annotation of the computed var assigned to the data field should be provided."
            raise ValueError(msg)

        if (
            columns is not None
            and is_computed_var(columns)
            and columns._var_type == Any
        ):
            msg = "Annotation of the computed var assigned to the column field should be provided."
            raise ValueError(msg)

        # If data is a pandas dataframe and columns are provided throw an error.
        if (
            types.is_dataframe(type(data))
            or (isinstance(data, Var) and types.is_dataframe(data._var_type))
        ) and columns is not None:
            msg = "Cannot pass in both a pandas dataframe and columns to the data_table component."
            raise ValueError(msg)

        # If data is a list and columns are not provided, throw an error
        if (
            (isinstance(data, Var) and types.typehint_issubclass(data._var_type, list))
            or isinstance(data, list)
        ) and columns is None:
            msg = "column field should be specified when the data field is a list type"
            raise ValueError(msg)

        # Create the component.
        component = super().create(
            *children,
            **props,
        )
        if isinstance(columns := component.columns, ArrayVar):
            # Grid.js turns a string column into an id like "route" for
            # "Route" and reads rows by that id, so dict rows keyed by the
            # column name show blank cells. Give string columns their name as id.
            named_columns = columns.map(
                lambda col: ternary_operation(
                    col.js_type() == "string",
                    LiteralVar.create({"id": col, "name": col}),
                    col,
                )
            )
            # Columns that are missing at runtime are passed on as they are, so
            # Grid.js still takes them from the rows.
            component.columns = (
                named_columns
                if isinstance(columns, LiteralVar)
                else ternary_operation(columns.bool(), named_columns, columns)
            )
        return component

    def add_imports(self) -> ImportDict:
        """Add the imports for the datatable component.

        Returns:
            The import dict for the component.
        """
        return {"": "gridjs/dist/theme/mermaid.css", "@emotion/react": "jsx"}

    def add_style(self) -> dict[str, Any]:
        """Color the table from the app's theme.

        Returns:
            The theme colors for the table.
        """
        return _THEME_STYLE

    def _get_dynamic_imports(self) -> str:
        """Render the grid inside a div that takes the component's class name.

        gridjs-react passes every prop to Grid.js as config, so the class name
        that carries the component's style would be dropped. A dict class_name
        is Grid.js's own className option and reaches the grid as gridClassName.

        Returns:
            The dynamic import for the datatable component.
        """
        return (
            super()
            ._get_dynamic_imports()
            .replace(
                f"(mod) => mod.{self.tag}",
                "(mod) => ({ className, gridClassName, ...props }) => "
                f"jsx('div', {{ className }}, jsx(mod.{self.tag}, "
                "gridClassName === undefined ? props : "
                "{ ...props, className: gridClassName }))",
            )
        )

    def _render(self) -> CommonTag:
        if isinstance(self.data, Var) and types.is_dataframe(self.data._var_type):
            self.columns = self.data._replace(
                _js_expr=f"{self.data._js_expr}.columns",
                _var_type=list[Any],
            )
            self.data = self.data._replace(
                _js_expr=f"{self.data._js_expr}.data",
                _var_type=list[list[Any]],
            )
        if types.is_dataframe(type(self.data)):
            # If given a pandas df break up the data and columns
            data = serialize(self.data)
            if not isinstance(data, dict):
                msg = "Serialized dataframe should be a dict."
                raise ValueError(msg)
            self.columns = LiteralVar.create(data["columns"])
            self.data = LiteralVar.create(data["data"])

        # Render the table.
        tag = super()._render()
        if isinstance(self.class_name, Mapping):
            # Keep the dict away from the wrapping div; the grid gets it.
            tag = tag.remove_props("class_name").add_props(
                grid_class_name=self.class_name
            )
        return tag
