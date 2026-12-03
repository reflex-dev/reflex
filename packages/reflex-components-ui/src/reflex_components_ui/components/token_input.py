"""A token input: the parts of ``@ui-sdk/react/token-input``, in the look of Radix Themes.

UI SDK edits text and tokens together, like the people mentioned in a
message: a token moves, deletes, copies and undoes as one piece, is read out
by its label and kind, and the input submits its text with a form.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.components._render import state_function, state_text
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.token_input import (
    TOKEN_INPUT_EDITOR,
    TOKEN_INPUT_ICON,
    TOKEN_INPUT_TOKEN,
    TOKEN_INPUT_TOKEN_REMOVE,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("token-input")

# The parameter of the function a token renders with: the token.
_TOKEN = "tokenInputToken"

# A token as an event hands it to Python: without its `data`, which is for
# the browser only.
_PIECE = (
    '((piece) => typeof piece === "string" ? piece : { type: piece.type, '
    "value: piece.value, label: piece.label, id: piece.id, status: piece.status })"
)

TokenInputPiece = str | Mapping[str, Any]

# The events of the token input itself: every other one is the editor's.
_ROOT_EVENTS = frozenset(("on_value_change", "on_submit"))


def value_event(
    value: Var[list[TokenInputPiece]],
) -> tuple[Var[list[TokenInputPiece]]]:
    """Get the value of a token input, as Python reads it.

    Args:
        value: The text and the tokens, as UI SDK hands them.

    Returns:
        Each piece of text as a string, and each token as a dict of its
        ``type``, ``value``, ``label``, ``id`` and ``status``.
    """
    return (Var(f"({value!s}).map({_PIECE})", _var_type=list[TokenInputPiece]),)


class TokenInputRoot(SDKPart):
    """Holds the text and the tokens. It renders no element: its editor is the box."""

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "TokenInput"

    _sdk_names: ClassVar[dict[str, str]] = {
        "tokenDescription": "getTokenDescription",
    }

    value: Var[Sequence[TokenInputPiece]] = field(
        doc='The text and the tokens, to control the input: a list of strings and of tokens, each a dict of `type` (like "mention"), `value` (the id it stands for) and `label` (what it shows and reads as), with an optional `id` and `status` ("pending" or "unresolved").'
    )

    default_value: Var[Sequence[TokenInputPiece]] = field(
        doc="The text and the tokens at first, when uncontrolled. A form reset returns to it."
    )

    submit_shortcut: Var[Literal["enter", "mod+enter"]] = field(
        doc='Which keys submit: "enter", with Shift+Enter for a new line, or "mod+enter", with Enter for a new line. Without it, Enter starts a new line. `on_submit` runs on it, or the form the input is in submits.'
    )

    token_deletion: Var[Literal["whole", "select", "revert"]] = field(
        doc='How Backspace and Delete treat a token beside the caret: "whole" removes it at once, "select" selects it first and removes it on the second press, and "revert" turns it back into its text.'
    )

    copy: Var[Literal["codec", "label"]] = field(
        doc='What copying writes as plain text: "codec" keeps the tokens, as `[@label](type:value)`, through any app that pastes text; "label" writes what people read.'
    )

    token_description: Var[str] = field(
        doc='What a token says to screen readers besides its label, with `{type}`, `{value}` and `{label}` replaced by the token\'s, like "{type} {value}".'
    )

    history_limit: Var[int] = field(
        doc="How many steps of undo history are kept. Defaults to 100."
    )

    history_group_delay: Var[int] = field(
        doc="How many milliseconds of pause in typing start a new step of undo history. Defaults to 500."
    )

    disabled: Var[bool] = field(
        doc="Whether it is disabled: it cannot be focused or changed, and is not submitted."
    )

    read_only: Var[bool] = field(
        doc="Whether it is read only: it stays focusable and is submitted, but cannot be changed."
    )

    required: Var[bool] = field(doc="Whether a form will not submit while it is empty.")

    name: Var[str] = field(
        doc="The name its text, with the tokens in the codec's format, submits under. Without one, it submits nothing."
    )

    form: Var[str] = field(
        doc="The id of the form it belongs to, when it is not inside that form."
    )

    on_value_change: EventHandler[value_event] = field(
        doc="Fired when typing, pasting, a menu, undo or a removal changes the value, with the text and the tokens."
    )

    on_submit: EventHandler[value_event] = field(
        doc="Fired on the submit shortcut, unless an input method is composing or a trigger menu is open, with the text and the tokens."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a token input, whose ``token`` child is how each token renders.

        Args:
            *children: The editor, a trigger menu, and a ``token`` that each
                token renders as. Without one, a token shows its label and a
                cross that removes it.
            **props: The props of the token input.

        Returns:
            The token input.
        """
        rendered = [child for child in children if isinstance(child, TokenInputToken)]
        if len(rendered) > 1:
            msg = (
                "rx.ui.token_input.root: each token renders as one "
                f"rx.ui.token_input.token, not {len(rendered)}."
            )
            raise StyleError(msg)
        token = rendered[0] if rendered else TokenInputToken.create()
        component = super().create(
            *(child for child in children if not isinstance(child, TokenInputToken)),
            **props,
        )
        component._token = token  # pyright: ignore[reportAttributeAccessIssue]
        component._render_token = state_function(_TOKEN, token)  # pyright: ignore[reportAttributeAccessIssue]
        return component

    def _post_init(self, *args, **kwargs):
        """Initialize the token input, which renders no element of its own.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.

        Raises:
            StyleError: If it is given styles, a class name, an id or
                attributes: they belong to its editor.
        """
        # How each token renders, and the function that renders it.
        self._token: Component | None = None
        self._render_token: Var | None = None
        super()._post_init(*args, **kwargs)
        if (
            self._styles  # pyright: ignore[reportAttributeAccessIssue]
            or self.class_name is not None
            or self.id is not None
            or self.custom_attrs
        ):
            msg = (
                "rx.ui.token_input.root renders no element: give its id, "
                "class_name, styles and attributes to rx.ui.token_input.editor."
            )
            raise StyleError(msg)

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, how each token renders included.

        Its styles, hooks and custom code belong to the page as those of a
        child do.

        Returns:
            The components.
        """
        own = super()._get_components_in_props()
        return own if self._token is None else [*own, self._token]

    def add_custom_code(self) -> list[str]:
        """Declare the styles of how each token renders, in the module of the token input.

        A compile that moves the token input into a module of its own takes
        the custom code of the token input itself, not of the components in
        its props.

        Returns:
            The custom code of the token.
        """
        return [] if self._token is None else list(self._token._get_all_custom_code())

    def _exclude_props(self) -> list[str]:
        """Keep the props rendered under other names off the token input.

        Returns:
            The props read as styles, and the ones of the undo history.
        """
        return [*super()._exclude_props(), "history_limit", "history_group_delay"]

    def _history(self) -> Var | None:
        """Gather the options of the undo history, as UI SDK takes them.

        Returns:
            The options, or None when none is given.
        """
        history = {
            name: value
            for name, value in (
                ("limit", self.history_limit),
                ("groupDelay", self.history_group_delay),
            )
            if value is not None
        }
        return LiteralVar.create(history) if history else None

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the token input, how its tokens render included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._render_token is not None:
            yield self._render_token
        history = self._history()
        if history is not None:
            yield history

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the token input.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with how each token renders, the undo history and the
            description of a token as a function of it.
        """
        tag = super()._render(props)
        description = tag.props.get("getTokenDescription")
        if description is not None:
            tag = tag.add_props(
                getTokenDescription=Var(
                    f"(({_TOKEN}) => String({description!s})"
                    + "".join(
                        f'.replaceAll("{{{key}}}", String({_TOKEN}.{key}))'
                        for key in ("type", "value", "label")
                    )
                    + ")",
                    _var_data=description._get_all_var_data(),
                )
            )
        history = self._history()
        if history is not None:
            tag = tag.add_props(history=history)
        if self._render_token is not None:
            tag = tag.add_props(renderToken=self._render_token)
        return tag


class TokenInputEditor(SDKPart):
    """The text people edit, with the tokens in it: a box like a text area."""

    library = _LIBRARY

    tag = "TokenInputEditor"

    styles: ClassVar[ComponentStyles] = TOKEN_INPUT_EDITOR

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the box, its text and its tokens: "1" | "2" | "3".'
    )

    variant: Var[Literal["classic", "surface", "soft"]] = field(
        doc='The variant of the box: "classic" | "surface" | "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the box of a soft editor, and of the tokens."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the box and the tokens: "none" | "small" | "medium" | "large" | "full".'
    )

    placeholder: Var[str] = field(
        doc="The text shown while the input is empty, read out through `aria-placeholder`."
    )


class TokenInputIcon(UIComponent):
    """The cross of the button that removes a token."""

    tag = "svg"

    styles: ClassVar[ComponentStyles] = TOKEN_INPUT_ICON

    _named_as: ClassVar[str | None] = "token_input.token_remove"


class TokenInputTokenRemove(SDKPart):
    """Removes its token when pressed. Keyboard users remove a token with Backspace."""

    library = _LIBRARY

    tag = "TokenInputTokenRemove"

    styles: ClassVar[ComponentStyles] = TOKEN_INPUT_TOKEN_REMOVE

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, a cross unless it is given children.

        Args:
            *children: What the button shows.
            **props: The props of the button.

        Returns:
            The button.
        """
        if not children:
            children = (
                TokenInputIcon.create(
                    elements.svg.path(
                        d=PATHS["cross"],
                        custom_attrs={"fillRule": "evenodd", "clipRule": "evenodd"},
                    ),
                    custom_attrs={
                        "viewBox": "0 0 15 15",
                        "fill": "currentcolor",
                        "xmlns": "http://www.w3.org/2000/svg",
                        "aria-hidden": True,
                    },
                ),
            )
        return super().create(*children, **props)


def token_label() -> Component:
    """Show the label of the token it is in.

    Returns:
        The label, such as ``Ada Lovelace``.
    """
    return state_text(f"{_TOKEN}.label")


def token_type() -> Component:
    """Show the type of the token it is in.

    Returns:
        The type, such as ``mention``.
    """
    return state_text(f"{_TOKEN}.type")


def token_value() -> Component:
    """Show the value of the token it is in.

    Returns:
        The value, the id the token stands for.
    """
    return state_text(f"{_TOKEN}.value")


class TokenInputToken(SDKPart):
    """How each token renders: a child of the root, which it renders once for each token."""

    library = _LIBRARY

    tag = "TokenInputToken"

    styles: ClassVar[ComponentStyles] = TOKEN_INPUT_TOKEN

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create how a token renders, which reads it through ``token_label`` and the rest.

        Args:
            *children: What the token shows. Without children, its label and
                a cross that removes it.
            **props: The props of the token.

        Returns:
            The token.
        """
        if not children:
            children = (token_label(), TokenInputTokenRemove.create())
        return super().create(*children, **props)


class HighLevelTokenInput(TokenInputRoot):
    """A token input with its editor."""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a token input and its editor.

        The props of the token input go to it, and every other one, such as
        ``placeholder``, ``size``, ``id`` or a style, to the editor.

        Args:
            *children: More children of the token input, such as a trigger
                menu or a ``token``.
            **props: The props of the token input and of its editor.

        Returns:
            The token input.
        """
        fields = TokenInputRoot.get_fields()
        own = {
            key: props.pop(key)
            for key in list(props)
            if (key in fields and key not in UIComponent.get_fields())
            or key in _ROOT_EVENTS
        }
        return TokenInputRoot.create(TokenInputEditor.create(**props), *children, **own)


class TokenInput(ComponentNamespace):
    """Edit text with tokens in it, such as mentions, files or tags."""

    root = staticmethod(TokenInputRoot.create)
    editor = staticmethod(TokenInputEditor.create)
    token = staticmethod(TokenInputToken.create)
    token_remove = staticmethod(TokenInputTokenRemove.create)
    token_label = staticmethod(token_label)
    token_type = staticmethod(token_type)
    token_value = staticmethod(token_value)
    __call__ = staticmethod(HighLevelTokenInput.create)


token_input = TokenInput()
