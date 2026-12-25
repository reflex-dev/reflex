"""Primitives of UI SDK in Python: defined here, or UI SDK's own, rendered by parts.

A primitive is what UI SDK builds a component from: its options, its state,
the api that changes it, and its slots, the elements it gives a behaviour.
`define_primitive` takes what ``definePrimitive`` of ``@ui-sdk/core`` takes,
each function written in Python with `reflex_components_ui.js`, and
`rx.ui.primitives` holds the primitives UI SDK's own components are made of.
`Primitive.create_parts` is ``createParts`` of ``@ui-sdk/react/primitive``:
it maps each slot to the element its part renders, and gives a component of
rx.ui for each part.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from reflex_base.components.component import Component
from reflex_base.event import EventHandler
from reflex_base.utils.format import to_camel_case, to_snake_case
from reflex_base.vars.base import Var
from reflex_components_core.el import elements

from reflex_components_ui import js
from reflex_components_ui.components._primitive import PrimitivePart
from reflex_components_ui.constants import UI_SDK_CORE, WEB_DIR
from reflex_components_ui.event import with_details

# The exports of the module of UI SDK that primitives are defined with.
core = js.Module(UI_SDK_CORE)

# Where the module of each primitive is written, in the web directory.
PRIMITIVES_DIR = f"{WEB_DIR}/primitives"

# A name of a primitive, which prefixes the `data-slot` of its parts.
_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")

# The fields of a definition that name keys of its state.
_STATE_KEYS = ("controlled", "live", "commits")

# The props every component has, which no option or prop of a slot replaces.
_RESERVED = frozenset({
    "as_child",
    "class_name",
    "custom_attrs",
    "id",
    "key",
    "ref",
    "slots",
    "style",
})


class PrimitiveError(ValueError):
    """A primitive or a part that UI SDK would not take."""


# What a callback reports first: the handler's annotation types it.
VALUE = TypeVar("VALUE")


def _value_event(value: Var[VALUE]) -> tuple[Var[VALUE]]:
    """Pass what a callback of a primitive reports first to a handler.

    Args:
        value: The value, such as the requested one of a change, typed by
            the handler.

    Returns:
        The value.
    """
    return (value,)


# A callback option: the value, then the details of the change.
_CALLBACK = with_details(_value_event)

# The type of the props of each kind, by the kind of UI SDK.
_KIND_TYPES: dict[str, Any] = {
    "string": Var[str],
    "number": Var[float | int],
    "boolean": Var[bool],
    "list": Var[str | Sequence[str]],
    "id": Var[str],
}


def _prop_type(kind: str) -> Any:
    """Type a prop of a part by its kind.

    Args:
        kind: The kind UI SDK gives the option or the prop.

    Returns:
        The annotation of the prop.
    """
    if kind == "callback":
        return EventHandler[_CALLBACK]
    # An action runs, rather than reports a change: its details are no
    # change's, such as the DOM event of a menu's `onAction(value, details)`,
    # so the handler takes the first argument alone, as rx.ui's command does.
    if kind == "action":
        return EventHandler[_value_event]
    return _KIND_TYPES.get(kind, Var[Any])


def _slot_name(name: str) -> str:
    """Write the name of a slot as UI SDK does, in kebab case.

    Args:
        name: The name, in snake or kebab case.

    Returns:
        The name in kebab case, such as ``thumb-input``.
    """
    return name.replace("_", "-")


def _pascal(name: str) -> str:
    """Write a name in kebab case in Pascal case, as ``createParts`` names a part.

    Args:
        name: The name, such as ``thumb-input``.

    Returns:
        The name, such as ``ThumbInput``.
    """
    return "".join(word.capitalize() for word in name.split("-"))


@dataclasses.dataclass(frozen=True)
class Slot:
    """A slot of a primitive: what ``slot({...})`` takes, written in Python.

    Attributes:
        definition: The fields of the slot, such as ``attrs``, ``press``,
            ``role``, ``focus``, ``keys``, ``on``, ``bind`` and ``props``,
            under snake or camel case names.
    """

    definition: Mapping[str, Any]

    @property
    def props(self) -> dict[str, str]:
        """The props its parts take, with their kinds.

        Returns:
            The kind of each prop, by its name in camel case.
        """
        return {
            to_camel_case(name): kind if isinstance(kind, str) else kind["kind"]
            for name, kind in (self.definition.get("props") or {}).items()
        }


def slot(**definition: Any) -> Slot:
    """Describe a slot of a primitive, as ``slot({...})`` of UI SDK does.

    Args:
        **definition: The fields of the slot. A function, such as ``attrs``
            or ``press``, is written as JavaScript.

    Returns:
        The slot.
    """
    return Slot(definition)


@dataclasses.dataclass(frozen=True)
class Parts:
    """The components of the parts of a primitive, by slot.

    ``parts.root(...)`` and ``parts.thumb_input(...)`` are the ``Root`` and
    ``ThumbInput`` that ``createParts`` returns.

    Attributes:
        factories: The function that creates each part, by the name of its
            slot in snake case.
    """

    factories: Mapping[str, Callable[..., Component]]

    def __getattr__(self, name: str) -> Callable[..., Component]:
        """Get the function that creates a part.

        Args:
            name: The name of the slot, in snake case.

        Returns:
            The function.

        Raises:
            AttributeError: For a slot without a part.
        """
        try:
            return self.factories[name]
        except KeyError:
            msg = (
                f"No part for the slot {name!r}: the parts are "
                f"{', '.join(self.factories)}."
            )
            raise AttributeError(msg) from None


@dataclasses.dataclass(eq=False)
class Primitive:
    """A primitive of UI SDK, which `create_parts` renders.

    Attributes:
        name: Its name in kebab case, which prefixes the `data-slot` of its
            parts.
        options: The kind of each option, by its name in camel case.
        slots: The kind of each prop of each slot, by the slot's name in
            kebab case and the prop's in camel case.
        source: The JavaScript of the primitive: a call of
            ``definePrimitive`` for one defined in Python, or the export of
            UI SDK, with its import.
        export: The name UI SDK exports it under, or None for one defined in
            Python.
        module: The Python module that defines it, or rx.ui's for UI SDK's.
    """

    name: str
    options: Mapping[str, str]
    slots: Mapping[str, Mapping[str, str]]
    source: Var
    export: str | None
    module: str
    _parts: list[tuple[str, dict[str, str | None]]] = dataclasses.field(
        default_factory=list
    )

    @property
    def defined(self) -> bool:
        """Whether it is defined in Python, rather than UI SDK's own.

        Returns:
            Whether UI SDK exports it under no name.
        """
        return self.export is None

    @property
    def identifier(self) -> str:
        """The name of the primitive in its module.

        Returns:
            Its name in camel case, or the name UI SDK exports it under.
        """
        return to_camel_case(self.name) if self.export is None else self.export

    @property
    def _prefix(self) -> str:
        """What the exports of its parts start with.

        Returns:
            Its identifier in Pascal case, such as ``StarRating``.
        """
        return self.identifier[0].upper() + self.identifier[1:]

    @property
    def _binding(self) -> str:
        """The name its module binds the primitive to.

        Returns:
            Its prefix for one defined in Python, as no reserved word of
            JavaScript, such as ``switch``, and no function of UI SDK the
            module imports, such as ``createParts``, is in Pascal case. The
            name the module imports UI SDK's own as.
        """
        return self._prefix if self.defined else str(self.source)

    @property
    def path(self) -> str:
        """Where the module of its parts is written, in the web directory.

        Returns:
            The path: one of its own for a primitive of UI SDK, so that it
            never takes the place of one an app defines under its name.
        """
        folder = PRIMITIVES_DIR if self.defined else f"{PRIMITIVES_DIR}/ui-sdk"
        return f"{folder}/{self.name if self.defined else self.identifier}.js"

    def create_parts(self, **tags: str | None) -> Parts:
        """Map slots to the elements their parts render, as ``createParts``.

        Args:
            **tags: The tag of the element of each slot that has a part, by
                the slot's name in snake case, such as
                ``root="div", thumb_input="input"``. The root renders no
                element when it is left out, or given None: it only shares
                the instance with the parts inside.

        Returns:
            A component for the root, which creates the instance and shares
            it with the parts inside, and one for each other slot. The same
            mapping gives the same parts.

        Raises:
            PrimitiveError: For a slot the primitive does not have.
        """
        mapping = {_slot_name(slot): tag for slot, tag in tags.items()}
        unknown = [slot for slot in mapping if slot not in self.slots]
        if unknown:
            msg = (
                f"{self.name}: create_parts maps {', '.join(unknown)}, but the "
                f"slots are {', '.join(self.slots)}."
            )
            raise PrimitiveError(msg)
        mapping = {"root": mapping.pop("root", None), **mapping}
        # A page that maps its parts each time it is evaluated exports them once.
        suffix = next(
            (known for known, existing in self._parts if existing == mapping), None
        )
        if suffix is None:
            # No slot in Pascal case has an underscore, so a later mapping's
            # exports never take those of a slot whose name ends in a digit.
            suffix = f"_{len(self._parts) + 1}" if self._parts else ""
            self._parts.append((suffix, mapping))
            js.FILES[self.path] = self.module_code
        return Parts({
            to_snake_case(slot.replace("-", "_")): _part_class(
                self, slot, tag, f"{self._prefix}{_pascal(slot)}{suffix}"
            ).create
            for slot, tag in mapping.items()
        })

    def module_code(self) -> str:
        """Write the module of the primitive and of its parts.

        Returns:
            The JavaScript of the module.
        """
        imports = js.imports_of(self.source)
        imports.setdefault("@ui-sdk/react/primitive", []).append("createParts")
        lines = [
            f"import {{ {', '.join(names)} }} from {js.to_js(specifier)};"
            for specifier, names in sorted(imports.items())
        ]
        if self.defined:
            lines.append(
                f"export const {self._binding} = /* @__PURE__ */ {self.source!s};"
            )
        for suffix, mapping in self._parts:
            parts = f"parts{suffix}"
            tags = js.to_js({slot: tag for slot, tag in mapping.items() if tag})
            lines.append(
                f"const {parts} = /* @__PURE__ */ createParts({self._binding}, {tags});"
            )
            lines.extend(
                f"export const {self._prefix}{_pascal(slot)}{suffix} = "
                f"{parts}.{_pascal(slot)};"
                for slot in mapping
            )
        return "\n".join(lines) + "\n"


def _element(tag: str | None) -> tuple[type[Component], ...]:
    """Get the element class whose attributes a part takes as props.

    Args:
        tag: The tag the part renders, or None for a root without an element.

    Returns:
        The class of ``reflex_components_core.el`` for the tag, if any.
    """
    if tag is None:
        return ()
    element = getattr(elements, tag.capitalize(), None)
    return (element,) if isinstance(element, type) else (elements.Div,)


def _controlled(options: Mapping[str, str]) -> tuple[tuple[str, str, str, str], ...]:
    """Find the values of a primitive a user controls, with the callback of each.

    Args:
        options: The kind of each option.

    Returns:
        Each option ``x`` with an ``onXChange`` callback: the field, the
        props of the value and of the callback, and the event trigger.
    """
    controlled = []
    for name, kind in options.items():
        change = f"on{name[0].upper()}{name[1:]}Change"
        if kind != "callback" and options.get(change) == "callback":
            controlled.append((
                to_snake_case(name),
                name,
                change,
                to_snake_case(change),
            ))
    return tuple(controlled)


def _part_class(
    primitive: Primitive, slot: str, tag: str | None, export: str
) -> type[PrimitivePart]:
    """Make the component of a part.

    The root takes the options of the primitive as props, a callback among
    them as an event trigger. Every part takes the props of its slot.

    Args:
        primitive: The primitive.
        slot: The slot of the part, in kebab case.
        tag: The element the part renders.
        export: The name its module exports it under.

    Returns:
        The component class.
    """
    # The root takes the options, and the props of the root slot where the
    # primitive has one: createParts gives a primitive without one a root
    # that only shares the instance.
    kinds = dict(primitive.slots.get(slot, {}))
    if slot == "root":
        kinds = {**primitive.options, **kinds}
    annotations = {
        name: _prop_type(kind)
        for name, kind in ((to_snake_case(name), kind) for name, kind in kinds.items())
        if name not in _RESERVED
    }
    if tag is None:
        data_slot = None
    elif slot == "root":
        data_slot = primitive.name
    else:
        data_slot = f"{primitive.name}-{slot}"
    namespace: dict[str, Any] = {
        "__annotations__": annotations,
        "__module__": primitive.module,
        "__doc__": f"The {slot} part of the {primitive.name} primitive.",
        "tag": export,
        "library": f"$/{primitive.path.removesuffix('.js')}",
        "_ui_slot": data_slot,
        "_named_as": f"{to_snake_case(primitive.name.replace('-', '_'))}.{to_snake_case(slot.replace('-', '_'))}",
        "_alias_prefix": "UIPrimitive" if primitive.defined else "UISDKPrimitive",
        "_controlled": _controlled(primitive.options) if slot == "root" else (),
    }
    # A part that takes a name submits a value under it, as a form sees it;
    # any other keeps the role of the element it renders, such as an input's.
    if "name" in kinds:
        namespace["_is_form_control"] = True
    return type(export, (PrimitivePart, *_element(tag)), namespace)  # pyright: ignore[reportReturnType]


def _sync(controlled: list[str]) -> Callable[[js.Expr], js.Expr]:
    """Make the ``sync`` of controlled state keys that the definition leaves out.

    Args:
        controlled: The keys, in camel case.

    Returns:
        A function that copies each key an option gives into the state.
    """

    def sync(options: js.Expr) -> js.Expr:
        """Copy each controlled option that is given into the state.

        Args:
            options: The options.

        Returns:
            The state of the options given.
        """
        spreads = ", ".join(
            f"...({getattr(options, key)!s} === undefined ? {{}} : "
            f"{{ {key}: {getattr(options, key)!s} }})"
            for key in controlled
        )
        return js.raw(f"{{ {spreads} }}")

    return sync


def define_primitive(
    name: str,
    *,
    slots: Mapping[str, Slot],
    options: Mapping[str, str] | None = None,
    **definition: Any,
) -> Primitive:
    """Define a primitive, as ``definePrimitive`` of UI SDK does.

    Every field ``definePrimitive`` takes is a keyword argument under the same
    name, in snake or camel case: ``state``, ``api``, ``controlled``,
    ``sync``, ``live``, ``commits``, ``label``, ``agent``... A function is
    written in Python and compiled to JavaScript once, here, or is an export
    of a JavaScript module of the app's own (`reflex_components_ui.js.module`).
    A controlled state key without a ``sync`` is copied from its option
    whenever the option is given.

    Args:
        name: The name, in kebab case: the `data-slot` of the root, and the
            prefix of the others.
        slots: Its slots, by name, made by `slot`.
        options: The kind of each option, by name: ``"number"``,
            ``"string"``, ``"boolean"``, ``"list"``, ``"value"``,
            ``"callback"``, ``"action"``, ``"id"`` or ``"key"``.
        **definition: The other fields.

    Returns:
        The primitive. Its module is written once its parts are made: a
        primitive defined again under the same name, as a reload of the app
        does, replaces it.

    Raises:
        PrimitiveError: For a name that is not kebab case, or a function that
            reads a value of the page, such as a state var.
    """
    if not _NAME.fullmatch(name):
        msg = f"define_primitive: name {name!r} must be kebab case, like 'star-rating'."
        raise PrimitiveError(msg)
    caller = inspect.currentframe()
    module = caller.f_back.f_globals["__name__"] if caller and caller.f_back else ""
    option_kinds = {to_camel_case(key): kind for key, kind in (options or {}).items()}
    fields: dict[str, Any] = {"name": name}
    if option_kinds:
        fields["options"] = option_kinds
    for key, value in definition.items():
        if key in _STATE_KEYS:
            value = [to_camel_case(state_key) for state_key in value]
        fields[key] = value
    controlled = fields.get("controlled")
    if controlled and "sync" not in fields:
        fields["sync"] = _sync(controlled)
    fields["slots"] = lambda slot: {
        _slot_name(slot_name): slot(given.definition)
        for slot_name, given in slots.items()
    }
    source = core.define_primitive({
        to_camel_case(key, treat_hyphens_as_underscores=False): js.to_expr(value)
        for key, value in fields.items()
    })
    data = source._get_all_var_data()
    if data is not None and (data.hooks or data.field_dependencies or data.deps):
        msg = (
            f"define_primitive: {name} reads a value of the page, such as a "
            "state var, but its functions run outside React. Give the value "
            "to the root of its parts as an option."
        )
        raise PrimitiveError(msg)
    return Primitive(
        name=name,
        options=option_kinds,
        slots={
            _slot_name(slot_name): given.props for slot_name, given in slots.items()
        },
        source=_multiline(source),
        export=None,
        module=module,
    )


def _multiline(source: Var) -> Var:
    """Write a call of ``definePrimitive`` one field per line, for the module.

    Args:
        source: The call, its one argument an object.

    Returns:
        The call, each field of the object on a line of its own.
    """
    code = str(source)
    head, _, rest = code.partition("({ ")
    body = rest.removesuffix(" })")
    fields = _split_fields(body)
    lines = "".join(f"  {field},\n" for field in fields)
    return Var(f"{head}({{\n{lines}}})", _var_data=source._get_all_var_data())


def _split_fields(body: str) -> list[str]:
    """Split the fields of an object literal at its top level.

    Args:
        body: What is inside the braces, its fields joined by ``", "``.

    Returns:
        Each field.
    """
    fields, depth, start, quote = [], 0, 0, ""
    index = 0
    while index < len(body):
        char = body[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            fields.append(body[start:index].strip())
            start = index + 1
        index += 1
    fields.append(body[start:].strip())
    return fields


@dataclasses.dataclass(frozen=True)
class _Registry:
    """UI SDK's own primitives, made the first time an app names one."""

    made: dict[str, Primitive] = dataclasses.field(default_factory=dict)

    def get(self, name: str) -> Primitive | None:
        """Get a primitive of UI SDK by its name in rx.ui.

        Args:
            name: Its name, such as ``slider`` or ``checkbox_group``.

        Returns:
            The primitive, or None when UI SDK has none of that name.
        """
        primitive = self.made.get(name)
        if primitive is not None:
            return primitive
        from reflex_components_ui._ui_sdk_primitives import SDK_PRIMITIVES

        found = SDK_PRIMITIVES.get(name)
        if found is None:
            return None
        entry, export, sdk_name, options, slots = found
        primitive = self.made[name] = Primitive(
            name=sdk_name,
            options=options,
            slots=slots,
            source=js.Module(f"{UI_SDK_CORE}/{entry}").__getattr__(export),
            export=export,
            module="reflex_components_ui.primitives",
        )
        return primitive


SDK = _Registry()


__all__ = [
    "Parts",
    "Primitive",
    "PrimitiveError",
    "PrimitivePart",
    "Slot",
    "core",
    "define_primitive",
    "slot",
]
