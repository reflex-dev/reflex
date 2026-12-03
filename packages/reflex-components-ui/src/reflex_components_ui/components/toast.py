"""Toasts: short messages at an edge of the viewport, shown from an event handler.

The parts are those of ``@ui-sdk/react/toast``. UI SDK keeps the queue of
toasts, announces each one through live regions, times them out, pauses
them under the pointer, the focus or a hidden page, stacks and expands them,
dismisses one on a swipe or Escape, and moves the focus to the newest one
on F6. The region is placed once; ``rx.ui.toast("Saved")`` shows a toast in
it from any event handler.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.constants.base import Dirs
from reflex_base.event import EventHandler, EventSpec, no_args_event_spec, run_script
from reflex_base.utils import format
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.object import ObjectVar
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.cond import cond
from reflex_components_lucide.icon import Icon

from reflex_components_ui.base import Part, UIComponent
from reflex_components_ui.components._sdk import SDKPart, element, entry
from reflex_components_ui.components._template import argument, hook_reading
from reflex_components_ui.components.spinner import Spinner
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.toast import (
    TOAST,
    TOAST_ACTION,
    TOAST_CLOSE,
    TOAST_CLOSE_ICON,
    TOAST_DESCRIPTION,
    TOAST_ICON,
    TOAST_REGION,
    TOAST_TITLE,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("toast")

# The toast, as what the region renders for each one reads it: a name no other
# code of a page has, UI SDK's own `toast` function included.
_TOAST = argument("toast")

LiteralToastType = Literal["default", "success", "error", "info", "warning", "loading"]
LiteralToastSide = Literal["top", "bottom"]
LiteralToastAlign = Literal["start", "center", "end"]
LiteralToastPriority = Literal["polite", "assertive"]
LiteralToastButtonSize = Literal["1", "2", "3", "4"]
LiteralToastButtonVariant = Literal[
    "classic", "solid", "soft", "surface", "outline", "ghost"
]

# Where the region leaves UI SDK's `toast` for the events that show one: an
# event a backend handler returns runs where no module can import it.
_TOASTER = Var(
    _js_expr=f"refs[{json.dumps('__ui_sdk_toast')}]",
    _var_data=VarData(imports={f"$/{Dirs.REFS_PATH}": [ImportVar(tag="refs")]}),
)

# Where the app is wrapped in the region an app places, and below it in the
# one a toast asks for: both inside the theme of rx.ui, which is at 15.
PLACED_REGION_PRIORITY = 13
DEFAULT_REGION_PRIORITY = 12
# The tag of the region's app wraps: a key of their own, which no other wrap claims.
REGION_WRAP_TAG = "UISDKToastRegionWrap"

# The accent of the default toast of each type: the colors of a callout.
_TYPE_COLORS: dict[str, str] = {
    "success": "green",
    "error": "red",
    "warning": "amber",
    "info": "blue",
}

# The icon of each type, from lucide, as in a callout.
_TYPE_ICONS: dict[str, str] = {
    "success": "circle_check",
    "error": "circle_x",
    "warning": "triangle_alert",
    "info": "info",
}


class ToastPart(SDKPart):
    """A part of a toast."""

    library = _LIBRARY


class ToastRegion(ToastPart):
    """Shows the toasts: place it once, near the root of the page.

    It renders each toast with its children, which read the toast they are
    rendered for: ``rx.ui.toast.title()`` shows its title. A function
    child is given the toast's data, as ``toast.type`` or ``toast.data``.
    Without children it renders a toast with the icon of its type, its
    title, description, action and buttons.
    """

    _named_as: ClassVar[str | None] = "toast.region"

    tag = "ToastRegion"

    styles: ClassVar[ComponentStyles] = TOAST_REGION

    side: Var[LiteralToastSide] = field(
        doc='The edge of the viewport the region sits on: "top" or "bottom". Swiping a toast toward it dismisses it.'
    )

    align: Var[LiteralToastAlign] = field(
        doc='Where along that edge: "start", "center" or "end", which follow the writing direction.'
    )

    max_visible: Var[int] = field(
        doc="How many toasts show at once, three by default. Older ones wait, with their timers stopped."
    )

    expanded: Var[bool] = field(
        doc="Whether the stack is always expanded. Otherwise it expands while the pointer or focus is in it."
    )

    shortcut: Var[str | None] = field(
        doc='The key that moves focus into the region and back, "F6" by default, like "alt+t". None turns it off.'
    )

    pending_announcement: Var[str] = field(
        doc="What screen readers hear once a toast's button has been pending for a second, in the page's language."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the region, which renders its children for each toast.

        Args:
            *children: What each toast renders, or one function that takes
                the toast's data and returns it.
            **props: The properties of the region.

        Returns:
            The region.
        """
        region = super().create(**props)
        toast = ObjectVar(_TOAST, _var_type=dict[str, Any])
        if (
            len(children) == 1
            and callable(children[0])
            and not isinstance(children[0], BaseComponent)
        ):
            rendered = children[0](toast)
            template = (
                rendered if isinstance(rendered, Component) else Bare.create(rendered)
            )
        elif children:
            template = Fragment.create(*children)
        else:
            template = default_toast(toast)
        if hook_reading(template, (_TOAST,)) is not None:
            msg = (
                f"{cls._display_name()}: the element it renders for each toast "  # pyright: ignore[reportAttributeAccessIssue]
                "runs a hook that reads the toast, such as an on_mount handler "
                "given it. UI SDK renders the element inside a function, where "
                "a hook cannot run: handle an event of an element of the toast "
                "instead, such as on_click."
            )
            raise StyleError(msg)
        region._template = template  # pyright: ignore[reportAttributeAccessIssue]
        return region

    def _post_init(self, *args, **kwargs):
        """Initialize the region, which renders nothing until it is given what a toast renders.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        self._template: Component | None = None
        super()._post_init(*args, **kwargs)

    def add_hooks(self) -> list[str | Var]:
        """Leave UI SDK's ``toast`` where the events that show a toast find it.

        Returns:
            The hook.
        """
        return [
            Var(
                f"{_TOASTER!s} = toast;",
                _var_data=VarData.merge(
                    _TOASTER._get_all_var_data(),
                    VarData(imports={_LIBRARY: [ImportVar(tag="toast")]}),
                ),
            )
        ]

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, what each toast renders included.

        Returns:
            The components.
        """
        own = super()._get_components_in_props()
        return own if self._template is None else [*own, self._template]

    def _add_style_recursive(self, style: Any, theme: Component | None = None):
        """Add the styles of the app to the region, what each toast renders included.

        Args:
            style: A dict from component to styling.
            theme: The theme to apply.

        Returns:
            The region with the additional style.
        """
        result = super()._add_style_recursive(style, theme)
        if self._template is not None:
            self._template = self._template._add_style_recursive(style, theme)
        return result

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the region, what each toast renders included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._template is not None:
            yield from self._template._get_vars(include_children=True)
            yield Var("", _var_data=VarData(components=(self._template,)))

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the region, its children a function of the toast.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, at the top end of the viewport unless it is given an edge
            or a place: the bottom end is where ``rx.toast`` shows its toasts.
        """
        tag = super()._render(props)
        if self.side is None:
            tag = tag.add_props(side="top")
        # A variant of the style table, so not rendered by it.
        tag = tag.add_props(align="end" if self.align is None else self.align)
        if self._template is None:
            return tag
        return tag.add_props(
            children=Var(f"(({_TOAST}) => ({element(self._template)!s}))")
        )


class AppToastRegion(Fragment):
    """The region of the app's toasts, which wraps every page.

    UI SDK keeps one queue of toasts, so an app has one region, mounted
    above its pages: a toast shown from any page, or from a backend handler,
    shows on the page the browser is at.

    It is React's ``Fragment`` under a name of its own, which makes the key
    of its app wrap one no other wrap claims.
    """

    tag = REGION_WRAP_TAG

    @property
    def import_var(self) -> ImportVar:
        """Import React's ``Fragment`` under the name of the wrap.

        Returns:
            The import var.
        """
        return ImportVar(tag="Fragment", alias=self.tag)


class DefaultToastRegion(AppToastRegion):
    """The region a toast asks for, which gives way to one the app places."""

    _app_wrap_yields_to: ClassVar[tuple[int, str] | None] = (
        PLACED_REGION_PRIORITY,
        REGION_WRAP_TAG,
    )


@functools.cache
def _default_region() -> VarData:
    """Ask for the region of the app, as a toast does.

    Returns:
        The var data that wraps the app in the region, made once: the
        region needs the plugin of rx.ui, which an app configures first.
    """
    return VarData(
        app_wraps=[
            (DEFAULT_REGION_PRIORITY, DefaultToastRegion.create(ToastRegion.create()))
        ]
    )


class ToastRegionPlacement(Fragment):
    """Where a page places the region of the app's toasts: it renders nothing there."""

    def _post_init(self, *args, **kwargs):
        """Initialize the placement, which holds the region of the app.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        self._region: Component | None = None
        super()._post_init(*args, **kwargs)

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the placement: the one that wraps the app in the region.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._region is not None:
            yield Var(
                "",
                _var_data=VarData(app_wraps=[(PLACED_REGION_PRIORITY, self._region)]),
            )


class PlacedToastRegion(ToastRegion):
    """Places and configures the region of the app's toasts.

    UI SDK keeps one queue of toasts, so the app has one region, which wraps
    every page: it is given the props and children given here, wherever the
    page places it. A page that places none shows its toasts in a region at
    the top end of the viewport.
    """

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Place the region of the app's toasts.

        Args:
            *children: What each toast renders, or one function that takes
                the toast's data and returns it.
            **props: The properties of the region.

        Returns:
            The placement, which renders nothing where it is.
        """
        placement = ToastRegionPlacement.create()
        placement._region = AppToastRegion.create(  # pyright: ignore[reportAttributeAccessIssue]
            ToastRegion.create(*children, **props)
        )
        return placement


class ToastItem(ToastPart):
    """One toast. Swipe it toward the region's side, or press Escape on it, to dismiss it."""

    tag = "Toast"

    styles: ClassVar[ComponentStyles] = TOAST

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent of the toast, which colors its icon and its action."
    )


class ToastTitle(ToastPart):
    """The toast's title: the toast's own when it is given no children."""

    tag = "ToastTitle"

    styles: ClassVar[ComponentStyles] = TOAST_TITLE


class ToastDescription(ToastPart):
    """The toast's description: the toast's own when it is given no children."""

    tag = "ToastDescription"

    styles: ClassVar[ComponentStyles] = TOAST_DESCRIPTION


class ToastButton(ToastPart):
    """A button of a toast, drawn as an ``rx.ui.button``."""

    size: Var[LiteralToastButtonSize] = field(doc='Button size "1" - "4".')

    variant: Var[LiteralToastButtonVariant] = field(doc="The variant of the button.")

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override the color of the button."
    )

    high_contrast: Var[bool] = field(
        doc="Whether to render the button with higher contrast color against background."
    )

    radius: Var[LiteralRadius] = field(doc="Override the radius of the button.")


class ToastAction(ToastButton):
    """The toast's action, like Undo: its label when it has no children, a link when it has an href."""

    tag = "ToastAction"

    styles: ClassVar[ComponentStyles] = TOAST_ACTION

    dismiss: Var[bool] = field(doc="Whether pressing it dismisses the toast.")

    on_action: EventHandler[no_args_event_spec] = field(
        doc="Fired when it is pressed, instead of the toast's own action."
    )


class ToastClose(ToastButton):
    """Closes the toast, a cross when it has no children."""

    tag = "ToastClose"

    styles: ClassVar[ComponentStyles] = TOAST_CLOSE

    color_scheme: Var[LiteralAccentColor] = field(
        default=LiteralVar.create("gray"), doc="Override the color of the button."
    )

    _sdk_names: ClassVar[dict[str, str]] = {"onAction": "action"}

    on_action: EventHandler[no_args_event_spec] = field(
        doc="Fired when it is pressed, before the toast closes."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, a cross named Close when it is given no children.

        Args:
            *children: What the button shows.
            **props: The properties of the button.

        Returns:
            The button.
        """
        if children or cls is not ToastClose:
            return super().create(*children, **props)
        props.setdefault("aria_label", "Close")
        return ToastCloseIcon.create(Icon.create(tag="x", size=15), **props)


class ToastCloseIcon(ToastClose):
    """The cross that closes a toast, drawn as an ``rx.ui.icon_button``."""

    _named_as: ClassVar[str | None] = "toast.close"

    styles: ClassVar[ComponentStyles] = TOAST_CLOSE_ICON


class ToastIcon(UIComponent):
    """The icon of a type of toast, which a toast of that type shows."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = TOAST_ICON

    kind: Var[Literal["success", "error", "warning", "info", "loading"]] = field(
        doc="The type of toast that shows the icon."
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The color of the icon.")


def _type_icons() -> list[UIComponent]:
    """Create the icon of each type of toast, in the accent of a callout of that type.

    Returns:
        The icons: a toast shows the one of its type.
    """
    icons = [
        ToastIcon.create(
            Icon.create(tag=tag, size=16),
            kind=kind,
            color_scheme=_TYPE_COLORS[kind],
            custom_attrs={"aria-hidden": True},
        )
        for kind, tag in _TYPE_ICONS.items()
    ]
    icons.append(
        ToastIcon.create(
            Spinner.create(size="1"),
            kind="loading",
            custom_attrs={"aria-hidden": True},
        )
    )
    return icons


def default_toast(toast: ObjectVar) -> Component:
    """Create what a region renders for a toast it is given nothing for.

    The icon of its type, in the accent of a callout of that type, its title
    and description, its action, the button its ``cancel`` asks for and a
    cross when it can be dismissed.

    Args:
        toast: The data of the toast.

    Returns:
        The toast.
    """
    cancel = toast.cancel.to(dict)
    return ToastItem.create(
        *_type_icons(),
        Part.create(
            ToastTitle.create(), ToastDescription.create(), part="content", tag="div"
        ),
        ToastAction.create(),
        cond(
            cancel,
            ToastClose.create(
                cancel.label.to(str), custom_attrs={"action": cancel.onCancel}
            ),
        ),
        cond(toast.dismissible != False, ToastClose.create()),  # noqa: E712
    )


@dataclasses.dataclass
class ToastActionOptions:
    """The action of a toast, like Undo.

    Attributes:
        label: The button's text.
        on_action: The event handler it runs when pressed.
        href: A link the action follows instead.
        dismiss: Whether pressing it dismisses the toast.
    """

    label: str | Var[str]
    on_action: Any = None
    href: str | Var[str] | None = None
    dismiss: bool | None = None


@dataclasses.dataclass
class ToastCancelOptions:
    """The button that dismisses a toast, like Cancel.

    Attributes:
        label: The button's text.
        on_cancel: The event handler it runs when pressed, before the toast closes.
    """

    label: str | Var[str]
    on_cancel: Any = None


def _dismiss_spec(details: Var) -> list[Var]:
    """Hand an event handler why a toast closed.

    Args:
        details: What UI SDK says of the dismissal.

    Returns:
        Its reason: ``timeout``, ``close-press``, ``swipe``, ``escape-key``,
        ``action`` or ``imperative``.
    """
    return [details.to(dict).reason.to(str)]


def _js_object(entries: dict[str, Any]) -> Var:
    """Write a javascript object of the given values, leaving out the ones not given.

    Args:
        entries: Each key and its value, a Var or a python value.

    Returns:
        The object.
    """
    given = {key: value for key, value in entries.items() if value is not None}
    values = {
        key: value if isinstance(value, Var) else LiteralVar.create(value)
        for key, value in given.items()
    }
    return Var(
        "({"
        + ", ".join(f"{json.dumps(key)}: {value!s}" for key, value in values.items())
        + "})",
        _var_data=VarData.merge(
            *(value._get_all_var_data() for value in values.values())
        ),
    )


def _options(
    title: Any = None,
    *,
    description: Any = None,
    type: LiteralToastType | Var[str] | None = None,
    duration: float | Var[float] | None = None,
    id: str | Var[str] | None = None,
    priority: LiteralToastPriority | Var[str] | None = None,
    dismissible: bool | Var[bool] | None = None,
    action: ToastActionOptions | dict[str, Any] | None = None,
    cancel: ToastCancelOptions | dict[str, Any] | None = None,
    data: Any = None,
    on_dismiss: Any = None,
) -> Var:
    """Write the options of a toast as UI SDK takes them.

    Args:
        title: The main message.
        description: More detail, under the title.
        type: What it is about, which the toast shows on ``data-type``.
        duration: How long it shows, in milliseconds; ``math.inf`` keeps it until dismissed.
        id: Reuses a toast that is still showing, updating it.
        priority: How screen readers announce it: errors interrupt, others wait.
        dismissible: Whether the user can dismiss it, by a swipe, Escape or a close button.
        action: A button that does something, like Undo.
        cancel: A button that dismisses it, like Cancel.
        data: Anything else, for a region's own rendering.
        on_dismiss: The event handler run when it closes, with the reason.

    Returns:
        The object.
    """
    if isinstance(action, dict):
        action = ToastActionOptions(**action)
    if isinstance(cancel, dict):
        cancel = ToastCancelOptions(**cancel)
    if isinstance(duration, (int, float)) and math.isinf(duration):
        duration = Var("Infinity")
    return _js_object({
        "title": title,
        "description": description,
        "type": type,
        "duration": duration,
        "id": id,
        "priority": priority,
        "dismissible": dismissible,
        "data": data,
        "action": None
        if action is None
        else _js_object({
            "label": action.label,
            "href": action.href,
            "dismiss": action.dismiss,
            "onAction": None
            if action.on_action is None
            else format.format_queue_events(action.on_action),
        }),
        "cancel": None
        if cancel is None
        else _js_object({
            "label": cancel.label,
            "onCancel": None
            if cancel.on_cancel is None
            else format.format_queue_events(cancel.on_cancel),
        }),
        "onDismiss": None
        if on_dismiss is None
        else format.format_queue_events(on_dismiss, _dismiss_spec),
    })


def _call(method: str | None, *args: Var) -> EventSpec:
    """Call UI SDK's ``toast``, or one of its methods, as an event.

    Args:
        method: The method, or None for ``toast`` itself.
        *args: Its arguments.

    Returns:
        The event.
    """
    function = _TOASTER if method is None else f"{_TOASTER!s}.{method}"
    return run_script(
        Var(
            f"{function!s}({', '.join(str(arg) for arg in args)})",
            _var_data=VarData.merge(
                _TOASTER._get_all_var_data(),
                _default_region(),
                *(arg._get_all_var_data() for arg in args),
            ),
        )
    )


def show(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast in the region of the page.

    Args:
        title: The main message.
        **options: What else the toast has: ``description``, ``type``,
            ``duration``, ``id``, ``priority``, ``dismissible``, ``action``,
            ``cancel``, ``data`` and ``on_dismiss``.

    Returns:
        The event.
    """
    return _call(None, _options(title, **options))


def success(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast of the type success.

    Args:
        title: The main message.
        **options: What else the toast has, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("success", _options(title, **options))


def info(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast of the type info.

    Args:
        title: The main message.
        **options: What else the toast has, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("info", _options(title, **options))


def warning(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast of the type warning.

    Args:
        title: The main message.
        **options: What else the toast has, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("warning", _options(title, **options))


def error(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast of the type error.

    Args:
        title: The main message.
        **options: What else the toast has, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("error", _options(title, **options))


def loading(title: Any = None, **options: Any) -> EventSpec:
    """Show a toast of the type loading.

    Args:
        title: The main message.
        **options: What else the toast has, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("loading", _options(title, **options))


def update(id: str | Var[str], title: Any = None, **options: Any) -> EventSpec:
    """Update a toast that is still showing, such as a loading one when it is done.

    Args:
        id: The id the toast was shown with.
        title: Its new title.
        **options: What else changes, as ``rx.ui.toast`` takes it.

    Returns:
        The event.
    """
    return _call("update", LiteralVar.create(id), _options(title, **options))


def dismiss(id: str | Var[str] | None = None) -> EventSpec:
    """Dismiss a toast, or every one.

    Args:
        id: The id the toast was shown with, or None for every toast.

    Returns:
        The event.
    """
    return _call("dismiss", *(() if id is None else (LiteralVar.create(id),)))


class Toast(ComponentNamespace):
    """Toasts: short messages shown from an event handler, in a region placed once."""

    __call__ = staticmethod(show)
    success = staticmethod(success)
    info = staticmethod(info)
    warning = staticmethod(warning)
    error = staticmethod(error)
    loading = staticmethod(loading)
    update = staticmethod(update)
    dismiss = staticmethod(dismiss)
    root = region = staticmethod(PlacedToastRegion.create)
    item = staticmethod(ToastItem.create)
    title = staticmethod(ToastTitle.create)
    description = staticmethod(ToastDescription.create)
    action = staticmethod(ToastAction.create)
    close = staticmethod(ToastClose.create)


toast = Toast()
