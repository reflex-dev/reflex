"""What an app needs to know to use each rx.ui component, read from the components.

The agent docs (``llms.txt`` and a page per component) and the API reference
of the human docs are both rendered from this: the registry of
``reflex_components_ui``, the fields of each part with their ``doc=``, the
payload of each event, where the attributes an app passes end up, and the
state attributes a part can be styled by.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import inspect
import re
import types
import typing
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, Literal

from reflex_base import breakpoints
from reflex_base.components.component import (
    DEFAULT_TRIGGERS_AND_DESC,
    Component,
    ComponentNamespace,
)
from reflex_base.config import get_config
from reflex_base.event import EventHandler, noop
from reflex_base.utils import lazy_loader
from reflex_base.vars.base import Var
from reflex_components_core.el.elements.base import BaseHTML

from reflex_components_ui._ui_sdk_parts import SDK_PARTS
from reflex_components_ui.base import SCOPED, UIComponent
from reflex_components_ui.components._sdk import PopupRootPart, SDKPart
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.themes import LiteralAccentColor

# The accent colors, which a label names rather than spells out.
ACCENT_COLORS: tuple[str, ...] = typing.get_args(LiteralAccentColor)

# What a probe passes for each attribute, to find the element it lands on.
_PROBES: dict[str, Callable[[], Any]] = {
    "aria_label": lambda: "rx-probe",
    "id": lambda: "rx-probe",
    "class_name": lambda: "rx-probe",
    "style": lambda: {"order": "7357"},
    "custom_attrs": lambda: {"data-probe": "1"},
    "on_click": noop,
}

# What a factory that needs more than its props is tried with, in order.
_PROBE_ARGUMENTS: tuple[Callable[[], tuple[Any, ...]], ...] = (
    lambda: (),
    lambda: (["one", "two"],),
    lambda: (Component.create(),),
)

# The global HTML attributes, which every element takes: listed by name only.
HTML_ATTRIBUTES: frozenset[str] = frozenset(BaseHTML.get_js_fields())

# The props a page lists apart from the others, as a note of their own.
_PLUMBING = frozenset({"as_child"})

_KEY = re.compile(r'^("(?:[^"\\]|\\.)*"|[\w$]+):')
_STATE_TOKEN = re.compile(r"\[(?:data|aria)-[^\]]+\]|(?<![\w:-]):[a-z][a-z-]*")

# The pseudo-classes that say the state of an element, which a style table
# may select: the others, such as `:first-child`, say where it is.
_STATE_PSEUDO_CLASSES = frozenset({
    ":active",
    ":any-link",
    ":autofill",
    ":checked",
    ":disabled",
    ":focus",
    ":focus-visible",
    ":focus-within",
    ":hover",
    ":indeterminate",
    ":invalid",
    ":open",
    ":placeholder-shown",
    ":popover-open",
    ":read-only",
    ":required",
    ":user-invalid",
})


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PropReference:
    """A prop of a part.

    Attributes:
        name: The keyword an app passes it by.
        type: Its type, as an app writes the value.
        description: What it does.
    """

    name: str
    type: str
    description: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class EventReference:
    """An event of a part.

    Attributes:
        name: The keyword an app passes its handler by.
        payload: The type of each argument the handler receives, in order.
        description: When it fires.
    """

    name: str
    payload: tuple[str, ...]
    description: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StateAttribute:
    """A state attribute UI SDK sets on a part, which a style can select.

    Attributes:
        name: The attribute, such as ``data-open``.
        values: The values it takes, empty when it is only present or absent.
        description: When it is set.
    """

    name: str
    values: tuple[str, ...]
    description: str


# What happens to an attribute passed to a factory.
LandingOutcome = Literal["reaches", "dropped", "refused"]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Landing:
    """Where an attribute an app passes to a factory ends up.

    Attributes:
        attributes: The attributes, such as ``("aria_label", "id")``.
        elements: Each element they land on, described, empty unless they
            reach the page.
        outcome: Whether they reach an element of the page, reach none and
            are dropped, or are refused with an error.
    """

    attributes: tuple[str, ...]
    elements: tuple[str, ...]
    outcome: LandingOutcome


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PartReference:
    """A factory of a component: the component itself, or one of its parts.

    Attributes:
        name: The name an app calls it by, such as ``rx.ui.select.trigger``.
        aliases: Other names of rx.ui that create it, such as ``rx.ui.list_item``.
        class_name: The class it creates.
        description: What it is.
        element: What it renders, described.
        renders_element: Whether it renders an element of its own.
        sdk_part: The part of UI SDK it renders, if any.
        slot: The ``data-slot`` of that part, if UI SDK names one.
        state_attributes: The state attributes UI SDK sets on it.
        styled_states: The conditions rx.ui's own styles select it by.
        props: Its props, the global HTML attributes and ``as_child`` aside.
        html_attributes: Whether it takes the global HTML attributes.
        as_child: Whether it takes ``as_child``.
        events: Its own events.
        dom_events: Whether it takes the DOM events, such as ``on_click``.
        parents: The parts it goes inside, when it must, by their public names.
        landings: Where the attributes an app passes end up, when probed.
    """

    name: str
    aliases: tuple[str, ...]
    class_name: str
    description: str
    element: str
    renders_element: bool
    sdk_part: str | None
    slot: str | None
    state_attributes: tuple[StateAttribute, ...]
    styled_states: tuple[str, ...]
    props: tuple[PropReference, ...]
    html_attributes: bool
    as_child: bool
    events: tuple[EventReference, ...]
    dom_events: bool
    parents: tuple[str, ...]
    landings: tuple[Landing, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ComponentReference:
    """A component of the rx.ui registry, with its parts.

    Attributes:
        name: Its name in ``rx.ui``, such as ``select``.
        aliases: Other names of the same component.
        description: What it is.
        parts: The component itself when it is called, then each part.
    """

    name: str
    aliases: tuple[str, ...]
    description: str
    parts: tuple[PartReference, ...]


def _summary(doc: str | None) -> str:
    """Take the first paragraph of a docstring, on one line.

    Args:
        doc: The docstring.

    Returns:
        The paragraph, or an empty string.
    """
    if not doc:
        return ""
    return " ".join(inspect.cleandoc(doc).split("\n\n")[0].split())


def _natural(value: Any) -> tuple[Any, ...]:
    """Order the values of a literal: numbers, and digits in text, by their size.

    Args:
        value: A value of a literal, such as ``"10"`` or ``"small"``.

    Returns:
        The key that sorts ``"2"`` before ``"10"``, and text without case.
    """
    text = str(value)
    return tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
        for part in re.split(r"(\d+)", text)
        if part
    )


def _either(labels: Iterable[str]) -> str:
    """Join the labels of the members of a union, in an order of their own.

    Python caches a union by its members, so ``int | float`` is
    ``float | int`` wherever the other was made first: the order is sorted,
    not the order of the source.

    Args:
        labels: The label of each member.

    Returns:
        The labels, each once, sorted without case and joined by ``|``.
    """
    return " | ".join(sorted(set(labels), key=str.casefold))


def type_label(annotation: Any) -> str:
    """Write a type the way an app writes the values it takes.

    Args:
        annotation: The type, such as ``Var[Responsive[Literal["1", "2"]]]``.

    Returns:
        The label, such as ``Responsive["1" | "2"]``. The accent colors
        are ``AccentColor``.
    """
    if isinstance(annotation, typing.TypeVar):
        # A payload whose type follows the value given, labelled by its bound.
        if annotation.__bound__ is not None:
            return type_label(annotation.__bound__)
        return _either(map(type_label, annotation.__constraints__)) or "Any"
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is typing.Annotated or origin is Var:
        return type_label(args[0])
    if origin is Literal:
        if args == ACCENT_COLORS:
            return "AccentColor"
        # Sorted for the reason a union is: Python caches a literal by its
        # values, whatever their order.
        return " | ".join(
            f'"{arg}"' if isinstance(arg, str) else repr(arg)
            for arg in sorted(args, key=_natural)
        )
    if origin in (typing.Union, types.UnionType):
        options = [arg for arg in args if arg is not type(None)]
        per_breakpoint = [
            arg for arg in options if typing.get_origin(arg) is breakpoints.Breakpoints
        ]
        label = _either(type_label(arg) for arg in options if arg not in per_breakpoint)
        return f"Responsive[{label}]" if per_breakpoint else label
    if origin is not None:
        name = getattr(origin, "__name__", str(origin))
        return f"{name}[{', '.join(type_label(arg) for arg in args)}]"
    if annotation is type(None):
        return "None"
    if annotation is Any:
        return "Any"
    if isinstance(annotation, type):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _payload(spec: Any) -> tuple[str, ...]:
    """Read the arguments a handler of an event receives.

    Args:
        spec: The spec of the event, or several, the first being the default.

    Returns:
        The type of each argument.
    """
    if isinstance(spec, Sequence):
        spec = spec[0]
    returned = typing.get_type_hints(spec).get("return")
    if returned is None:
        return ()
    return tuple(
        type_label(arg) for arg in typing.get_args(returned) if arg is not Ellipsis
    )


def _states(styles: Any, found: dict[str, None]) -> None:
    """Collect the conditions a style table selects an element by.

    Args:
        styles: The style table, or any value inside it.
        found: The conditions found so far, in order.
    """
    if isinstance(styles, Mapping):
        for key, value in styles.items():
            if isinstance(key, str):
                if key.startswith("_") and f":{key[1:]}" in _STATE_PSEUDO_CLASSES:
                    found.setdefault(f":{key[1:]}")
                elif key[:1] in ":[":
                    for token in _STATE_TOKEN.findall(key):
                        if token[0] == "[" or token in _STATE_PSEUDO_CLASSES:
                            found.setdefault(token)
            _states(value, found)
    elif isinstance(styles, (list, tuple)):
        for value in styles:
            _states(value, found)


def _describe_sdk(cls: type[SDKPart]) -> tuple[str, bool, str | None]:
    """Describe what a part of UI SDK renders.

    Args:
        cls: The part.

    Returns:
        The description, whether it renders an element, and its data-slot.
    """
    if issubclass(cls, PopupRootPart):
        return (
            f"no element: UI SDK's `{cls.tag}` holds the state of its parts",
            False,
            None,
        )
    slot = SDK_PARTS.get(str(cls.tag), (None, ()))[0]
    where = f' `[data-slot="{slot}"]`' if slot else ""
    return f"UI SDK's `{cls.tag}`{where}", True, slot


@functools.cache
def _sdk_classes() -> dict[str, type[SDKPart]]:
    """Find every part of UI SDK by the name it is imported under.

    Returns:
        The class of each alias, such as ``UISDKSelect``.
    """
    found: dict[str, type[SDKPart]] = {}
    pending: list[type] = [SDKPart]
    while pending:
        cls = pending.pop()
        pending.extend(cls.__subclasses__())
        if cls.__dict__.get("tag"):
            found.setdefault(f"UISDK{cls.tag}", cls)
    return found


def _describe_node(name: str, props: Sequence[str]) -> tuple[str, bool]:
    """Describe a rendered node.

    Args:
        name: The name it is rendered under, such as ``"div"`` or ``UISDKSelect``.
        props: Its rendered props.

    Returns:
        The description, and whether it is an element of the page.
    """
    if name == SCOPED:
        for prop in props:
            if prop.startswith("rxAs:"):
                name = prop.removeprefix("rxAs:")
    sdk = _sdk_classes().get(name)
    if sdk is not None:
        description, element, _ = _describe_sdk(sdk)
        return description, element
    if name == "Fragment":
        return "no element of its own: what it holds renders", False
    if name.startswith('"'):
        return f"`<{name.strip(chr(34))}>`", True
    return f"`{name}`", True


def _nodes(rendered: Any) -> Iterator[dict[str, Any]]:
    """Walk the nodes of a render, depth first.

    Args:
        rendered: The render of a component.

    Yields:
        Each node that is an element or a component.
    """
    if not isinstance(rendered, dict):
        return
    if "name" in rendered:
        yield rendered
    for key in ("children", "true_value", "false_value"):
        value = rendered.get(key)
        if isinstance(value, list):
            for child in value:
                yield from _nodes(child)
        elif isinstance(value, dict):
            yield from _nodes(value)


def _prop_keys(props: Sequence[str]) -> dict[str, str]:
    """Read the rendered props of a node by name.

    Args:
        props: The props, as ``name:value``.

    Returns:
        The value of each prop.
    """
    keyed = {}
    for prop in props:
        match = _KEY.match(prop)
        if match is not None:
            keyed[match[1].strip('"')] = prop[match.end() :]
    return keyed


@contextlib.contextmanager
def _configured() -> Iterator[None]:
    """Configure the plugin while components render, as an app's rxconfig.py does.

    Yields:
        Nothing.
    """
    config = get_config()
    plugins = config.plugins
    if not any(isinstance(plugin, UIPlugin) for plugin in plugins):
        config.plugins = [*plugins, UIPlugin()]
    try:
        yield
    finally:
        config.plugins = plugins


def _create(factory: Callable[..., Component], **props: Any) -> Component | None:
    """Create a component the way the probes need it, whatever it requires.

    Args:
        factory: The factory.
        **props: The props to create it with.

    Returns:
        The component, or None when no way of calling it works.
    """
    for arguments in _PROBE_ARGUMENTS:
        try:
            return factory(*arguments(), **props)
        except Exception:
            continue
    return None


def _rendered(component: Component) -> list[dict[str, Any]] | None:
    """Render a component a probe created, as the nodes of the page.

    Args:
        component: The component.

    Returns:
        Its nodes, or None when it renders only inside the component it is a
        part of.
    """
    try:
        return list(_nodes(component.render()))
    except Exception:
        return None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class _Probed:
    """What a factory creates, found by calling it.

    Attributes:
        created: The class of the component it returns.
        element: What that component renders, described.
        renders_element: Whether that is an element of the page.
        landings: Where the probed attributes end up.
    """

    created: type[Component]
    element: str
    renders_element: bool
    landings: tuple[Landing, ...]


def _probe(factory: Callable[..., Component]) -> _Probed | None:
    """Call a factory, and find where each probed attribute ends up.

    Each attribute is passed alone, and the nodes whose props then differ
    from those of the component created without it are where it went.

    Args:
        factory: The factory.

    Returns:
        What it creates, or None when it cannot be called with props alone,
        a list of items, or one child.
    """
    with _configured():
        base = _create(factory)
        baseline = None if base is None else _rendered(base)
        if base is None or baseline is None:
            return None
        by_elements: dict[tuple[tuple[str, ...], LandingOutcome], list[str]] = {}
        for attribute, value in _PROBES.items():
            probed = _create(factory, **{attribute: value()})
            if probed is None:
                by_elements.setdefault(((), "refused"), []).append(attribute)
                continue
            nodes = _rendered(probed)
            if nodes is None:
                # A prop that only fails to render says nothing of where it goes.
                continue
            changed: dict[str, bool] = {}
            if len(nodes) == len(baseline):
                for before, after in zip(baseline, nodes, strict=True):
                    if _prop_keys(before.get("props", ())) != _prop_keys(
                        after.get("props", ())
                    ):
                        description, element = _describe_node(
                            after["name"], after.get("props", ())
                        )
                        changed.setdefault(description, element)
            if any(changed.values()):
                by_elements.setdefault((tuple(changed), "reaches"), []).append(
                    attribute
                )
            else:
                by_elements.setdefault(((), "dropped"), []).append(attribute)
    landings = tuple(
        Landing(attributes=tuple(attributes), elements=elements, outcome=outcome)
        for (elements, outcome), attributes in by_elements.items()
    )
    # The part's element is the one its attributes land on, which need not be
    # the first node it renders: a dialog's content renders a fragment first.
    reached = [landing for landing in landings if landing.outcome == "reaches"]
    if reached:
        styled = next(
            (landing for landing in reached if "class_name" in landing.attributes),
            reached[0],
        )
        element, renders = ", ".join(styled.elements), True
    elif isinstance(base, PopupRootPart):
        element, renders, _ = _describe_sdk(type(base))
    elif all(landing.outcome == "refused" for landing in landings):
        # Nothing could be passed to it, so its element is what it renders.
        element, renders = next(
            (
                described
                for node in baseline
                if (described := _describe_node(node["name"], node.get("props", ())))[1]
            ),
            ("no element", False),
        )
    else:
        element, renders = "no element: what it is given reaches none", False
    return _Probed(
        created=type(base),
        element=element,
        renders_element=renders,
        landings=landings,
    )


def _samples(annotation: Any) -> Iterator[Any]:
    """Make values of a type, to pass a prop of it to a factory.

    Args:
        annotation: The type of the prop.

    Yields:
        A literal value of the type when one can be made, then a var of it.
    """
    inner = annotation
    while typing.get_origin(inner) in (typing.Annotated, Var):
        inner = typing.get_args(inner)[0]
    origin = typing.get_origin(inner)
    args = typing.get_args(inner)
    if origin in (typing.Union, types.UnionType):
        options = [
            arg
            for arg in args
            if arg is not type(None)
            and typing.get_origin(arg) is not breakpoints.Breakpoints
        ]
        if options:
            yield from _samples(options[0])
        return
    if origin is Literal:
        yield args[0]
    elif inner is bool:
        yield True
    elif inner in (int, float):
        yield inner(1)
    elif inner is str:
        yield "rx-probe"
    elif origin in (list, Sequence, tuple) and args:
        yield [next(_samples(args[0]), "rx-probe")]
    elif origin is dict or inner is dict:
        yield {}
    yield Var(_js_expr="rxProbe", _var_type=inner)


def _accepts(
    factory: Callable[..., Component], name: str, samples: Iterator[Any]
) -> bool:
    """Find whether a factory takes a prop or an event.

    Args:
        factory: The factory.
        name: The prop or the event.
        samples: The values to try it with, in order.

    Returns:
        Whether creating the component with one of them succeeds.
    """
    return any(_create(factory, **{name: value}) is not None for value in samples)


def _props_and_events(
    classes: Sequence[type[Component]],
    factory: Callable[..., Component],
    probe: bool,
) -> tuple[tuple[PropReference, ...], tuple[EventReference, ...], bool, bool]:
    """Read the props and events a factory takes.

    A shortcut may declare a field it never hands on, and hand on the props
    of what it creates: each one is passed to the factory, and only those it
    takes are listed.

    Args:
        classes: The class the factory belongs to, then the class of what it
            returns, which takes the props the factory hands on.
        factory: The factory.
        probe: Whether the factory can be called to check each one; when it
            cannot, every field is listed.

    Returns:
        The props, the events, whether the global HTML attributes are among
        the props, and whether ``as_child`` is.
    """
    with _configured():
        return _read_props_and_events(classes, factory, probe)


def _read_props_and_events(
    classes: Sequence[type[Component]],
    factory: Callable[..., Component],
    probe: bool,
) -> tuple[tuple[PropReference, ...], tuple[EventReference, ...], bool, bool]:
    """Read the props and events a factory takes, with the plugin configured.

    Args:
        classes: The classes whose fields are candidates.
        factory: The factory.
        probe: Whether to check that the factory takes each one.

    Returns:
        The props, the events, whether the global HTML attributes are among
        the props, and whether ``as_child`` is.
    """

    def accepts(name: str, annotation: Any) -> bool:
        """Find whether the factory takes a prop, when it can be checked.

        Args:
            name: The prop.
            annotation: Its type.

        Returns:
            Whether the factory takes it, or True when it cannot be called.
        """
        return not probe or _accepts(factory, name, _samples(annotation))

    props: dict[str, PropReference] = {}
    events: dict[str, EventReference] = {}
    html_attributes = as_child = False
    for cls in classes:
        fields = cls.get_fields()
        for prop, field in cls.get_js_fields().items():
            if prop in props or field.type_origin is EventHandler:
                continue
            if prop in HTML_ATTRIBUTES:
                html_attributes = html_attributes or accepts(prop, field.type_)
            elif prop in _PLUMBING:
                as_child = as_child or accepts(prop, field.type_)
            elif accepts(prop, field.type_):
                props[prop] = PropReference(
                    name=prop,
                    type=type_label(field.type_),
                    description=_summary(field.doc),
                )
        for event, spec in cls.get_event_triggers().items():
            default = DEFAULT_TRIGGERS_AND_DESC.get(event)
            # A DOM event is listed only where the part passes a value of its own.
            if event in events or (default is not None and spec is default.spec):
                continue
            if probe and not _accepts(factory, event, iter((noop(),))):
                continue
            field = fields.get(event)
            doc = field.doc if field is not None else None
            events[event] = EventReference(
                name=event,
                payload=_payload(spec),
                description=_summary(
                    doc or (default.description if default is not None else None)
                ),
            )
    return tuple(props.values()), tuple(events.values()), html_attributes, as_child


def _part(
    name: str, cls: type[Component], factory: Callable[..., Component]
) -> PartReference:
    """Read a factory of a component.

    Args:
        name: The name an app calls it by.
        cls: The class the factory belongs to.
        factory: The factory.

    Returns:
        The reference of the part.
    """
    probed = _probe(factory)
    created = cls if probed is None else probed.created
    if issubclass(created, SDKPart):
        element, renders, slot = _describe_sdk(created)
        sdk_part: str | None = str(created.tag)
    else:
        tag = str(created.tag) if created.tag else ""
        element, renders, slot = f"`<{tag}>`", bool(tag), None
        sdk_part = None
    if probed is not None:
        element, renders = probed.element, probed.renders_element
    props, events, html_attributes, as_child = _props_and_events(
        list(dict.fromkeys((cls, created))), factory, probed is not None
    )
    found: dict[str, None] = {}
    for styled in dict.fromkeys((cls, created)):
        if issubclass(styled, UIComponent):
            _states(styled.styles, found)
    attributes = () if sdk_part is None else SDK_PARTS.get(sdk_part, (None, ()))[1]
    return PartReference(
        name=name,
        aliases=(),
        class_name=cls.__name__,
        description=_summary(cls.__doc__),
        element=element,
        renders_element=renders,
        sdk_part=sdk_part,
        slot=slot,
        state_attributes=tuple(
            StateAttribute(name=attribute, values=tuple(values), description=text)
            for attribute, values, text in attributes
        ),
        styled_states=tuple(found),
        props=props,
        html_attributes=html_attributes,
        as_child=as_child,
        events=events,
        dom_events=renders,
        parents=tuple(getattr(cls, "_valid_parents", None) or ()),
        landings=() if probed is None else probed.landings,
    )


def _factories(name: str, value: Any) -> Iterator[tuple[str, Callable[..., Component]]]:
    """List the factories of a name of the registry.

    Args:
        name: The name, such as ``select``.
        value: What ``rx.ui`` holds under it: a factory, or a namespace whose
            static methods are factories.

    Yields:
        The public name and the factory of the component when it is called,
        then of its root, then of each other part in the order the namespace
        declares them.
    """
    if isinstance(value, types.MethodType):
        yield f"rx.ui.{name}", value
        return
    namespace = type(value)
    if isinstance(value, ComponentNamespace) and "__call__" in namespace.__dict__:
        yield f"rx.ui.{name}", value.__call__
    members = [
        member
        for member, attribute in namespace.__dict__.items()
        if not member.startswith("_") and isinstance(attribute, staticmethod)
    ]
    for member in sorted(members, key=lambda member: member != "root"):
        factory = getattr(value, member)
        if isinstance(factory, types.MethodType):
            yield f"rx.ui.{name}.{member}", factory


def registry() -> list[tuple[str, tuple[str, ...], Any]]:
    """List the components of ``rx.ui``, in the order the registry declares them.

    Several names of one object are one component, named after its module
    where one of them is, such as ``separator`` beside ``divider``.

    Returns:
        Each component's name, its other names, and the object. Names that
        are not components, such as ``Theme`` and ``tokens``, are left out.
    """
    import reflex_components_ui

    # The stubs of the package list its names, not the table they come from.
    submod_attrs: lazy_loader.SubmodAttrsType = vars(reflex_components_ui)[
        "_SUBMOD_ATTRS"
    ]
    entries: dict[int, tuple[list[str], Any, str]] = {}
    for module, attributes in submod_attrs.items():
        for attribute in attributes:
            name = attribute[1] if isinstance(attribute, tuple) else attribute
            value = getattr(reflex_components_ui, name)
            # A namespace may be a var too, as `color_mode` is.
            if next(_factories(name, value), None) is None:
                continue
            names, _, _ = entries.setdefault(id(value), ([], value, module))
            names.append(name)
    result = []
    for names, value, module in entries.values():
        own = module.rpartition(".")[2]
        name = own if own in names else names[0]
        result.append((name, tuple(other for other in names if other != name), value))
    return result


def component_reference(
    name: str, aliases: tuple[str, ...], value: Any
) -> ComponentReference:
    """Read a component of the registry.

    Args:
        name: Its name in ``rx.ui``.
        aliases: Its other names.
        value: The factory or namespace ``rx.ui`` holds under the name.

    Returns:
        The reference of the component.
    """
    parts = []
    for public, factory in _factories(name, value):
        owner = getattr(factory, "__self__", None)
        if isinstance(owner, type) and issubclass(owner, Component):
            parts.append(_part(public, owner, factory))
    return ComponentReference(
        name=name,
        aliases=aliases,
        description=parts[0].description if parts else "",
        parts=tuple(parts),
    )


@functools.cache
def references() -> tuple[ComponentReference, ...]:
    """Read every component of ``rx.ui``.

    A name whose factory creates a part another component already lists,
    such as ``list_item`` beside ``list.item``, is an alias of that part.

    Returns:
        The reference of each component, in the order of the registry.
    """
    components = [
        component_reference(name, aliases, value) for name, aliases, value in registry()
    ]
    by_class: dict[str, tuple[int, int]] = {}
    for index, component in enumerate(components):
        if len(component.parts) > 1:
            for position, part in enumerate(component.parts):
                by_class.setdefault(part.class_name, (index, position))
    public = {
        part.class_name: part.name
        for component in reversed(components)
        for part in reversed(component.parts)
    }
    components = [
        dataclasses.replace(
            component,
            parts=tuple(
                dataclasses.replace(
                    part,
                    parents=tuple(public.get(name, name) for name in part.parents),
                )
                for part in component.parts
            ),
        )
        for component in components
    ]
    kept = []
    for index in range(len(components)):
        component = components[index]
        found = by_class.get(component.parts[0].class_name) if component.parts else None
        if len(component.parts) == 1 and found is not None and found[0] != index:
            owner, position = found
            parts = list(components[owner].parts)
            parts[position] = dataclasses.replace(
                parts[position],
                aliases=(*parts[position].aliases, f"rx.ui.{component.name}"),
            )
            components[owner] = dataclasses.replace(
                components[owner], parts=tuple(parts)
            )
        else:
            kept.append(index)
    return tuple(components[index] for index in kept)


@functools.cache
def part_references() -> dict[str, PartReference]:
    """Index the parts of every component by each name an app calls them by.

    Returns:
        Each part by its public names, such as ``rx.ui.select.item``, those
        of the aliases of its component and its own aliases included.
    """
    parts = {}
    for component in references():
        for part in component.parts:
            names = [part.name, *part.aliases]
            names.extend(
                part.name.replace(f"rx.ui.{component.name}", f"rx.ui.{alias}", 1)
                for alias in component.aliases
            )
            for name in names:
                parts.setdefault(name, part)
    return parts
