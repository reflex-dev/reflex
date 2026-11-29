"""The app the harness drives, generated from the declarations.

A parity page shows every element of one component's matrix twice, the Radix
component beside the rx.ui one, each in a frame of a fixed size. A contract
page shows one component of one system and nothing else, so the keyboard meets
only what the contract declared.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

import reflex as rx
from ui_parity.components import CONTRACTS, MATRICES
from ui_parity.contract import Contract
from ui_parity.hydration import HydrationMarker
from ui_parity.matrix import Matrix
from ui_parity.systems import SYSTEMS, System

# The space between two frames and around the page, in CSS pixels. Whole
# pixels keep every frame on the pixel grid.
GAP = 8
# The space between a frame and its element, where an outline is drawn.
PADDING = 16


def parity_route(component: str) -> str:
    """Get the route of a component's parity page.

    Args:
        component: The name of the component.

    Returns:
        The route.
    """
    return f"/parity/{component}"


def contract_route(component: str, system: System) -> str:
    """Get the route of a component's contract page for one system.

    Args:
        component: The name of the component.
        system: The system the page renders the component of.

    Returns:
        The route.
    """
    return f"/contract/{component}/{system.slug}"


def stage_label(system: System, props_id: str) -> str:
    """Name a frame in the accessibility tree.

    Args:
        system: The system of the frame's element.
        props_id: The props id of the element.

    Returns:
        The accessible name of the frame.
    """
    return f"{system.role}:{props_id}"


def _stage(matrix: Matrix, system: System, props_id: str, props: Any) -> rx.Component:
    """Render one element of a matrix in its frame.

    Args:
        matrix: The matrix.
        system: The system to create the element from.
        props_id: The props id of the element.
        props: The props of the element.

    Returns:
        The frame.
    """
    width, height = matrix.stage
    return rx.el.div(
        matrix.create(system.namespace, props),
        # A group with a name splits the page's accessibility tree by frame.
        role="group",
        custom_attrs={
            "aria-label": stage_label(system, props_id),
            "data-parity-stage": props_id,
            "data-parity-system": system.role,
        },
        style={
            "width": f"{width}px",
            "height": f"{height}px",
            "padding": f"{PADDING}px",
            "box_sizing": "border-box",
            "overflow": "hidden",
            "position": "relative",
        },
    )


def parity_page(matrix: Matrix) -> rx.Component:
    """Render the parity page of a component.

    Args:
        matrix: The matrix of the component.

    Returns:
        The page: for each element, the reference frame then the candidate's.
    """
    return rx.el.main(
        *(
            _stage(matrix, system, props_id, props)
            for props_id, props in matrix.rendered().items()
            for system in SYSTEMS
        ),
        HydrationMarker.create(),
        style={
            "display": "grid",
            "grid_template_columns": f"repeat(auto-fill, {matrix.stage[0]}px)",
            "gap": f"{GAP}px",
            "padding": f"{GAP}px",
            # Room to scroll the last frame to the top of the viewport, where
            # what covers the viewport, such as a dialog, is read.
            "padding_bottom": "100vh",
        },
    )


def contract_page(contract: Contract, system: System) -> rx.Component:
    """Render the contract page of a component for one system.

    Args:
        contract: The contract of the component.
        system: The system to create the component from.

    Returns:
        The page.
    """
    return rx.el.main(
        contract.render(system.namespace),
        HydrationMarker.create(),
        custom_attrs={"data-contract-root": system.name},
        style={"padding": f"{PADDING}px"},
    )


def _index(routes: list[str]) -> rx.Component:
    """Render the list of every page, for a person browsing the app.

    Args:
        routes: The routes of the pages.

    Returns:
        The page.
    """
    return rx.el.main(
        rx.el.ul(*(rx.el.li(rx.el.a(route, href=route)) for route in routes)),
        style={"padding": f"{PADDING}px"},
    )


def create_app(components: Collection[str] | None = None) -> rx.App:
    """Build the app from the declared matrices and contracts.

    Args:
        components: The components whose pages it has: those a shard of a run
            checks (``ui_parity.shards``). Every one when ``None``.

    Returns:
        The app.
    """
    pages: dict[str, rx.Component] = {}
    for component, matrix in MATRICES.items():
        if components is None or component in components:
            pages[parity_route(component)] = parity_page(matrix)
    for component, contract in CONTRACTS.items():
        if components is None or component in components:
            for system in SYSTEMS:
                pages[contract_route(component, system)] = contract_page(
                    contract, system
                )
    app = rx.App()
    app.add_page(_index(list(pages)), route="/")
    for route, page in pages.items():
        app.add_page(page, route=route)
    return app
