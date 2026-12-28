"""A file upload component."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, ClassVar

from reflex_base.components.component import (
    Component,
    ComponentNamespace,
    MemoizationLeaf,
    field,
)
from reflex_base.components.memoize_helpers import get_memoized_event_triggers
from reflex_base.components.state_context import get_event_app_wraps
from reflex_base.constants import Dirs, Endpoint
from reflex_base.constants.compiler import Imports
from reflex_base.environment import environment
from reflex_base.event import (
    CallableEventSpec,
    EventChain,
    EventHandler,
    EventSpec,
    call_event_fn,
    call_event_handler,
    parse_args_spec,
    passthrough_event_spec,
    run_script,
    upload_files,
)
from reflex_base.style import Style
from reflex_base.utils import format
from reflex_base.utils.exceptions import ConfigError
from reflex_base.vars import VarData
from reflex_base.vars.base import Var, get_unique_variable_name
from reflex_base.vars.function import FunctionVar
from reflex_base.vars.object import ObjectVar
from reflex_base.vars.sequence import ArrayVar, BackendEndpointVar, LiteralStringVar
from reflex_components_sonner.toast import toast

from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core._upload import UploadChunkIterator, UploadFile
from reflex_components_core.core.cond import cond
from reflex_components_core.el.elements.forms import Input
from reflex_components_core.el.elements.typography import Div

DEFAULT_UPLOAD_ID: str = "default"


def get_upload_files_context_var_data() -> VarData:
    """Build the VarData for vars reading the upload-files React context.

    Defined as a function (not a module-level value) because it references
    ``UploadFilesProvider``, which is declared further down in this module.
    Returns a fresh instance per call so render-cache state can't leak
    across compile runs via ``copy.deepcopy``.

    Returns:
        A new VarData carrying the upload-context import, hook, and the
        ``UploadFilesProvider`` app_wrap declaration.
    """
    return VarData(
        imports={
            "react": "useContext",
            f"$/{Dirs.CONTEXTS_PATH}": "UploadFilesContext",
        },
        hooks={
            "const [filesById, setFilesById] = useContext(UploadFilesContext);": None,
        },
        app_wraps=((5, UploadFilesProvider.create()),),
    )


def upload_file(id_: str | Var[str] = DEFAULT_UPLOAD_ID) -> Var:
    """Get the file upload drop trigger.

    This var is passed to the dropzone component to update the file list when a
    drop occurs.

    Args:
        id_: The id of the upload to get the drop trigger for.

    Returns:
        A var referencing the file upload drop trigger.
    """
    id_var = LiteralStringVar.create(id_) if not isinstance(id_, Var) else id_
    var_name = f"""e => setFilesById(filesById => {{
    const updatedFilesById = Object.assign({{}}, filesById);
    updatedFilesById[{id_var!s}] = e;
    return updatedFilesById;
  }})
    """

    return Var(
        _js_expr=var_name,
        _var_type=EventChain,
        _var_data=VarData.merge(
            get_upload_files_context_var_data(), id_var._get_all_var_data()
        ),
    )


def selected_files(id_: str | Var[str] = DEFAULT_UPLOAD_ID) -> Var:
    """Get the list of selected files.

    Args:
        id_: The id of the upload to get the selected files for.

    Returns:
        A var referencing the list of selected file paths.
    """
    id_var = LiteralStringVar.create(id_) if not isinstance(id_, Var) else id_
    return Var(
        _js_expr=f"(filesById[{id_var!s}] ? filesById[{id_var!s}].map((f) => f.name) : [])",
        _var_type=list[str],
        _var_data=VarData.merge(
            get_upload_files_context_var_data(), id_var._get_all_var_data()
        ),
    ).guess_type()


@CallableEventSpec
def clear_selected_files(id_: str = DEFAULT_UPLOAD_ID) -> EventSpec:
    """Clear the list of selected files.

    Args:
        id_: The id of the upload to clear.

    Returns:
        An event spec that clears the list of selected files when triggered.
    """
    # UploadFilesProvider assigns a special function to clear selected files
    # into the shared global refs object to make it accessible outside a React
    # component via `run_script` (otherwise backend could never clear files).
    return run_script(Var("__clear_selected_files")._as_ref().to(FunctionVar).call(id_))


def cancel_upload(upload_id: str) -> EventSpec:
    """Cancel an upload.

    Args:
        upload_id: The id of the upload to cancel.

    Returns:
        An event spec that cancels the upload when triggered.
    """
    controller = Var(f"__upload_controllers_{upload_id}")._as_ref()
    return run_script(f"{controller}?.abort()")


def _require_upload_endpoint(api: str) -> None:
    """Mark the app as using uploads, unless ``UploadPlugin`` is disabled.

    Args:
        api: The upload API the app calls, as the error names it.

    Raises:
        ConfigError: If ``UploadPlugin`` is in ``disable_plugins``.
    """
    # Inline: the plugin module imports this one for the Upload component.
    from reflex_components_core.plugin import _upload_plugin_disabled

    if _upload_plugin_disabled():
        msg = (
            f"{api} needs the upload endpoint, /_upload, but UploadPlugin is in "
            f"disable_plugins. Remove the {api} call, or remove UploadPlugin from "
            "disable_plugins."
        )
        raise ConfigError(msg)
    Upload.is_used = True


def get_upload_dir() -> Path:
    """Get the directory where uploaded files are stored.

    Returns:
        The directory where uploaded files are stored.
    """
    Upload.is_used = True

    uploaded_files_dir = environment.REFLEX_UPLOADED_FILES_DIR.get()
    uploaded_files_dir.mkdir(parents=True, exist_ok=True)
    return uploaded_files_dir


uploaded_files_url_prefix = BackendEndpointVar.create(Endpoint.UPLOAD)


def get_upload_url(file_path: str | Var[str]) -> Var[str]:
    """Get the URL of an uploaded file.

    The characters that would end the path of the URL ("#" and "?"), or be read
    as an escape in it ("%"), are escaped. The browser escapes the others.

    Args:
        file_path: The path of the uploaded file.

    Returns:
        The URL of the uploaded file to be rendered from the frontend (as a str-encoded Var).
    """
    _require_upload_endpoint("rx.get_upload_url")

    path = f"/{file_path}"
    if isinstance(file_path, Var):
        path = Var.create(path)
    # "%" goes first, so the escapes of the others are not escaped again.
    for char, escape in (("%", "%25"), ("#", "%23"), ("?", "%3F")):
        path = path.replace(char, escape)
    return Var.create(f"{uploaded_files_url_prefix}{path}")


_on_drop_spec = passthrough_event_spec(list[UploadFile])
_on_drop_args_spec = (
    _on_drop_spec,
    passthrough_event_spec(UploadChunkIterator),
)
_on_drop_rejected_spec = passthrough_event_spec(list[dict[str, Any]])
_UPLOAD_FILES_CLIENT_HANDLER = "uploadFiles"


def _default_drop_rejected(rejected_files: ArrayVar[list[dict[str, Any]]]) -> EventSpec:
    """Event handler for showing a toast with rejected file info.

    Args:
        rejected_files: The files that were rejected.

    Returns:
        An event spec that shows a toast with the rejected file info when triggered.
    """

    def _format_rejected_file_record(rf: ObjectVar[dict[str, Any]]) -> str:
        rf = rf.to(ObjectVar, dict[str, dict[str, Any]])
        file = rf["file"].to(ObjectVar, dict[str, Any])
        errors = rf["errors"].to(ArrayVar, list[dict[str, Any]])
        return f"{file['path']}: {errors.map(lambda kv: kv['message']).join(', ')}"  # noqa: FURB118

    return toast.error(
        title="Files not Accepted",
        description=rejected_files
        .to(ArrayVar)
        .map(_format_rejected_file_record)
        .join("\n\n"),
        close_button=True,
        style={"white_space": "pre-line"},
    )


class UploadFilesProvider(Component):
    """AppWrap component that provides a dict of selected files by ID via useContext."""

    library = f"$/{Dirs.CONTEXTS_PATH}"
    tag = "UploadFilesProvider"


class GhostUpload(Fragment):
    """A ghost upload component."""

    # Fired when files are dropped.
    on_drop: EventHandler[_on_drop_args_spec]

    on_drop_rejected: EventHandler[_on_drop_rejected_spec] = field(
        doc="Fired when dropped files do not meet the specified criteria."
    )


class Upload(MemoizationLeaf):
    """A file upload component."""

    # Held at 17.0.0: 18.x removes the bundled MIME fallback table; 19.x partially
    # accepts batches over max_files instead of rejecting them. Preserve rx.upload
    # behavior until these changes have a compatibility path. The outdated check
    # cannot see this pin (the docs app does not install react-dropzone).
    library = "react-dropzone@17.0.0"

    tag = ""

    accept: Var[dict[str, Sequence] | None] = field(
        doc="The list of accepted file types. This should be a dictionary of MIME types as keys and array of file formats as values. supported MIME types: https://developer.mozilla.org/en-US/docs/Web/HTTP/Basics_of_HTTP/MIME_types/Common_types"
    )

    disabled: Var[bool] = field(doc="Whether the dropzone is disabled.")

    max_files: Var[int] = field(doc="The maximum number of files that can be uploaded.")

    max_size: Var[int] = field(
        doc="The maximum file size (bytes) that can be uploaded."
    )

    min_size: Var[int] = field(
        doc="The minimum file size (bytes) that can be uploaded."
    )

    multiple: Var[bool] = field(doc="Whether to allow multiple files to be uploaded.")

    no_click: Var[bool] = field(doc="Whether to disable click to upload.")

    no_drag: Var[bool] = field(doc="Whether to disable drag and drop.")

    no_keyboard: Var[bool] = field(
        doc="Whether to disable using the space/enter keys to upload."
    )

    # Marked True when any Upload component is created.
    is_used: ClassVar[bool] = False

    # Fired when files are dropped.
    on_drop: EventHandler[_on_drop_args_spec]

    on_drop_rejected: EventHandler[_on_drop_rejected_spec] = field(
        doc="Fired when dropped files do not meet the specified criteria."
    )

    drag_active_style: Style | None = field(
        doc="Style rules to apply when actively dragging.",
        default=None,
        is_javascript_property=False,
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create an upload component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The upload component.
        """
        _require_upload_endpoint("rx.upload")
        # A subclass reads its own flag, so set it too.
        cls.is_used = True

        props.setdefault("multiple", True)

        # Apply the default classname
        given_class_name = props.pop("class_name", [])
        if isinstance(given_class_name, str):
            given_class_name = [given_class_name]
        props["class_name"] = ["rx-Upload", *given_class_name]

        # get only upload component props
        supported_props = set(cls.get_props()) | {"on_drop"}
        upload_props = {
            key: value for key, value in props.items() if key in supported_props
        }

        # Create the component.
        upload_props["id"] = upload_id = props.get("id", DEFAULT_UPLOAD_ID)

        if upload_props.get("on_drop") is None:
            # If on_drop is not provided, save files to be uploaded later.
            upload_props["on_drop"] = upload_file(upload_id)
        else:
            on_drop = (
                [on_drop_prop]
                if not isinstance(on_drop_prop := upload_props["on_drop"], Sequence)
                else list(on_drop_prop)
            )
            for ix, event in enumerate(on_drop):
                if isinstance(event, EventHandler):
                    event = event(upload_files(upload_id))
                if isinstance(event, EventSpec):
                    if event.client_handler_name != _UPLOAD_FILES_CLIENT_HANDLER:
                        # Call the lambda to get the event chain.
                        event = call_event_handler(event, _on_drop_args_spec)
                elif isinstance(event, Callable):
                    # Call the lambda to get the event chain.
                    event = call_event_fn(event, _on_drop_args_spec)
                if isinstance(event, EventSpec):
                    # Update the provided args for direct use with on_drop.
                    event = event.with_args(
                        args=tuple(
                            cls._update_arg_tuple_for_on_drop(arg_value)
                            for arg_value in event.args
                        ),
                    )
                on_drop[ix] = event
            upload_props["on_drop"] = on_drop

        if upload_props.get("on_drop_rejected") is None:
            # If on_drop_rejected is not provided, show an error toast.
            upload_props["on_drop_rejected"] = _default_drop_rejected

        input_props_unique_name = get_unique_variable_name()
        root_props_unique_name = get_unique_variable_name()
        is_drag_active_unique_name = get_unique_variable_name()
        drag_active_css_class_unique_name = get_unique_variable_name() + "-drag-active"

        # Handle special style when dragging over the drop zone.
        if "drag_active_style" in props:
            props.setdefault("style", Style())[
                f"&:where(.{drag_active_css_class_unique_name})"
            ] = props.pop("drag_active_style")
            props["class_name"].append(
                cond(
                    Var(is_drag_active_unique_name),
                    drag_active_css_class_unique_name,
                    "",
                ),
            )

        event_triggers = get_memoized_event_triggers(
            GhostUpload.create(
                on_drop=upload_props["on_drop"],
                on_drop_rejected=upload_props["on_drop_rejected"],
            )
        )
        upload_props.update(event_triggers)

        upload_props = {
            format.to_camel_case(key): value for key, value in upload_props.items()
        }

        use_dropzone_arguments = Var.create(upload_props)

        left_side = (
            "const { "
            f"getRootProps: {root_props_unique_name}, "
            f"getInputProps: {input_props_unique_name}, "
            f"isDragActive: {is_drag_active_unique_name}"
            "}"
        )
        right_side = f"useDropzone({use_dropzone_arguments!s})"

        var_data = VarData.merge(
            VarData(
                imports=Imports.EVENTS,
                app_wraps=get_event_app_wraps(),
            ),
            use_dropzone_arguments._get_all_var_data(),
            VarData(
                hooks={
                    f"{left_side} = {right_side};": None,
                },
                imports={
                    "react-dropzone": "useDropzone",
                    **Imports.EVENTS,
                },
            ),
        )

        # The file input to use.
        upload = Input.create(type="file")
        upload.special_props = [
            Var(
                _js_expr=f"{input_props_unique_name}()",
                _var_type=None,
                _var_data=var_data,
            )
        ]

        # The dropzone to use.
        zone = Div.create(
            upload,
            *children,
            **{k: v for k, v in props.items() if k not in supported_props},
        )
        zone.special_props = [
            Var(
                _js_expr=f"{root_props_unique_name}()",
                _var_type=None,
                _var_data=var_data,
            )
        ]

        return super().create(
            zone,
        )

    @classmethod
    def _update_arg_tuple_for_on_drop(cls, arg_value: tuple[Var, Var]):
        """Helper to update caller-provided EventSpec args for direct use with on_drop.

        Args:
            arg_value: The arg tuple to update (if necessary).

        Returns:
            The updated arg_value tuple when arg is "files", otherwise the original arg_value.
        """
        if arg_value[0]._js_expr == "files":
            placeholders, _ = parse_args_spec(_on_drop_spec)
            placeholder = placeholders[0]
            return (arg_value[0], placeholder)
        return arg_value


class StyledUpload(Upload):
    """The styled Upload Component."""

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the styled upload component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The styled upload component.
        """
        # Set default props.
        props.setdefault("border", "1px dashed var(--accent-12)")
        props.setdefault("padding", "5em")
        props.setdefault("textAlign", "center")

        return super().create(
            *children,
            **props,
        )


class UploadNamespace(ComponentNamespace):
    """Upload component namespace."""

    root = Upload.create
    __call__ = StyledUpload.create


upload = UploadNamespace()
