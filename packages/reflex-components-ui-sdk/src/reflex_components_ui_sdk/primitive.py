"""Primitives of UI SDK defined in Python, and the parts that render them.

`define_primitive` takes what ``definePrimitive`` of ``@ui-sdk/core`` takes,
with each function written in Python (see `reflex_components_ui_sdk.js`), and
writes the call into a module of its own. `Primitive.create_parts` is
``createParts`` of ``@ui-sdk/react/primitive``: it maps each slot to the
element its part renders, and gives a Reflex component for each part.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from collections.abc import Callable, Mapping
from typing import Any

from reflex_base.components.component import Component
from reflex_base.event import EventHandler
from reflex_base.utils.format import to_camel_case, to_title_case
from reflex_base.vars.base import Var, VarData
from reflex_components_core.el import elements

from reflex_components_ui_sdk import js
from reflex_components_ui_sdk.constants import CORE, REACT, WEB_DIR
from reflex_components_ui_sdk.parts import SDKPart, change_event, value_event
from reflex_components_ui_sdk.plugin import PRIMITIVES

# The exports of the module of UI SDK that defines primitives.
core = js.Module(CORE)

# A name of a primitive, which prefixes the `data-slot` of its parts.
_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")

# The fields of a definition that name keys of its state.
_STATE_KEYS = ("controlled", "live", "commits")


class PrimitiveError(ValueError):
    """A primitive that UI SDK would not take."""


@dataclasses.dataclass(frozen=True)
class Slot:
    """A slot of a primitive: what ``slot({...})`` takes, written in Python.

    Attributes:
        definition: The fields of the slot, such as ``attrs``, ``press``,
            ``role``, ``focus``, ``on`` and ``bind``, under snake or camel
            case names.
    """

    definition: Mapping[str, Any]

    @property
    def props(self) -> Mapping[str, Any]:
        """The props its parts take, with their kinds.

        Returns:
            The schema of the props, by name.
        """
        return self.definition.get("props") or {}


def slot(**definition: Any) -> Slot:
    """Describe a slot of a primitive, as ``slot({...})`` does.

    Args:
        **definition: The fields of the slot. A function, such as ``attrs``
            or ``press``, is written as JavaScript.

    Returns:
        The slot.
    """
    return Slot(definition)


@dataclasses.dataclass(eq=False)
class Primitive:
    """A primitive of UI SDK defined in Python.

    Attributes:
        name: Its name, in kebab case, which prefixes the `data-slot` of
            its parts.
        options: The kind of each option, by its name.
        slots: Its slots, by name.
        fields: What its ``definePrimitive`` call takes, as JavaScript, by
            the name of each field in camel case.
        module: The name of the Python module that defines it.
    """

    name: str
    options: Mapping[str, str]
    slots: Mapping[str, Slot]
    fields: Mapping[str, Var]
    module: str
    _parts: list[tuple[str, dict[str, str]]] = dataclasses.field(default_factory=list)

    @property
    def identifier(self) -> str:
        """The name the module exports the primitive under.

        Returns:
            The name in camel case.
        """
        return to_camel_case(self.name)

    @property
    def path(self) -> str:
        """Where its module is written, in the web directory.

        Returns:
            The path.
        """
        return f"{WEB_DIR}/primitives/{self.name}.js"

    def create_parts(self, **elements_by_slot: str) -> Parts:
        """Map slots to the elements their parts render, as ``createParts``.

        Args:
            **elements_by_slot: The tag of the element of each slot that has
                a part, such as ``root="div", star="button"``.

        Returns:
            A component for the root, which creates the instance and shares
            it with the parts inside, and one for each other slot. The same
            mapping gives the same parts.

        Raises:
            PrimitiveError: For a slot the primitive does not have.
        """
        unknown = sorted(set(elements_by_slot) - set(self.slots))
        if unknown:
            msg = (
                f"{self.name}: create_parts maps {', '.join(unknown)}, but the "
                f"slots are {', '.join(self.slots)}."
            )
            raise PrimitiveError(msg)
        mapping = {to_camel_case(slot): tag for slot, tag in elements_by_slot.items()}
        # A page that maps its parts each time it is evaluated exports them once.
        suffix = next(
            (known for known, existing in self._parts if existing == mapping), None
        )
        if suffix is None:
            suffix = str(len(self._parts) + 1) if self._parts else ""
            self._parts.append((suffix, mapping))
        prefix = to_title_case(self.name.replace("-", "_"))
        components = {
            name: _part_class(
                self,
                name,
                mapping.get(to_camel_case(name)),
                f"{prefix}{to_title_case(name)}{suffix}",
            )
            for name in ("root", *(slot for slot in elements_by_slot if slot != "root"))
        }
        return Parts({name: cls.create for name, cls in components.items()})

    def module_code(self) -> str:
        """Write the module of the primitive and of its parts.

        Returns:
            The JavaScript of the module.
        """
        imports = js.imports_of(
            core.definePrimitive(*self.fields.values()),
        )
        if self._parts:
            imports.setdefault(f"{REACT}/primitive", []).append("createParts")
        lines = [
            f"import {{ {', '.join(names)} }} from {js.to_js(specifier)};"
            for specifier, names in sorted(imports.items())
        ]
        lines.append(f"export const {self.identifier} = definePrimitive({{")
        lines.extend(f"  {key}: {value!s}," for key, value in self.fields.items())
        lines.append("});")
        prefix = to_title_case(self.name.replace("-", "_"))
        for suffix, mapping in self._parts:
            names = ", ".join(
                f"{to_title_case(slot)}: {prefix}{to_title_case(slot)}{suffix}"
                for slot in ("root", *(slot for slot in mapping if slot != "root"))
            )
            lines.append(
                f"export const {{ {names} }} = createParts({self.identifier}, "
                f"{js.to_js(mapping)});"
            )
        return "\n".join(lines) + "\n"


@dataclasses.dataclass(frozen=True)
class Parts:
    """The components of the parts of a primitive, by slot name.

    ``parts.root(...)`` and ``parts.star(...)`` are the ``Root`` and ``Star``
    that ``createParts`` returns.

    Attributes:
        factories: The function that creates each part, by slot name.
    """

    factories: Mapping[str, Callable[..., Component]]

    def __getattr__(self, name: str) -> Callable[..., Component]:
        """Get the function that creates a part.

        Args:
            name: The name of the slot.

        Returns:
            The function.

        Raises:
            AttributeError: For a slot without a part.
        """
        try:
            return self.factories[name]
        except KeyError:
            raise AttributeError(name) from None


def _element(tag: str | None) -> type[Component]:
    """Get the element class whose attributes a part takes as props.

    Args:
        tag: The tag the part renders, or None for a root without an element.

    Returns:
        The class of ``reflex_components_core.el``, or a plain component.
    """
    if tag is None:
        return Component
    return getattr(elements, tag.capitalize(), elements.Div)


def _part_class(
    primitive: Primitive, slot_name: str, tag: str | None, export: str
) -> type[SDKPart]:
    """Make the component of a part.

    The root takes the options of the primitive as props, a callback among
    them as an event trigger. Any other part takes the props of its slot.

    Args:
        primitive: The primitive.
        slot_name: The slot of the part.
        tag: The element the part renders.
        export: The name its module exports it under.

    Returns:
        The component class.
    """
    annotations: dict[str, Any] = {}
    if slot_name == "root":
        for option, kind in primitive.options.items():
            annotations[option] = (
                EventHandler[change_event, value_event]
                if kind == "callback"
                else Var[Any]
            )
    else:
        for prop in primitive.slots[slot_name].props:
            annotations[prop] = Var[Any]
    namespace = {
        "__annotations__": annotations,
        "__module__": primitive.module,
        "__doc__": f"The {slot_name} part of the {primitive.name} primitive.",
        "tag": export,
        "library": f"$/{primitive.path.removesuffix('.js')}",
        "_part_name": f"{primitive.name}.{slot_name}",
    }
    return type(export, (SDKPart, _element(tag)), namespace)  # pyright: ignore[reportReturnType]


def _sync(controlled: list[str]) -> Callable[[js.Expr], js.Expr]:
    """Make the ``sync`` of controlled state keys that the definition leaves out.

    Args:
        controlled: The keys, in camel case.

    Returns:
        A function that copies each key an option gives into the state.
    """

    def sync(options: js.Expr) -> js.Expr:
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
    """Define a primitive, as ``definePrimitive`` does.

    Every field ``definePrimitive`` takes is a keyword argument under the same
    name, in snake or camel case: ``state``, ``api``, ``controlled``,
    ``sync``, ``live``, ``commits``, ``label``... A function is written in
    Python and compiled to JavaScript once, here. A controlled state key
    without a ``sync`` is copied from its option whenever the option is given.

    Args:
        name: The name, in kebab case: the `data-slot` of the root, and the
            prefix of the others.
        slots: Its slots, by name, made by `slot`.
        options: The kind of each option, by name: ``"number"``,
            ``"callback"``... (the option kinds of UI SDK).
        **definition: The other fields.

    Returns:
        The primitive. The plugin writes its module, named after it: a
        primitive defined again under the same name, as a reload of the app
        does, replaces it.

    Raises:
        PrimitiveError: For a name that is not kebab case, or a function that
            reads a state var.
    """
    if not _NAME.fullmatch(name):
        msg = f"define_primitive: name {name!r} must be kebab case, like 'star-rating'."
        raise PrimitiveError(msg)
    caller = inspect.currentframe()
    module = caller.f_back.f_globals["__name__"] if caller and caller.f_back else ""
    fields: dict[str, Any] = {"name": name}
    if options:
        fields["options"] = options
    for key, value in definition.items():
        if key in _STATE_KEYS:
            value = [to_camel_case(state_key) for state_key in value]
        fields[key] = value
    controlled = fields.get("controlled")
    if controlled and "sync" not in fields:
        fields["sync"] = _sync(controlled)
    fields["slots"] = lambda slot: {
        slot_name: slot(slot_definition.definition)
        for slot_name, slot_definition in slots.items()
    }
    exprs = {
        to_camel_case(key, treat_hyphens_as_underscores=False): js.to_expr(value)
        for key, value in fields.items()
    }
    data = VarData.merge(*(expr._get_all_var_data() for expr in exprs.values()))
    if data is not None and (data.hooks or data.field_dependencies or data.deps):
        msg = (
            f"define_primitive: {name} reads a value of the page, such as a "
            "state var, but its functions run outside React. Give the value "
            "to the root of its parts as an option."
        )
        raise PrimitiveError(msg)
    primitive = Primitive(
        name=name,
        options=dict(options or {}),
        slots=dict(slots),
        fields=exprs,
        module=module,
    )
    PRIMITIVES[name] = primitive
    return primitive


__all__ = [
    "Parts",
    "Primitive",
    "PrimitiveError",
    "Slot",
    "core",
    "define_primitive",
    "slot",
]
