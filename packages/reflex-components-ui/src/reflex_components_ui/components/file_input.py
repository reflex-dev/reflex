"""A file input: the parts of ``@ui-sdk/react/file-input``, in the look of Radix Themes.

UI SDK holds the files someone chooses, drops or pastes, checks them against
the rules, lists them, removes them with the keys or a button, announces each
change and submits them with a form. A file input given an ``upload_id`` also
hands its files to Reflex, so ``rx.upload_files`` uploads them.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_core.base.bare import Bare
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.upload import Upload, upload_file
from reflex_components_core.el import elements

from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.components._render import state_child, state_text
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.props import LiteralVariant
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.button import BUTTON, ICON_BUTTON
from reflex_components_ui.styles.file_input import (
    FILE_INPUT,
    FILE_INPUT_DROPZONE,
    FILE_INPUT_ICON,
    FILE_INPUT_ITEM,
    FILE_INPUT_LIST,
    FILE_INPUT_NAME,
    FILE_INPUT_SIZE,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("file-input")

# The parameter of the function an item renders its children with: its state.
_ITEM = "fileInputItem"

# A file as an event hands it to Python: what the browser says of it.
_FILE = (
    "((file) => ({ name: file.name, size: file.size, type: file.type, "
    "last_modified: file.lastModified }))"
)


def files_event(files: Var[list[dict[str, Any]]]) -> tuple[Var[list[dict[str, Any]]]]:
    """Describe the files of a file input, which cannot be sent as they are.

    Args:
        files: The files, as UI SDK hands them.

    Returns:
        Each file's ``name``, ``size`` in bytes, MIME ``type`` and
        ``last_modified`` time in milliseconds.
    """
    return (Var(f"({files!s}).map({_FILE})", _var_type=list[dict[str, Any]]),)


def rejections_event(
    rejected: Var[list[dict[str, Any]]],
) -> tuple[Var[list[dict[str, Any]]]]:
    """Describe the files a file input turned down, and why.

    Args:
        rejected: The rejections, as UI SDK hands them.

    Returns:
        For each file, its description as ``files_event`` gives it under
        ``file``, and its ``reasons``: ``"file-type"``,
        ``"file-too-large"``, ``"file-too-small"`` or ``"too-many-files"``.
    """
    return (
        Var(
            f"({rejected!s}).map((rejection) => ({{ file: {_FILE}(rejection.file), "
            "reasons: rejection.reasons }))",
            _var_type=list[dict[str, Any]],
        ),
    )


class FileInputIcon(UIComponent):
    """An icon a file input draws, which takes the size of its text."""

    tag = "svg"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_ICON

    _named_as: ClassVar[str | None] = "file_input"


def _icon(name: str) -> Component:
    """Create one of the icons a file input draws.

    Args:
        name: The icon, a key of ``PATHS``.

    Returns:
        The icon, which is nothing to assistive technology.
    """
    return FileInputIcon.create(
        elements.svg.path(
            d=PATHS[name],
            custom_attrs={"fillRule": "evenodd", "clipRule": "evenodd"},
        ),
        custom_attrs={
            "width": "15",
            "height": "15",
            "viewBox": "0 0 15 15",
            "fill": "currentcolor",
            "xmlns": "http://www.w3.org/2000/svg",
            "aria-hidden": True,
        },
    )


class FileInputRoot(SDKPart):
    """Holds the files someone chooses, drops or pastes, and the rules they are checked by."""

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "FileInput"

    styles: ClassVar[ComponentStyles] = FILE_INPUT

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the text, the drop zone and the rows of files: "1" | "2" | "3". The trigger takes it too, unless it is given one.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the drop zone while files it accepts are over it, and of the trigger."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the drop zone, the rows and the trigger: "none" | "small" | "medium" | "large" | "full".'
    )

    accept: Var[str | Sequence[str]] = field(
        doc='The files to accept, as the `accept` attribute says them: MIME types ("image/png"), wildcards ("image/*") and extensions (".pdf"), in a comma-separated string or a list. Without it, any file.'
    )

    max_files: Var[int] = field(
        doc="The most files it holds at a time. The first that pass the other checks are accepted, and the rest rejected."
    )

    max_size: Var[int] = field(doc="The largest size accepted, in bytes.")

    min_size: Var[int] = field(doc="The smallest size accepted, in bytes.")

    multiple: Var[bool] = field(
        doc="Whether it holds more than one file. New files join the ones it has, up to `max_files`; without it, a new file replaces the one it has."
    )

    directory: Var[bool] = field(
        doc="Whether the picker chooses a whole folder, with every file inside it. Turns on `multiple`."
    )

    capture: Var[bool | Literal["user", "environment"]] = field(
        doc='Whether phones open the camera instead of the files: "user" for the front camera, "environment" for the back one, or True for the default one.'
    )

    name: Var[str] = field(
        doc="The name the files submit under with a form. Without one, nothing is submitted."
    )

    form: Var[str] = field(
        doc="The id of the form it belongs to, when it is not inside that form."
    )

    required: Var[bool] = field(
        doc="Whether a form will not submit until it holds a file, with the browser's own message."
    )

    disabled: Var[bool] = field(
        doc="Whether it is disabled: the trigger cannot be used, drops and pastes are ignored, and nothing is submitted."
    )

    upload_id: Var[str] = field(
        doc="The id of a Reflex upload to hand the files to, as `rx.upload` does: `rx.upload_files(upload_id=...)` then uploads them, and `rx.selected_files(...)` lists their names."
    )

    on_value_change: EventHandler[with_details(files_event)] = field(
        doc="Fired when files are added or removed, with the files it holds: each a dict of `name`, `size`, `type` and `last_modified`."
    )

    on_reject: EventHandler[rejections_event] = field(
        doc="Fired when files fail the checks, with a dict for each: the `file`, described as `on_value_change` describes it, and its `reasons`."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the file input, which hands its files to an upload and its size to its triggers.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for trigger in descendants(self, FileInputTrigger, FileInputRoot):
            trigger._join(self)
        self._on_value_change: Var | None = None
        if self.upload_id is None:
            return
        upload = upload_file(self.upload_id)
        handler = self.event_triggers.pop("on_value_change", None)
        call = ""
        var_data = upload._get_all_var_data()
        if handler is not None:
            chain = LiteralVar.create(handler)
            call = f" ({chain!s})(value, details);"
            var_data = VarData.merge(var_data, chain._get_all_var_data())
        self._on_value_change = Var(
            f"((value, details) => {{ ({upload!s})(value);{call} }})",
            _var_data=var_data,
        )

    def _exclude_props(self) -> list[str]:
        """Keep the id of the upload off the file input: its change callback uses it.

        Returns:
            The props read as styles, and ``upload_id``.
        """
        return [*super()._exclude_props(), "upload_id"]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the file input, its upload's callback included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._on_value_change is not None:
            yield self._on_value_change

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the file input.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the callback that hands the files to the upload.
        """
        tag = super()._render(props)
        if self._on_value_change is None:
            return tag
        if self.upload_id is not None:
            # A page renders it: the app serves the endpoint of uploads. Not
            # on creation, which the API reference does to try a prop.
            Upload.is_used = True
        return tag.add_props(onValueChange=self._on_value_change)


class FileInputTrigger(SDKPart):
    """The button that opens the system's file picker: a button of Radix Themes."""

    library = _LIBRARY

    tag = "FileInputTrigger"

    styles: ClassVar[ComponentStyles] = BUTTON

    size: Var[Responsive[Literal["1", "2", "3", "4"]]] = field(
        doc='The size of the button: "1" - "4". Defaults to the size of its file input.'
    )

    variant: Var[LiteralVariant] = field(
        doc='The variant of the button: "classic" | "solid" | "soft" | "surface" | "outline" | "ghost". Defaults to "soft".'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="The accent color of the button.")

    high_contrast: Var[bool] = field(
        doc="Whether the button has a higher contrast against its background."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the button: "none" | "small" | "medium" | "large" | "full".'
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the trigger, a soft button unless it is given a variant.

        Args:
            *children: What the button shows.
            **props: The props of the button.

        Returns:
            The trigger.
        """
        props.setdefault("variant", "soft")
        return super().create(*children, **props)

    def _join(self, root: FileInputRoot) -> None:
        """Take the size of the file input, when the trigger has none of its own.

        Args:
            root: The file input.
        """
        if self.size is None and root.size is not None:
            self.size = root.size  # pyright: ignore[reportAttributeAccessIssue]
            self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class FileInputDropzone(SDKPart):
    """Takes the files dropped on it, or pasted while the focus is inside it."""

    library = _LIBRARY

    tag = "FileInputDropzone"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_DROPZONE

    target: Var[Literal["element", "document"]] = field(
        doc='Where it takes drops: "element", itself, or "document", anywhere on the page, so it can be an overlay of the whole page while files are over the window.'
    )

    paste_target: Var[str] = field(
        doc='Where else it takes pasted files from, beside itself while it has the focus: "document", or a CSS selector, such as the one of a text area. Pasted text is left alone.'
    )


class FileInputList(SDKPart):
    """The files, as a list: its children render once for each file."""

    library = _LIBRARY

    tag = "FileInputList"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_LIST


class FileInputItemRemove(SDKPart):
    """Removes the file of its item: a ghost icon button of Radix Themes, named for the file."""

    library = _LIBRARY

    tag = "FileInputItemRemove"

    styles: ClassVar[ComponentStyles] = ICON_BUTTON

    size: Var[Responsive[Literal["1", "2", "3", "4"]]] = field(
        doc='The size of the button: "1" - "4". Defaults to "1".'
    )

    variant: Var[LiteralVariant] = field(
        doc='The variant of the button: "classic" | "solid" | "soft" | "surface" | "outline" | "ghost". Defaults to "ghost".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the button. Defaults to gray."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the button has a higher contrast against its background."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the button: "none" | "small" | "medium" | "large" | "full".'
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, a cross unless it is given children.

        Args:
            *children: What the button shows.
            **props: The props of the button.

        Returns:
            The button.
        """
        props.setdefault("size", "1")
        props.setdefault("variant", "ghost")
        props.setdefault("color_scheme", "gray")
        return super().create(*(children or (_icon("cross"),)), **props)


def file_name() -> Component:
    """Show the name of the file of the item it is in.

    Returns:
        The name, such as ``report.pdf``.
    """
    return state_text(f"{_ITEM}.file.name")


def file_size() -> Component:
    """Show the size of the file of the item it is in, for people.

    Returns:
        The size in the language of the page, such as ``1.5 kB``.
    """
    format_size = ImportVar(tag="formatFileSize", alias="UISDKformatFileSize")
    return Bare.create(
        Var(
            f"UISDKformatFileSize({_ITEM}.file.size)",
            _var_type=str,
            _var_data=VarData(imports={_LIBRARY: [format_size]}),
        )
    )


def file_type() -> Component:
    """Show the MIME type of the file of the item it is in.

    Returns:
        The type, such as ``application/pdf``, or nothing when the browser
        does not know it.
    """
    return state_text(f"{_ITEM}.file.type")


class FileInputName(UIComponent):
    """The name of a file in the default row of an item, cut short with an ellipsis."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_NAME

    _named_as: ClassVar[str | None] = "file_input.item"


class FileInputSize(UIComponent):
    """The size of a file in the default row of an item."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_SIZE

    _named_as: ClassVar[str | None] = "file_input.item"


class FileInputItem(SDKPart):
    """One file of the list. Its children read the file through ``file_name``, ``file_size`` and ``file_type``."""

    library = _LIBRARY

    tag = "FileInputItem"

    styles: ClassVar[ComponentStyles] = FILE_INPUT_ITEM

    _valid_parents: ClassVar[list[str]] = ["FileInputList"]

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create an item, which renders its children for the file it shows.

        Args:
            *children: What the item shows. Without children, a file icon,
                the name, the size and a button that removes the file.
            **props: The props of the item.

        Returns:
            The item.
        """
        if not children:
            children = (
                _icon("file"),
                FileInputName.create(file_name()),
                FileInputSize.create(file_size()),
                FileInputItemRemove.create(),
            )
        owner = cls._display_name()  # pyright: ignore[reportAttributeAccessIssue]
        return super().create(
            state_child(_ITEM, *children, owner=owner, reads="file"), **props
        )


class HighLevelFileInput(FileInputRoot):
    """A file input with a drop zone, a trigger in it and the list of its files."""

    label: Var[str] = field(doc="What the drop zone says.")

    trigger_label: Var[str] = field(doc="What the trigger says.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a file input with the parts most uses need.

        Args:
            *children: More children, after the list of files.
            **props: The props of the file input, and ``label`` and
                ``trigger_label``.

        Returns:
            The file input.
        """
        label = props.pop("label", "Drag files here, or paste them")
        trigger_label = props.pop("trigger_label", "Browse files")
        return FileInputRoot.create(
            FileInputDropzone.create(
                _icon("upload"),
                elements.span(label),
                FileInputTrigger.create(trigger_label),
            ),
            FileInputList.create(FileInputItem.create()),
            *children,
            **props,
        )


class FileInput(ComponentNamespace):
    """Choose, drop or paste files, check them, and submit or upload them."""

    root = staticmethod(FileInputRoot.create)
    trigger = staticmethod(FileInputTrigger.create)
    dropzone = staticmethod(FileInputDropzone.create)
    list = staticmethod(FileInputList.create)
    item = staticmethod(FileInputItem.create)
    item_remove = staticmethod(FileInputItemRemove.create)
    file_name = staticmethod(file_name)
    file_size = staticmethod(file_size)
    file_type = staticmethod(file_type)
    __call__ = staticmethod(HighLevelFileInput.create)


file_input = FileInput()
