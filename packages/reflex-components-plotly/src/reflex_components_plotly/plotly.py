"""Component for displaying a plotly graph."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Annotated, Any, TypedDict, TypeVar

from reflex_base.components.component import Component, NoSSRComponent, field
from reflex_base.event import EventHandler, no_args_event_spec
from reflex_base.utils import console
from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core.cond import color_mode_cond

if TYPE_CHECKING:
    from typing_extensions import deprecated

logger = logging.getLogger(__name__)

try:
    from plotly.graph_objs import Figure
    from plotly.graph_objs.layout import Template

except ImportError:
    logger.warning("Plotly is not installed. Please run `pip install plotly`.")
    if not TYPE_CHECKING:
        Figure = Any
        Template = Any


def _event_points_data_signature(e0: Var) -> tuple[Var[list[Point]]]:
    """For plotly events with event data containing a point array.

    Args:
        e0: The event data.

    Returns:
        The event data and the extracted points.
    """
    return (Var(_js_expr=f"extractPoints({e0}?.points)"),)


T = TypeVar("T")

ItemOrList = T | list[T]


class BBox(TypedDict):
    """Bounding box for a point in a plotly graph."""

    x0: float | int | None
    x1: float | int | None
    y0: float | int | None
    y1: float | int | None
    z0: float | int | None
    z1: float | int | None


class Point(TypedDict):
    """A point in a plotly graph."""

    x: float | int | None
    y: float | int | None
    z: float | int | None
    lat: float | int | None
    lon: float | int | None
    curveNumber: int | None
    pointNumber: int | None
    pointNumbers: list[int] | None
    pointIndex: int | None
    markerColor: ItemOrList[ItemOrList[float | int | str | None]] | None
    markerSize: ItemOrList[ItemOrList[float | int | None,]] | None
    bbox: BBox | None


_ID_PROP = "id"
_DIV_ID_PROP = "divId"


# Plotly.js 4 removed Mapbox. A figure with Mapbox traces or layout.mapbox keys
# gets a one-time warning, then a copy for Plotly with MapLibre trace types,
# subplot references and layout keys, in the figure and its animation frames.
# The user's figure is not changed. Remove with rx.plotly.mapbox in 1.0.
_MAPBOX_TO_MAP_JS = """
const _rxMapboxToMapName = (name) =>
    name.replace(/^((?:scatter|choropleth|density)?map)box(\\d*)$/, "$1$2");
const _rxRenamePlotlyMapbox = ({ data, layout, ...rest }) => ({
    ...rest,
    ...(data && {
        data: data.map((trace) => ({
            ...trace,
            ...(trace?.type && { type: _rxMapboxToMapName(trace.type) }),
            ...(trace?.subplot && { subplot: _rxMapboxToMapName(trace.subplot) }),
        })),
    }),
    ...(layout && {
        layout: Object.fromEntries(
            Object.entries(layout).map(([key, value]) => [_rxMapboxToMapName(key), value])
        ),
    }),
});
let _rxDidWarnPlotlyMapbox = false;
const _rxPlotlyMapboxToMap = (figure) => {
    if (!(
        figure?.data?.some((trace) => trace?.type?.endsWith("mapbox")) ||
        Object.keys(figure?.layout ?? {}).some((key) => /^mapbox\\d*$/.test(key))
    )) {
        return figure;
    }
    if (!_rxDidWarnPlotlyMapbox) {
        _rxDidWarnPlotlyMapbox = true;
        console.warn(
            "Plotly.js 4 removed Mapbox traces and layout.mapbox. Reflex renames them to " +
            "scattermap, choroplethmap, densitymap and layout.map until Reflex 1.0. " +
            "Use the MapLibre names in the figure instead."
        );
    }
    const renamed = _rxRenamePlotlyMapbox(figure);
    if (figure.frames) renamed.frames = figure.frames.map(_rxRenamePlotlyMapbox);
    return renamed;
};
"""


class Plotly(NoSSRComponent):
    """Display a plotly graph."""

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js@4.3.0"]

    tag = "Plot"

    is_default = True

    data: Var[Figure | None] = field(
        doc="The figure to display. This can be a plotly figure or a plotly data json."
    )

    layout: Var[dict] = field(doc="The layout of the graph.")

    template: Var[Template] = field(
        doc="The template for visual appearance of the graph."
    )

    config: Var[dict] = field(doc="The config of the graph.")

    locale: Var[str] = field(
        doc="The locale code used for Plotly formatting and modebar labels."
    )

    use_resize_handler: Var[bool] = field(
        default=LiteralVar.create(True),
        doc="If true, the graph will resize when the window is resized.",
    )

    on_after_plot: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired after the plot is redrawn."
    )

    on_animated: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired after the plot was animated."
    )

    on_animating_frame: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired while animating a single frame (does not currently pass data through)."
    )

    on_animation_interrupted: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when an animation is interrupted (to start a new animation for example)."
    )

    on_autosize: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when the plot is responsively sized."
    )

    on_before_hover: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired whenever mouse moves over a plot."
    )

    on_button_clicked: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when a plotly UI button is clicked."
    )

    on_click: Annotated[EventHandler, _event_points_data_signature] = field(
        doc="Fired when the plot is clicked."
    )

    on_deselect: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when a selection is cleared (via double click)."
    )

    on_double_click: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when the plot is double clicked."
    )

    on_hover: Annotated[EventHandler, _event_points_data_signature] = field(
        doc="Fired when a plot element is hovered over."
    )

    on_relayout: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired after the plot is laid out (zoom, pan, etc)."
    )

    on_relayouting: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired while the plot is being laid out."
    )

    on_restyle: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired after the plot style is changed."
    )

    on_redraw: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired after the plot is redrawn."
    )

    on_selected: Annotated[EventHandler, _event_points_data_signature] = field(
        doc="Fired after selecting plot elements."
    )

    on_selecting: Annotated[EventHandler, _event_points_data_signature] = field(
        doc="Fired while dragging a selection."
    )

    on_transitioning: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired while an animation is occurring."
    )

    on_transition_interrupted: Annotated[EventHandler, no_args_event_spec] = field(
        doc="Fired when a transition is stopped early."
    )

    on_unhover: Annotated[EventHandler, _event_points_data_signature] = field(
        doc="Fired when a hovered element is no longer hovered."
    )

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly component.

        Returns:
            The imports for the plotly component.
        """
        imports: ImportDict = {
            # For merging plotly data/layout/templates. Unversioned so it
            # collapses into the base dependency during package collection —
            # ``PackageJson.DEPENDENCIES`` owns the pin.
            "mergician": "mergician",
        }
        if self.locale is not None:
            # For locale dictionaries injected into plot config.locales.
            imports["plotly.js-locales@4.3.0"] = ImportVar(
                tag="plotlyLocales",
                is_default=True,
            )
        return imports

    def add_custom_code(self) -> list[str]:
        """Add custom codes for processing the plotly points data.

        Returns:
            Custom code snippets for the module level.
        """
        codes = [
            "const removeUndefined = (obj) => {Object.keys(obj).forEach(key => obj[key] === undefined && delete obj[key]); return obj}",
            """
const _rxNormalizePlotlyLayout = (layout) => {
    if (!layout || typeof layout !== "object" || typeof layout.title !== "string") {
        return layout;
    }

    return {...layout, title: {text: layout.title}};
}
""",
            """
const extractPoints = (points) => {
    if (!points) return [];
    return points.map(point => {
        const bbox = point.bbox ? removeUndefined({
            x0: point.bbox.x0,
            x1: point.bbox.x1,
            y0: point.bbox.y0,
            y1: point.bbox.y1,
            z0: point.bbox.y0,
            z1: point.bbox.y1,
        }) : undefined;
        return removeUndefined({
            x: point.x,
            y: point.y,
            z: point.z,
            lat: point.lat,
            lon: point.lon,
            curveNumber: point.curveNumber,
            pointNumber: point.pointNumber,
            pointNumbers: point.pointNumbers,
            pointIndex: point.pointIndex,
            markerColor: point['marker.color'],
            markerSize: point['marker.size'],
            bbox: bbox,
        })
    })
}
""",
            _MAPBOX_TO_MAP_JS,
        ]
        if self.locale is not None:
            codes.append("""
const _rxResolvePlotlyLocaleData = (plotlyLocales, locale) => {
    if (locale === undefined || locale === null) return null;
    const localeString = String(locale).trim();
    if (localeString === "") return null;

    const normalizedLocale = localeString.toLowerCase().replace(/_/g, "-");
    const localesObject = plotlyLocales?.default ?? plotlyLocales;
    if (!localesObject || typeof localesObject !== "object") return null;

    return (
        localesObject[normalizedLocale] ??
        localesObject[normalizedLocale.split("-")[0]] ??
        null
    );
}

const _rxGetPlotlyLocaleConfig = (config, locale, plotlyLocales) => {
    const localeData = _rxResolvePlotlyLocaleData(plotlyLocales, locale);
    if (!localeData) {
        if (locale === undefined || locale === null || String(locale).trim() === "") {
            return config;
        }
        return { ...config, locale: String(locale) };
    }

    const localeName = localeData?.name ?? String(locale);
    return {
        ...config,
        locale: localeName,
        locales: {
            ...(config?.locales ?? {}),
            [localeName]: localeData,
        },
    };
}
""")
        return codes

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the Plotly component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The Plotly component.
        """
        from plotly.graph_objs.layout import Template
        from plotly.io import templates

        responsive_template = color_mode_cond(
            light=LiteralVar.create(templates["plotly"]),
            dark=LiteralVar.create(templates["plotly_dark"]),
        )
        if isinstance(responsive_template, Var):
            # Mark the conditional Var as a Template to avoid type mismatch
            responsive_template = responsive_template.to(Template)
        props.setdefault("template", responsive_template)
        return super().create(*children, **props)

    def _exclude_props(self) -> set[str]:
        # These props are handled specially in the _render function
        return {"data", "layout", "template", "locale"}

    def _render(self):
        tag = super()._render()
        # react-plotly.js only forwards `divId` (plus style, className and ref) to
        # the container div it renders; the framework `id` prop would be dropped.
        element_id = tag.props.get(_ID_PROP)
        if element_id is not None:
            tag = tag.remove_props(_ID_PROP)
            tag = tag.set(props={**tag.props, _DIV_ID_PROP: element_id})
        figure = self.data.to(dict) if self.data is not None else Var.create({})
        merge_dicts = []  # Data will be merged and spread from these dict Vars
        if self.layout is not None:
            layout_dict = Var(
                _js_expr=f"{{layout: _rxNormalizePlotlyLayout({self.layout})}}"
            )
            merge_dicts.append(layout_dict)
        if self.template is not None:
            template_dict = LiteralVar.create({"layout": {"template": self.template}})
            merge_dicts.append(template_dict._without_data())
        if merge_dicts:
            figure_expr = f"{{ ...mergician({figure!s} ?? {{}}, ...{Var.create(merge_dicts)!s}) }}"
        else:
            figure_expr = str(figure)
        tag = tag.set(
            special_props=[
                *tag.special_props,
                Var(_js_expr=f"_rxPlotlyMapboxToMap({figure_expr})"),
            ]
        )
        if self.locale is not None:
            config = self.config if self.config is not None else LiteralVar.create({})
            tag = tag.set(
                props={
                    **tag.props,
                    "config": Var(
                        _js_expr=f"_rxGetPlotlyLocaleConfig({config!s},{self.locale!s},plotlyLocales)"
                    ),
                },
            )
        return tag


CREATE_PLOTLY_COMPONENT: ImportDict = {
    "react-plotly.js": [
        ImportVar(
            tag="createPlotlyComponent",
            is_default=True,
            package_path="/factory",
        ),
    ]
}


def dynamic_plotly_import(name: str, package: str) -> str:
    """Create a dynamic import for a plotly component.

    Args:
        name: The name of the component.
        package: The package path of the component.

    Returns:
        The dynamic import for the plotly component.
    """
    library_import = f"import('{package}')"
    mod_import = ".then((mod) => createPlotlyComponent(mod))"
    return f"""
const {name} = ClientSide(() =>
    {library_import}{mod_import}
, {json.dumps(name)})
"""


class PlotlyBasic(Plotly):
    """Display a basic plotly graph."""

    tag = "BasicPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-basic-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly basic component.

        Returns:
            The imports for the plotly basic component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly basic component.

        Returns:
            The dynamic imports for the plotly basic component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-basic-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyCartesian(Plotly):
    """Display a plotly cartesian graph."""

    tag = "CartesianPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-cartesian-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly cartesian component.

        Returns:
            The imports for the plotly cartesian component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly cartesian component.

        Returns:
            The dynamic imports for the plotly cartesian component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-cartesian-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyGeo(Plotly):
    """Display a plotly geo graph."""

    tag = "GeoPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-geo-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly geo component.

        Returns:
            The imports for the plotly geo component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly geo component.

        Returns:
            The dynamic imports for the plotly geo component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-geo-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyGl3d(Plotly):
    """Display a plotly 3d graph."""

    tag = "Gl3dPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-gl3d-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly 3d component.

        Returns:
            The imports for the plotly 3d component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly 3d component.

        Returns:
            The dynamic imports for the plotly 3d component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-gl3d-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyGl2d(Plotly):
    """Display a plotly 2d graph."""

    tag = "Gl2dPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-gl2d-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly 2d component.

        Returns:
            The imports for the plotly 2d component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly 2d component.

        Returns:
            The dynamic imports for the plotly 2d component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-gl2d-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyMap(Plotly):
    """Display a Plotly MapLibre graph without a Mapbox access token."""

    tag = "MapPlotlyPlot"

    lib_dependencies: list[str] = ["plotly.js-map-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add the factory import for the Plotly map component.

        Returns:
            The Plotly component factory import.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Load the MapLibre bundle on the client.

        Returns:
            The dynamic import for the Plotly map component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-map-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyMapbox(PlotlyMap):
    """Display a legacy Mapbox figure on the MapLibre bundle."""

    if TYPE_CHECKING:

        @classmethod
        @deprecated("Use rx.plotly.map with MapLibre traces and layout.map instead.")
        def create(cls, *children, **props) -> Component:
            """Create a deprecated Plotly Mapbox component.

            Args:
                *children: The children of the component.
                **props: The properties of the component.

            Returns:
                The Plotly Mapbox component.
            """
            ...

    else:

        @classmethod
        def create(cls, *children, **props) -> Component:
            """Create a legacy Mapbox map with a migration warning.

            Args:
                *children: The children of the component.
                **props: The properties of the component.

            Returns:
                The Plotly Mapbox component.
            """
            console.deprecate(
                feature_name="rx.plotly.mapbox",
                reason="Use rx.plotly.map with MapLibre traces and layout.map instead",
                deprecation_version="0.12.0",
                removal_version="1.0",
            )
            return super().create(*children, **props)


class PlotlyFinance(Plotly):
    """Display a plotly finance graph."""

    tag = "FinancePlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-finance-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly finance component.

        Returns:
            The imports for the plotly finance component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly finance component.

        Returns:
            The dynamic imports for the plotly finance component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-finance-dist-min")  # ty:ignore[invalid-argument-type]


class PlotlyStrict(Plotly):
    """Display a plotly strict graph."""

    tag = "StrictPlotlyPlot"

    library = "react-plotly.js@4.1.0"

    lib_dependencies: list[str] = ["plotly.js-strict-dist-min@4.3.0"]

    def add_imports(self) -> ImportDict:
        """Add imports for the plotly strict component.

        Returns:
            The imports for the plotly strict component.
        """
        return CREATE_PLOTLY_COMPONENT

    def _get_dynamic_imports(self) -> str:
        """Get the dynamic imports for the plotly strict component.

        Returns:
            The dynamic imports for the plotly strict component.
        """
        return dynamic_plotly_import(self.tag, "plotly.js-strict-dist-min")  # ty:ignore[invalid-argument-type]
