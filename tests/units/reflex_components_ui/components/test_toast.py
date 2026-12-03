"""Tests for reflex_components_ui.components.toast."""

import math
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.components.app_wraps import collect_subtree_app_wraps
from reflex_base.components.component import BaseComponent, Component
from reflex_base.event import EventSpec
from reflex_base.plugins import CompileContext, CompilerHooks, PageContext
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.object import ObjectVar
from reflex_components_ui.components.toast import (
    AppToastRegion,
    DefaultToastRegion,
    ToastRegion,
    default_toast,
)
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from reflex.compiler import compiler
from reflex.compiler.plugins import default_page_plugins
from tests.units.reflex_components_ui.render import tree

TOAST = "@ui-sdk/react@0.1.0-beta.17/toast"

# The class names of the parts, as their style tables compile.
ITEM = "className:sx_20a7cf6cb0_c"
TITLE = "className:sx_07b55f3834_c"
DESCRIPTION = "className:sx_ff80b394f5_c"
REGION = "className:sx_45045d5393_c"
GRAY = 'className:sx_b0f709bfee_c + " " + reflexUIClasses_fe8edd03f8'


class ToastState(rx.State):
    """What the toasts call."""

    @rx.event
    def undo(self):
        """Undo what the toast says was done."""

    @rx.event
    def record(self, toast_id: str):
        """Note a toast.

        Args:
            toast_id: Its id.
        """

    @rx.event
    def closed(self, reason: str):
        """Hear why a toast closed.

        Args:
            reason: Why, as UI SDK says it.
        """


def _script(event: EventSpec) -> str:
    """Read the javascript an event runs.

    Args:
        event: An event of ``run_script``.

    Returns:
        The function it calls.
    """
    return str(event.args[0][1])


def _app_wraps(component: Component) -> list[tuple[int, BaseComponent]]:
    """Collect the app wraps the vars of a component ask for.

    Args:
        component: The component.

    Returns:
        Each wrap, with its priority.
    """
    return [
        wrap
        for var in component._get_vars()
        if (var_data := var._get_all_var_data()) is not None
        for wrap in var_data.app_wraps
    ]


def _placed(placement: Component) -> Component:
    """Find the region a placement wraps the app in.

    Args:
        placement: What ``rx.ui.toast.region`` returns.

    Returns:
        The region.
    """
    ((_, wrap),) = _app_wraps(placement)
    (region,) = wrap.children
    assert isinstance(region, Component)
    return region


def test_toast_region_wraps_the_app(ui_plugin: UIPlugin):
    """A placed region renders nothing where it is: it wraps every page, in a fragment.

    The pages are its siblings rather than its children, which UI SDK renders
    for each toast.
    """
    placement = rx.ui.toast.region(side="bottom")
    assert placement.render() == {"name": "Fragment", "props": [], "children": []}
    ((priority, wrap),) = _app_wraps(placement)
    assert (priority, type(wrap), [type(child) for child in wrap.children]) == (
        13,
        AppToastRegion,
        [ToastRegion],
    )
    assert AppToastRegion._app_wrap_yields_to is None


def test_toast_asks_for_the_region_of_the_app(ui_plugin: UIPlugin):
    """A toast wraps the app in a region of its own, which gives way to a placed one.

    It sits at the top end of the viewport: ``rx.toast`` shows its toasts at
    the bottom end.
    """
    button = rx.ui.button("Save", on_click=rx.ui.toast("Saved"))
    ((priority, wrap),) = [
        (priority, wrap)
        for priority, wrap in _app_wraps(button)
        if isinstance(wrap, AppToastRegion)
    ]
    (region,) = wrap.children
    assert isinstance(region, Component)
    assert (priority, type(wrap), wrap._app_wrap_yields_to) == (
        12,
        DefaultToastRegion,
        (13, "UISDKToastRegionWrap"),
    )
    # The region an app places without props, which renders the default toast:
    # its function of a toast is the one test_default_toast checks.
    default = _placed(rx.ui.toast.region()).render()
    assert region.render() == default
    assert region.render()["props"] == [
        'align:"end"',
        default["props"][1],
        REGION,
        'side:"top"',
    ]


def test_toast_region_renders_its_children_for_each_toast(ui_plugin: UIPlugin):
    """The region renders its children as UI SDK's function of a toast, with its props.

    Where the region is, ``side`` and ``align``, is said to UI SDK, which says
    it back on the element for the style table.
    """
    component = _placed(
        rx.ui.toast.region(
            rx.ui.toast.item(
                rx.ui.toast.title(),
                rx.ui.toast.description(),
                rx.ui.toast.action(dismiss=False, variant="soft"),
                rx.ui.toast.close("Dismiss"),
                color_scheme="ruby",
            ),
            side="top",
            align="start",
            max_visible=4,
            expanded=True,
            shortcut="alt+t",
            pending_announcement="Working",
            aria_label="Alerts",
            id="alerts",
        )
    )
    assert component.render() == {
        "name": "UISDKToastRegion",
        "props": [
            'align:"start"',
            '"aria-label":"Alerts"',
            (
                "children:((rx_tpl_toast) => ((jsx(Fragment, ({}), (jsx(UISDKToast, "
                '({className:sx_20a7cf6cb0_c + " " + reflexUIClasses_e201574881}), '
                "(jsx(UISDKToastTitle, ({className:sx_07b55f3834_c}))), "
                "(jsx(UISDKToastDescription, ({className:sx_ff80b394f5_c}))), "
                "(jsx(UISDKToastAction, ({className:sx_aa7ade5794_c,dismiss:false}))), "
                "(jsx(UISDKToastClose, ({className:sx_b0f709bfee_c + "
                '" " + reflexUIClasses_fe8edd03f8}), "Dismiss"))))))))'
            ),
            REGION,
            "expanded:true",
            'id:"alerts"',
            "maxVisible:4",
            'pendingAnnouncement:"Working"',
            "ref:ref_alerts",
            'shortcut:"alt+t"',
            'side:"top"',
        ],
        "children": [],
    }


def test_toast_region_takes_a_function_of_the_toast(ui_plugin: UIPlugin):
    """A function child is given the toast's data, for what UI SDK's parts do not show."""
    component = _placed(
        rx.ui.toast.region(
            lambda toast: rx.ui.toast.item(
                rx.ui.toast.title(toast.data.to(dict).name.to(str))
            )
        )
    )
    # Given no edge or place, it is at the top end.
    assert component.render() == {
        "name": "UISDKToastRegion",
        "props": [
            'align:"end"',
            (
                "children:((rx_tpl_toast) => ((jsx(UISDKToast, ({className:sx_20a7cf6cb0_c}), "
                "(jsx(UISDKToastTitle, ({className:sx_07b55f3834_c}), "
                'rx_tpl_toast?.["data"]?.["name"]))))))'
            ),
            REGION,
            'side:"top"',
        ],
        "children": [],
    }


def _icon(class_name: str, icon: str) -> tuple[str, list[str], list[Any]]:
    """The projection of the icon of a type of toast.

    Args:
        class_name: The expression of its class names.
        icon: The lucide icon it holds.

    Returns:
        The projection.
    """
    return (
        '"span"',
        ['"aria-hidden":true', f"className:{class_name}"],
        [(icon, ["size:16"], [])],
    )


def test_default_toast(ui_plugin: UIPlugin):
    """A toast the region is given nothing for shows its type, its text and its buttons.

    Each type has an icon in the accent of a callout of that type, which the
    toast shows by its ``data-type``. The cancel button and the cross are
    there when the toast asks for them.
    """
    projected = tree(default_toast(ObjectVar("rx_tpl_toast", _var_type=dict)).render())
    leaf = ('"span"', ["className:sx_32f6bd5200_c"], [])
    assert projected == (
        "UISDKToast",
        [ITEM],
        [
            _icon(
                'sx_5d7f0c5707_c + " " + reflexUIClasses_e970788578',
                "LucideCircleCheck",
            ),
            _icon(
                'sx_73b1448c96_c + " " + reflexUIClasses_01ac7ed29f', "LucideCircleX"
            ),
            _icon(
                'sx_23eaf73e0c_c + " " + reflexUIClasses_3f61389033',
                "LucideTriangleAlert",
            ),
            _icon('sx_95a58e6e88_c + " " + reflexUIClasses_4ecf3a242d', "LucideInfo"),
            (
                '"span"',
                ['"aria-hidden":true', "className:sx_e0c3f250ec_c"],
                [('"span"', ["className:sx_1c2105798c_c"], [leaf] * 8)],
            ),
            (
                '"div"',
                ["className:sx_f5cac7aa57_c"],
                [
                    ("UISDKToastTitle", [TITLE], []),
                    ("UISDKToastDescription", [DESCRIPTION], []),
                ],
            ),
            ("UISDKToastAction", ["className:sx_9a52552093_c"], []),
            (
                "Fragment",
                [],
                [
                    (
                        "cond",
                        'isTrue(rx_tpl_toast?.["cancel"])',
                        (
                            "Fragment",
                            [],
                            [
                                (
                                    "UISDKToastClose",
                                    [
                                        'action:rx_tpl_toast?.["cancel"]?.["onCancel"]',
                                        GRAY,
                                    ],
                                    ['rx_tpl_toast?.["cancel"]?.["label"]'],
                                )
                            ],
                        ),
                        ("Fragment", [], []),
                    )
                ],
            ),
            (
                "Fragment",
                [],
                [
                    (
                        "cond",
                        '!((rx_tpl_toast?.["dismissible"]?.valueOf?.() === false?.valueOf?.()))',
                        (
                            "Fragment",
                            [],
                            [
                                (
                                    "UISDKToastClose",
                                    [
                                        '"aria-label":"Close"',
                                        (
                                            "className:sx_7a81983bc8_c + "
                                            '" " + reflexUIClasses_fe8edd03f8'
                                        ),
                                    ],
                                    [("LucideX", ["size:15"], [])],
                                )
                            ],
                        ),
                        ("Fragment", [], []),
                    )
                ],
            ),
        ],
    )


def test_toast_styles_lay_out_the_stack(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The region sits at its edge, and each toast takes its place from UI SDK's measures."""
    region = _placed(rx.ui.toast.region(rx.ui.toast.item("x")))
    item = rx.ui.toast.item("x")
    (region_style,) = declared_styles(region)
    (item_style,) = declared_styles(item)
    assert (
        region_style["height"],
        region_style["--rx-toast-direction"],
        item_style["translate"],
        item_style["--rx-toast-y"],
        item_style["--rx-toast-success"],
        item_style["backgroundColor"],
    ) == (
        {
            "default": "var(--toast-front-height)",
            "[data-expanded]": (
                "calc(var(--toast-stack-height) + (var(--toast-count) - 1) * 12px)"
            ),
        },
        {"default": "-1", "[data-side='top']": "1"},
        "var(--toast-swipe-x, 0px) calc(var(--rx-toast-y) + var(--toast-swipe-y, 0px))",
        {
            "default": "calc(var(--toast-index) * 12px * var(--rx-toast-direction))",
            "[data-expanded]": (
                "calc(var(--rx-toast-direction) * (var(--toast-offset) + "
                "var(--toast-index) * 12px))"
            ),
            ":is([data-starting-style][data-front])": (
                "calc(var(--rx-toast-direction) * -100%)"
            ),
        },
        {"default": "none", "[data-type='success']": "flex"},
        "var(--color-panel-solid)",
    )


def test_toast_region_hands_the_toaster_to_events(ui_plugin: UIPlugin):
    """The region leaves UI SDK's ``toast`` where an event finds it, and imports its parts."""
    component = _placed(rx.ui.toast.region(rx.ui.toast.item(rx.ui.toast.title())))
    assert [str(hook) for hook in component._get_all_hooks()] == [
        'refs["__ui_sdk_toast"] = toast;'
    ]
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TOAST: [
            ImportVar(tag="toast"),
            ImportVar(tag="ToastRegion", alias="UISDKToastRegion"),
            ImportVar(tag="Toast", alias="UISDKToast"),
            ImportVar(tag="ToastTitle", alias="UISDKToastTitle"),
        ],
    }


def test_toast_events_call_ui_sdk(ui_plugin: UIPlugin):
    """Each event calls UI SDK's ``toast``, its handlers queued as Reflex events."""
    shown = rx.ui.toast(
        "Saved",
        description="Draft",
        type="default",
        duration=math.inf,
        id="saved",
        priority="assertive",
        dismissible=False,
        data={"user": "ann"},
        action={"label": "Undo", "on_action": ToastState.undo, "dismiss": True},
        cancel={"label": "Keep", "on_cancel": ToastState.undo},
        on_dismiss=ToastState.closed,
    )
    undo = (
        '() => {addEvents([ReflexEvent("reflex___state____state.tests___units___'
        'reflex_components_ui___components___test_toast____toast_state.undo", {})])}'
    )
    assert _script(shown) == (
        '(() => refs["__ui_sdk_toast"](({"title": "Saved", "description": "Draft", '
        '"type": "default", "duration": Infinity, "id": "saved", "priority": '
        '"assertive", "dismissible": false, "data": ({ ["user"] : "ann" }), '
        f'"action": ({{"label": "Undo", "dismiss": true, "onAction": {undo}}}), '
        f'"cancel": ({{"label": "Keep", "onCancel": {undo}}}), "onDismiss": '
        '(_details) => {addEvents([ReflexEvent("reflex___state____state.tests___'
        "units___reflex_components_ui___components___test_toast____toast_state."
        'closed", {reason:_details?.["reason"]})])}})))'
    )
    assert [
        _script(event)
        for event in (
            rx.ui.toast.success("Done"),
            rx.ui.toast.error("Failed", duration=1000),
            rx.ui.toast.info("Note"),
            rx.ui.toast.warning("Careful"),
            rx.ui.toast.loading("Saving"),
            rx.ui.toast.update("saved", "Saved", type="success"),
            rx.ui.toast.dismiss("saved"),
            rx.ui.toast.dismiss(),
        )
    ] == [
        '(() => refs["__ui_sdk_toast"].success(({"title": "Done"})))',
        '(() => refs["__ui_sdk_toast"].error(({"title": "Failed", "duration": 1000})))',
        '(() => refs["__ui_sdk_toast"].info(({"title": "Note"})))',
        '(() => refs["__ui_sdk_toast"].warning(({"title": "Careful"})))',
        '(() => refs["__ui_sdk_toast"].loading(({"title": "Saving"})))',
        (
            '(() => refs["__ui_sdk_toast"].update("saved", '
            '({"title": "Saved", "type": "success"})))'
        ),
        '(() => refs["__ui_sdk_toast"].dismiss("saved"))',
        '(() => refs["__ui_sdk_toast"].dismiss())',
    ]


def test_toast_close_without_children_is_a_cross(ui_plugin: UIPlugin):
    """A close button given nothing to show is a gray cross named Close."""
    assert rx.ui.toast.close().render() == {
        "name": "UISDKToastClose",
        "props": [
            '"aria-label":"Close"',
            'className:sx_7a81983bc8_c + " " + reflexUIClasses_fe8edd03f8',
        ],
        "children": [{"name": "LucideX", "props": ["size:15"], "children": []}],
    }


def test_toast_close_runs_its_handler_before_closing(ui_plugin: UIPlugin):
    """The handler of a close button is UI SDK's ``action``, which runs before the toast closes."""
    props = rx.ui.toast.close("Keep", on_action=ToastState.undo).render()["props"]
    assert props == [
        (
            'action:((...args) => (addEvents([(ReflexEvent("reflex___state____state.'
            "tests___units___reflex_components_ui___components___test_toast____"
            'toast_state.undo", ({  }), ({  })))], args, ({  }))))'
        ),
        GRAY,
    ]


def _root_wraps(page: Component) -> list[type]:
    """Compile the wraps a page asks for into the app's root, as the compiler does.

    Args:
        page: The page.

    Returns:
        The class of each wrap of the root, outermost first, below the app's
        own wraps.
    """
    app = rx.App(enable_state=False)
    wraps = compiler._resolve_app_wrap_components(app, collect_subtree_app_wraps(page))
    found = []
    node: BaseComponent = app._app_root(wraps)
    while isinstance(node, Component):
        found.append(type(node))
        node = node.children[-1] if node.children else None  # pyright: ignore[reportAssignmentType]
    return [
        kind
        for kind in found
        if kind is rx.Fragment or issubclass(kind, AppToastRegion)
    ]


def test_toast_region_keeps_its_place_beside_a_fragment_wrap(ui_plugin: UIPlugin):
    """Another app's Fragment wrap at the placed region's priority leaves the region a toast asks for.

    The region's wraps claim a key of their own, so nothing else stands in for them.
    """
    toast = rx.ui.button("Save", on_click=rx.ui.toast("Saved"))
    other = Var("", _var_data=VarData(app_wraps=[(13, rx.Fragment.create())]))
    assert _root_wraps(rx.el.div(toast, other)) == [rx.Fragment, DefaultToastRegion]


def _compile_pages(plugin: UIPlugin, *pages: Component) -> None:
    """Compile pages together, as an app's compile does, with the rx.ui plugin first.

    Args:
        plugin: The plugin of rx.ui.
        *pages: The pages, at the routes ``/0``, ``/1`` and so on.
    """
    hooks = CompilerHooks(plugins=default_page_plugins(plugins=[plugin]))
    compile_context = CompileContext(pages=[], hooks=hooks)
    with compile_context:
        for index, page in enumerate(pages):
            page_context = PageContext(
                name=str(index), route=f"/{index}", root_component=page
            )
            with page_context:
                hooks.compile_component(
                    page, page_context=page_context, compile_context=compile_context
                )


def test_toast_region_refuses_a_second_placement_on_a_page(ui_plugin: UIPlugin):
    """Two different placements on one page, such as both branches of a cond, are refused."""
    page = rx.el.div(
        rx.cond(
            ToastState.is_hydrated,
            rx.ui.toast.region(side="bottom"),
            rx.ui.toast.region(),
        )
    )
    with pytest.raises(StyleError) as error:
        _compile_pages(ui_plugin, page)
    assert str(error.value) == (
        "rx.ui.toast.region: the app has one region of toasts, and it is placed "
        "with other props or children on /0 than on /0. Place it once, or the "
        "same everywhere."
    )


def test_toast_region_refuses_another_placement_on_another_page(ui_plugin: UIPlugin):
    """A page that places the region otherwise than another page is refused; the same placement is not."""
    _compile_pages(
        ui_plugin, rx.el.div(rx.ui.toast.region()), rx.el.div(rx.ui.toast.region())
    )
    with pytest.raises(StyleError) as error:
        _compile_pages(
            ui_plugin,
            rx.el.div(rx.ui.toast.region()),
            rx.el.div(rx.ui.toast.region(max_visible=1)),
        )
    assert str(error.value) == (
        "rx.ui.toast.region: the app has one region of toasts, and it is placed "
        "with other props or children on /1 than on /0. Place it once, or the "
        "same everywhere."
    )


def test_toast_region_refuses_a_hook_that_reads_the_toast(ui_plugin: UIPlugin):
    """What a toast renders runs inside UI SDK's function: a hook there cannot read the toast.

    Its hooks would run once, in the region, where no toast is: so an
    on_mount handler given the toast's id is refused, as in a collection.
    """
    with pytest.raises(StyleError) as error:
        rx.ui.toast.region(
            lambda toast: rx.ui.toast.item(
                rx.ui.toast.title(),
                on_mount=ToastState.record(toast.id.to(str)),
            )
        )
    assert str(error.value) == (
        "rx.ui.toast.region: the element it renders for each toast runs a hook "
        "that reads the toast, such as an on_mount handler given it. UI SDK "
        "renders the element inside a function, where a hook cannot run: handle "
        "an event of an element of the toast instead, such as on_click."
    )
    # A handler of an event the toast fires reads it where it runs.
    rx.ui.toast.region(
        lambda toast: rx.ui.toast.item(
            rx.ui.toast.title(),
            on_click=ToastState.record(toast.id.to(str)),
        )
    )
