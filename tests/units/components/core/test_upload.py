import asyncio
import io
import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import pytest
from reflex_base import constants
from reflex_base.event import (
    Event,
    EventChain,
    EventHandler,
    EventSpec,
    parse_args_spec,
)
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.utils.exceptions import BackendVarFormatError, ConfigError
from reflex_base.utils.imports import ImportVar
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core._upload import (
    UPLOAD_EVENT_ARGS_FIELD,
    UploadChunk,
    UploadChunkIterator,
    _buffered_upload_args,
    _decode_event_args,
    _decode_form_text,
    _sanitize_upload_filename,
    _upload_buffered_file,
    _upload_file_from_starlette,
    _UploadChunkMultipartParser,
    upload,
)
from reflex_components_core.core.upload import (
    GhostUpload,
    StyledUpload,
    Upload,
    UploadNamespace,
    _on_drop_spec,  # pyright: ignore [reportAttributeAccessIssue]
    cancel_upload,
    get_upload_url,
)
from starlette.applications import Starlette
from starlette.datastructures import FormData, Headers
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.testclient import TestClient

import reflex as rx
from reflex import event
from reflex.state import BaseState, State


class UploadStateTest(State):
    """Test upload state."""

    @event
    def drop_handler(self, files: Any):
        """Handle the drop event.

        Args:
            files: The files dropped.
        """

    @event
    def not_drop_handler(self, not_files: Any):
        """Handle the drop event without defining the files argument.

        Args:
            not_files: The files dropped.
        """

    @event
    async def upload_alias_handler(self, uploads: list[rx.UploadFile]):
        """Handle uploaded files with a non-default parameter name."""

    @event
    async def upload_with_field(self, files: list[rx.UploadFile], field: str):
        """Handle uploaded files for a specific field."""

    @event
    async def upload_with_reserved_arg(
        self, files: list[rx.UploadFile], upload_id: str
    ):
        """Handle uploaded files with a bound arg that shadows a reserved key."""

    @event
    def upload_progress(self, progress: dict, label: str):
        """Handle the progress of an upload.

        Args:
            progress: The progress of the upload.
            label: The label of the upload.
        """

    @event
    def upload_over(self):
        """Handle the end of an upload."""

    @event
    def upload_failed(self, error: rx.event.UploadErrorInfo, label: str):
        """Handle a failed upload.

        Args:
            error: Why the upload failed.
            label: The label of the upload.
        """


class UploadLabelStateTest(State):
    """Test state whose var the upload triggers pass on."""

    label: rx.Field[str] = rx.field("")


class StreamingUploadStateTest(State):
    """Test state for streaming uploads."""

    @event(background=True)
    async def chunk_drop_handler(self, chunk_iter: rx.UploadChunkIterator):
        """Handle streamed upload chunks."""

    @event(background=True)
    async def chunk_upload_alias_handler(self, stream: rx.UploadChunkIterator):
        """Handle streamed upload chunks with a non-default parameter name."""

    async def chunk_drop_handler_not_background(
        self, chunk_iter: rx.UploadChunkIterator
    ):
        """Invalid handler used to validate background-task requirement."""

    @event(background=True)
    async def chunk_drop_handler_missing_annotation(self, chunk_iter):
        """Invalid handler missing the UploadChunkIterator annotation."""


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
@pytest.mark.parametrize("authorization", ["owned", "foreign", "anonymous"])
async def test_upload_session_authorization(
    monkeypatch: pytest.MonkeyPatch,
    streaming: bool,
    mode: str,
    authorization: str,
):
    """Upload requests validate before body reads and propagate their own session.

    Args:
        monkeypatch: Environment fixture.
        streaming: Whether to dispatch a streaming upload handler.
        mode: The authorization policy.
        authorization: The request session's relationship to the client token.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    codec = SessionTokenManager("upload", secrets=(b"s" * 32,))
    session = codec.create()
    token = codec.create_client_token(session)
    request_session = {
        "owned": session,
        "foreign": codec.create(),
        "anonymous": None,
    }[authorization]
    handler = (
        f"{StreamingUploadStateTest.get_full_name()}.chunk_drop_handler"
        if streaming
        else f"{UploadStateTest.get_full_name()}.upload_alias_handler"
    )
    body = (
        b'--upload\r\nContent-Disposition: form-data; name="files"; filename="test.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\ncontent\r\n--upload--\r\n"
    )
    receive = AsyncMock(
        return_value={"type": "http.request", "body": body, "more_body": False}
    )
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "asgi": {"spec_version": "2.4"},
            "headers": [
                (b"reflex-client-token", token.encode()),
                (b"reflex-event-handler", handler.encode()),
                (b"content-type", b"multipart/form-data; boundary=upload"),
            ],
            "reflex.session": request_session,
        },
        receive=receive,
    )
    dispatched = []
    tasks = []

    async def buffered(client_token, event, *, session_token):  # noqa: RUF029
        """Record the request identity forwarded to the buffered event stream.

        Args:
            client_token: The upload's client token.
            event: The upload event.
            session_token: The authorizing request session.

        Yields:
            An empty state delta.
        """
        dispatched.append((client_token, session_token))
        yield {}

    async def enqueue(client_token, event, *, session_token):  # noqa: RUF029
        """Drain streamed chunks and record the dispatch context.

        Args:
            client_token: The upload's client token.
            event: The upload event.
            session_token: The authorizing request session.

        Returns:
            The background upload task.
        """
        dispatched.append((client_token, session_token))

        async def consume():
            """Drain all chunks so the multipart parser can finish."""
            async for _ in event.payload["chunk_iter"]:
                pass

        task = asyncio.create_task(consume())
        tasks.append(task)
        return task

    app = Mock(
        event_processor=Mock(
            enqueue=AsyncMock(side_effect=enqueue), enqueue_stream_delta=buffered
        )
    )
    root = EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=Mock(),
        enqueue_impl=AsyncMock(),
    )
    with root:
        if mode == "enforce" and authorization != "owned":
            with pytest.raises(HTTPException) as error:
                await upload(app)(request)
            assert error.value.status_code == 403
            receive.assert_not_awaited()
            app.event_processor.enqueue.assert_not_awaited()
            assert dispatched == []
        else:
            response = await upload(app)(request)
            await response(request.scope, receive, AsyncMock())
            if tasks:
                await asyncio.gather(*tasks)
            assert dispatched == [(token, request_session)]
    assert not app.state_manager.mock_calls


def test_cancel_upload():
    spec = cancel_upload("foo_id")
    assert isinstance(spec, EventSpec)


def test_get_upload_url():
    url = get_upload_url("foo_file")
    assert str(url) == '(getBackendURL(env.UPLOAD)+"/foo_file")'
    assert url._get_all_var_data() == VarData(
        imports={
            "$/utils/state": [ImportVar(tag="getBackendURL")],
            "$/env.json": [ImportVar(tag="env", is_default=True)],
        }
    )


def _backend_handler_downloads() -> list[Event]:
    """The events of a backend handler that downloads uploaded files.

    Returns:
        The events, built in the active EventContext, if any.
    """
    return Event.from_event_type([
        *(
            rx.download(url=get_upload_url(name))
            for name in ["a.txt", "dir/b c.txt", '"+alert(1)+"', "\u00fc\u2028x"]
        ),
        rx.download(url=get_upload_url("a.txt").to(str) + "?v=2"),
        rx.download(url=Var.create(f"{get_upload_url('a.txt')}?v=2")),
        rx.redirect(get_upload_url("a.txt")),
        rx.redirect(f"{get_upload_url('a.txt')}?v=2"),
        rx.download(url=get_upload_url("a.txt").to(str)),
    ])


def _payload_urls(events: list[Event]) -> list[str]:
    """Get the url each download or redirect event carries.

    Args:
        events: The events a handler returned.

    Returns:
        The ``url`` of each download and the ``path`` of each redirect.
    """
    return [
        event.payload["url" if "url" in event.payload else "path"] for event in events
    ]


@pytest.mark.parametrize(
    "backend_url", ["https://app.example.com/api/", "http://10.0.0.5:8000/"]
)
def test_upload_url_from_backend_handler_resolves_to_backend_url(backend_url: str):
    """A handler's upload url resolves against the backend url its page reached."""
    with EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=Mock(),
        enqueue_impl=AsyncMock(),
        router_data={constants.RouteVar.BACKEND_URL: backend_url},
    ):
        events = _backend_handler_downloads()

    upload_url = f"{backend_url}_upload"
    assert _payload_urls(events) == [
        f"{upload_url}/a.txt",
        f"{upload_url}/dir/b c.txt",
        f'{upload_url}/"+alert(1)+"',
        f"{upload_url}/\u00fc\u2028x",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt",
    ]


@pytest.mark.parametrize("router_data", [None, {}, {"backend_url": ""}])
def test_upload_url_from_backend_handler_without_backend_url(
    router_data: dict[str, str] | None,
):
    """Without a reported backend url, a handler's upload url is the configured one.

    Args:
        router_data: The router data of the active EventContext, None for none.
    """
    if router_data is None:
        events = _backend_handler_downloads()
    else:
        with EventContext(
            token="",
            session_token=SessionToken.SYSTEM,
            state_manager=Mock(),
            enqueue_impl=AsyncMock(),
            router_data=router_data,
        ):
            events = _backend_handler_downloads()

    upload_url = constants.Endpoint.UPLOAD.get_url()
    assert _payload_urls(events) == [
        f"{upload_url}/a.txt",
        f"{upload_url}/dir/b c.txt",
        f'{upload_url}/"+alert(1)+"',
        f"{upload_url}/\u00fc\u2028x",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt",
        f"{upload_url}/a.txt?v=2",
        f"{upload_url}/a.txt",
    ]


def test_upload_url_in_a_script_stays_frontend_source():
    """A script argument is code, so its upload url is left for the browser."""
    with EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=Mock(),
        enqueue_impl=AsyncMock(),
        router_data={constants.RouteVar.BACKEND_URL: "https://app.example.com/"},
    ):
        events = Event.from_event_type([
            rx.call_script(get_upload_url("a.txt")),
            rx.call_function(get_upload_url("a.txt")),
        ])
    assert [event.payload for event in events] == [
        {"javascript_code": '(getBackendURL(env.UPLOAD)+"/a.txt")', "callback": None},
        {"function": '(getBackendURL(env.UPLOAD)+"/a.txt")', "callback": None},
    ]


def test_upload_url_of_a_frontend_var_stays_frontend_source():
    """An upload url built on a frontend-only var cannot resolve on the backend."""
    events = Event.from_event_type(
        rx.download(url=get_upload_url(Var(_js_expr="name").to(str)))
    )
    assert events[0].payload["url"] == '(getBackendURL(env.UPLOAD)+"/"+name)'


class BackendUploadUrlState(BaseState):
    """A state with a backend var, for get_upload_url misuse tests."""

    _file: str = "a.txt"


def test_get_upload_url_backend_var_raises_format_error():
    """A backend var passed as the file path raises the backend var format error."""
    with pytest.raises(
        BackendVarFormatError,
        match=r"Backend var 'BackendUploadUrlState\._file' exists only",
    ):
        get_upload_url(BackendUploadUrlState._file)  # pyright: ignore[reportArgumentType]


def test__on_drop_spec():
    assert isinstance(_on_drop_spec(LiteralVar.create([])), tuple)


@pytest.mark.parametrize("component", [Upload, GhostUpload])
def test_on_drop_rejected_uses_file_rejection_payload_spec(component):
    rejected_spec = component.get_event_triggers()["on_drop_rejected"]
    placeholders, _ = parse_args_spec(rejected_spec)

    assert placeholders[0]._var_type == list[dict[str, Any]]


def test_upload_files_chunk_requires_background():
    with pytest.raises(TypeError) as err:
        event.resolve_upload_chunk_handler_param(
            cast(
                EventHandler, StreamingUploadStateTest.chunk_drop_handler_not_background
            )
        )

    assert (
        err.value.args[0]
        == "@rx.event(background=True) is required for upload_files_chunk handler "
        f"`{StreamingUploadStateTest.get_full_name()}.chunk_drop_handler_not_background`."
    )


def test_upload_files_chunk_requires_iterator_annotation():
    with pytest.raises(ValueError) as err:
        event.resolve_upload_chunk_handler_param(
            cast(
                EventHandler,
                StreamingUploadStateTest.chunk_drop_handler_missing_annotation,
            )
        )

    assert (
        err.value.args[0]
        == f"`{StreamingUploadStateTest.get_full_name()}.chunk_drop_handler_missing_annotation` "
        "handler should have a parameter annotated as rx.UploadChunkIterator"
    )


@pytest.mark.parametrize(
    ("api", "call"),
    [
        ("rx.upload", lambda: rx.upload(id="upload")),
        ("rx.upload", lambda: rx.upload.root(id="upload")),
        ("rx.get_upload_url", lambda: rx.get_upload_url("file.png")),
    ],
    ids=["upload", "upload-root", "get_upload_url"],
)
@pytest.mark.usefixtures("clean_registration_context")
def test_an_upload_api_needing_the_endpoint_refuses_a_disabled_upload_plugin(
    mocker, monkeypatch: pytest.MonkeyPatch, api: str, call
):
    """With UploadPlugin disabled, building uploads into a page raises where it happens.

    Args:
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
        api: The upload API the error names.
        call: Calls that API.
    """
    conf = rx.Config(app_name="testing", disable_plugins=[rx.plugins.UploadPlugin])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    monkeypatch.setattr(Upload, "is_used", False)

    with pytest.raises(ConfigError) as error:
        call()

    assert str(error.value) == (
        f"{api} needs the upload endpoint, /_upload, but UploadPlugin is in "
        f"disable_plugins. Remove the {api} call, or remove UploadPlugin from "
        "disable_plugins."
    )
    assert Upload.is_used is False


@pytest.mark.usefixtures("clean_registration_context")
def test_get_upload_dir_works_with_upload_plugin_disabled(
    tmp_path: Path, mocker, monkeypatch: pytest.MonkeyPatch
):
    """``rx.get_upload_dir`` is a directory on the backend, needing no endpoint.

    Args:
        tmp_path: The uploaded files directory.
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
    """
    conf = rx.Config(app_name="testing", disable_plugins=[rx.plugins.UploadPlugin])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    monkeypatch.setenv("REFLEX_UPLOADED_FILES_DIR", str(tmp_path))
    monkeypatch.setattr(Upload, "is_used", False)

    assert rx.get_upload_dir() == tmp_path


def test_upload_create():
    up_comp_1 = Upload.create()
    assert isinstance(up_comp_1, Upload)
    assert up_comp_1.is_used

    # reset is_used
    Upload.is_used = False

    up_comp_2 = Upload.create(
        id="foo_id",
        on_drop=UploadStateTest.drop_handler([]),
    )
    assert isinstance(up_comp_2, Upload)
    assert up_comp_2.is_used

    # reset is_used
    Upload.is_used = False

    up_comp_3 = Upload.create(
        id="foo_id",
        on_drop=UploadStateTest.drop_handler,
    )
    assert isinstance(up_comp_3, Upload)
    assert up_comp_3.is_used

    # reset is_used
    Upload.is_used = False

    up_comp_4 = Upload.create(
        id="foo_id",
        on_drop=UploadStateTest.not_drop_handler([]),
    )
    assert isinstance(up_comp_4, Upload)
    assert up_comp_4.is_used

    # reset is_used
    Upload.is_used = False

    up_comp_5 = Upload.create(
        id="foo_id",
        on_drop=StreamingUploadStateTest.chunk_drop_handler(
            rx.upload_files_chunk(upload_id="foo_id")  # pyright: ignore[reportArgumentType]
        ),
    )
    assert isinstance(up_comp_5, Upload)
    assert up_comp_5.is_used

    up_comp_6 = Upload.create(
        id="foo_id",
        on_drop=StreamingUploadStateTest.chunk_upload_alias_handler(
            rx.upload_files_chunk(upload_id="foo_id")  # pyright: ignore[reportArgumentType]
        ),
    )
    assert isinstance(up_comp_6, Upload)
    assert up_comp_6.is_used


def test_upload_button_handlers_allow_custom_param_names():
    legacy_button = rx.button(
        "Upload",
        on_click=UploadStateTest.upload_alias_handler(
            cast(Any, rx.upload_files(upload_id="foo_id"))
        ),
    )
    legacy_chain = cast(EventChain, legacy_button.event_triggers["on_click"])
    legacy_event = cast(EventSpec, legacy_chain.events[0])
    legacy_arg_names = [arg[0]._js_expr for arg in legacy_event.args]
    assert legacy_event.client_handler_name == "uploadFiles"
    assert legacy_arg_names[:3] == ["files", "uploads", "upload_param_name"]

    chunk_button = rx.button(
        "Upload",
        on_click=StreamingUploadStateTest.chunk_upload_alias_handler(
            rx.upload_files_chunk(upload_id="foo_id")  # pyright: ignore[reportArgumentType]
        ),
    )
    chunk_chain = cast(EventChain, chunk_button.event_triggers["on_click"])
    chunk_event = cast(EventSpec, chunk_chain.events[0])
    chunk_arg_names = [arg[0]._js_expr for arg in chunk_event.args]
    assert chunk_event.client_handler_name == "uploadFiles"
    assert chunk_arg_names[:3] == ["files", "stream", "upload_param_name"]


def test_upload_files_event_spec_carries_upload_provider_app_wrap():
    """Upload button event specs carry UploadFilesProvider through VarData."""
    button = rx.button(
        "Upload",
        on_click=UploadStateTest.drop_handler(
            cast(Any, rx.upload_files(upload_id="foo_id"))
        ),
    )
    chain = cast(EventChain, button.event_triggers["on_click"])
    upload_event = cast(EventSpec, chain.events[0])

    var_data = VarData.merge(
        *(arg_value._get_all_var_data() for _, arg_value in upload_event.args)
    )

    assert var_data is not None
    assert any(
        priority == 5 and wrapper.tag == "UploadFilesProvider"
        for priority, wrapper in var_data.app_wraps
    )


@pytest.mark.parametrize("upload_id", [None, "", "custom-id"])
@pytest.mark.parametrize("streaming", [False, True])
def test_upload_files_event_uses_shared_selection(
    upload_id: str | None, streaming: bool
):
    """Upload callbacks can read selected files without a component context.

    Args:
        upload_id: Explicit upload ID or the default upload.
        streaming: Whether the handler receives streamed chunks.
    """
    upload = rx.upload_files_chunk if streaming else rx.upload_files
    handler = (
        StreamingUploadStateTest.chunk_upload_alias_handler
        if streaming
        else UploadStateTest.upload_alias_handler
    )
    spec = upload(upload_id=upload_id).as_event_spec(cast(EventHandler, handler))
    args = {str(name): value for name, value in spec.args}
    files = args["files"]
    expected_id = "default" if upload_id is None else upload_id
    assert str(files) == f'refs["__upload_files"]?.["{expected_id}"]'
    assert str(args["stream" if streaming else "uploads"]) == str(files)
    data = files._get_all_var_data()
    assert data is not None
    assert not data.hooks
    assert any(imp.tag == "refs" for imp in dict(data.imports)["$/utils/state"])


@pytest.mark.parametrize("streaming", [False, True], ids=["buffered", "streaming"])
@pytest.mark.parametrize(
    ("trigger", "handler", "param", "arg"),
    [
        ("on_upload_progress", UploadStateTest.upload_progress, "progress", "__prog"),
        ("on_upload_error", UploadStateTest.upload_failed, "error", "_ev_0"),
    ],
    ids=["progress", "error"],
)
def test_upload_files_trigger_keeps_the_hooks_of_its_events(
    streaming: bool, trigger: str, handler: Any, param: str, arg: str
):
    """A var in the event of an upload trigger reaches the page with its hooks.

    Args:
        streaming: Whether the handler receives streamed chunks.
        trigger: The name of the upload trigger.
        handler: The handler of the trigger.
        param: The handler's parameter for the payload of the trigger.
        arg: The frontend name of that payload.
    """
    upload = rx.upload_files_chunk if streaming else rx.upload_files
    upload_handler = (
        StreamingUploadStateTest.chunk_upload_alias_handler
        if streaming
        else UploadStateTest.upload_alias_handler
    )
    spec = upload(
        **cast(Any, {trigger: lambda info: handler(info, UploadLabelStateTest.label)})
    ).as_event_spec(cast(EventHandler, upload_handler))

    *_, (name, chain) = spec.args
    label = UploadLabelStateTest.label
    assert str(name) == trigger
    assert str(chain) == (
        f"(({arg}) => (addEvents([(ReflexEvent("
        f'"{UploadStateTest.get_full_name()}.{handler.fn.__name__}", '
        f'({{ ["{param}"] : {arg}, ["label"] : {label!s} }}), ({{  }})))], '
        f"[{arg}], ({{  }}))))"
    )
    data, label_data = chain._get_all_var_data(), label._get_all_var_data()
    assert data is not None
    assert label_data is not None
    assert data.hooks == label_data.hooks


def test_upload_files_trigger_queues_a_list_of_events():
    """An upload trigger takes several events, like the trigger of a component."""
    spec = rx.upload_files(
        on_upload_error=[UploadStateTest.upload_over, rx.toast.error("Upload failed.")]
    ).as_event_spec(cast(EventHandler, UploadStateTest.upload_alias_handler))

    *_, (name, chain) = spec.args
    assert str(name) == "on_upload_error"
    assert str(chain) == (
        "((_ev_0) => {(addEvents([(ReflexEvent("
        f'"{UploadStateTest.get_full_name()}.upload_over", ({{  }}), ({{  }})))], '
        "[_ev_0], ({  })));(addEvents([(ReflexEvent("
        '"_call_function", ({ ["function"] : '
        """(() => (refs['__toast']?.["error"]("Upload failed."))), """
        '["callback"] : null }), ({  })))], [_ev_0], ({  })));})'
    )


def test_upload_files_preserves_dynamic_id_metadata():
    """A dynamic upload ID retains its own imports and hooks."""
    id_data = VarData(
        imports={"$/upload-id": "useUploadId"},
        hooks={"const uploadId = useUploadId();": None},
    )
    upload_id = Var(_js_expr="uploadId", _var_type=str, _var_data=id_data).to(str)
    spec = rx.upload_files(upload_id=cast(Any, upload_id)).as_event_spec(
        cast(EventHandler, UploadStateTest.upload_alias_handler)
    )
    args = {str(name): value for name, value in spec.args}
    assert str(args["files"]) == 'refs["__upload_files"]?.[uploadId]'
    data = args["files"]._get_all_var_data()
    assert data is not None
    assert data.hooks == id_data.hooks
    assert dict(data.imports)["$/upload-id"] == dict(id_data.imports)["$/upload-id"]


# Matches UPLOAD_EVENT_ARG_NAMES_KEY in reflex_base.event and the web template.
# The constant isn't part of the module's public import surface (event/__init__.py
# proxies attribute access through EventNamespace), so it's mirrored here.
UPLOAD_EVENT_ARG_NAMES_KEY = "__reflex_event_arg_names"


def test_upload_files_preserves_bound_event_args():
    field = Var(_js_expr="field", _var_type=str)
    spec = cast(
        EventSpec,
        UploadStateTest.upload_with_field(
            cast(Any, rx.upload_files(upload_id="foo_id")),
            cast(Any, field),
        ),
    )
    arg_values = {arg[0]._js_expr: arg[1]._js_expr for arg in spec.args}

    # The bound arg stays a flat payload entry (keyed by its param name) and is
    # advertised in the manifest so the client knows to forward it.
    assert arg_values["field"] == "field"
    assert "field" in arg_values[UPLOAD_EVENT_ARG_NAMES_KEY]
    assert isinstance(Upload.create(id="foo_id", on_drop=spec), Upload)


def test_upload_files_multiple_upload_args_raises():
    from reflex_base.utils.exceptions import EventHandlerTypeError

    with pytest.raises(EventHandlerTypeError, match="multiple file upload arguments"):
        UploadStateTest.upload_with_field(
            cast(Any, rx.upload_files(upload_id="foo_id")),
            cast(Any, rx.upload_files(upload_id="bar_id")),
        )


def test_upload_files_bound_arg_reserved_name_raises():
    """A bound arg sharing a reserved upload key name is rejected at build time."""
    from reflex_base.utils.exceptions import EventHandlerTypeError

    with pytest.raises(EventHandlerTypeError, match="reserved upload argument"):
        UploadStateTest.upload_with_reserved_arg(
            cast(Any, rx.upload_files(upload_id="foo_id")),
            cast(Any, Var(_js_expr="some_id", _var_type=str)),
        )


def test_decode_event_args_decodes_json_object():
    assert _decode_event_args(json.dumps({"field": "value"})) == {"field": "value"}


def test_decode_event_args_missing_returns_empty():
    assert _decode_event_args(None) == {}
    assert _decode_event_args("") == {}


@pytest.mark.parametrize("encoded", ["[1, 2, 3]", '"foo"', "42", "null"])
def test_decode_event_args_non_object_raises(encoded):
    """A field encoding valid JSON that is not an object is a bad request."""
    with pytest.raises(HTTPException) as exc_info:
        _decode_event_args(encoded)
    assert exc_info.value.status_code == 400


def test_decode_event_args_malformed_json_raises():
    """A field that is not valid JSON is a bad request, not a 500."""
    with pytest.raises(HTTPException) as exc_info:
        _decode_event_args("{not json")
    assert exc_info.value.status_code == 400


def test_buffered_upload_args_decodes_text_field():
    form = FormData([(UPLOAD_EVENT_ARGS_FIELD, json.dumps({"field": "value"}))])
    assert _buffered_upload_args(form) == {"field": "value"}


def test_buffered_upload_args_missing_returns_empty():
    assert _buffered_upload_args(FormData([])) == {}


def test_buffered_upload_args_file_rejected():
    """A file smuggled under the args field name is a bad request, not no-args."""
    upload = StarletteUploadFile(file=io.BytesIO(b"{}"), filename="args.json")
    form = FormData([(UPLOAD_EVENT_ARGS_FIELD, upload)])
    with pytest.raises(HTTPException) as exc_info:
        _buffered_upload_args(form)
    assert exc_info.value.status_code == 400


@pytest.mark.parametrize(
    "files",
    [
        [("files", (None, b"hello"))],
        [("files", ("a.txt", b"data")), ("files", (None, b"hello"))],
    ],
    ids=["plain_field", "file_then_plain_field"],
)
def test_buffered_upload_files_part_without_filename_is_bad_request(
    files: list[tuple[str, tuple[str | None, bytes]]],
):
    """A ``files`` part sent as a plain form field is refused without echoing it.

    Args:
        files: The multipart parts of the request.
    """
    app = Mock()

    async def endpoint(request: Request) -> Response:
        """Run the buffered upload for a handler that takes ``files``.

        Args:
            request: The upload request.

        Returns:
            The upload response.
        """
        return await _upload_buffered_file(
            request,
            app,
            token="token",
            handler_name="handler",
            handler_upload_param=("files", list[rx.UploadFile]),
        )

    api = Starlette(routes=[Route("/_upload", endpoint, methods=["POST"])])
    with TestClient(api) as client:
        response = client.post("/_upload", files=files)

    assert (response.status_code, response.text) == (
        400,
        "Each files part must be a file.",
    )
    assert not app.mock_calls


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("plain.txt", "plain.txt"),
        ("../secret.txt", "secret.txt"),
        ("../../evil.txt", "evil.txt"),
        ("a b<>|.txt", "a b<>|.txt"),
        ("nested/path/report.csv", "nested/path/report.csv"),
        (r"..\secret.txt", "secret.txt"),
        (r"C:\Users\name\report.csv", "report.csv"),
        # A drive behind dot-only segments still roots the path on Win32.
        ("./C:/target/file.txt", "file.txt"),
        ("././C:/Windows/Temp/file.txt", "file.txt"),
        (". /D:/folder/file.txt", "file.txt"),
        ("../C:/folder/file.txt", "file.txt"),
        (r".\C:\target\file.txt", "file.txt"),
        ("C:relative_drive.txt", "relative_drive.txt"),
        ("./C:relative_drive.txt", "relative_drive.txt"),
        ("//server/share/file.txt", "file.txt"),
        ("a/C:/b/file.txt", "a/C_/b/file.txt"),
        # Only the leading segment can name a drive; a later colon is replaced.
        ("/folder/a:report.txt", "a_report.txt"),
        ("C:/folder/a:report.txt", "a_report.txt"),
        ("C:/.", "upload"),
        ("./C:", "upload"),
    ],
)
def test_upload_filename_sanitization_drops_path_segments(filename: str, expected: str):
    """Unsafe path segments are removed from uploaded filenames."""
    assert _sanitize_upload_filename(filename) == expected


@pytest.mark.parametrize(
    "filename",
    [
        "..",
        "./../.",
        "..\\",
        "/..",
        "/foo/..",
        "C:\\..",
        "..//..",
        "",
        ".",
        # Win32 strips trailing dots and spaces, so these navigate like ".." too.
        ".. ",
        ".. .",
        "C:\\.. ",
        "/foo/.. ",
        ".. /.. ",
        "...",
        "....",
        " ",
    ],
)
def test_upload_filename_sanitization_traversal_only_falls_back(filename: str):
    """Filenames whose segments are only dots and spaces get a safe fallback name."""
    assert _sanitize_upload_filename(filename) == "upload"


@pytest.mark.parametrize(
    "filename", ["\u2024\u2024", "\u2025\u2025", "a.", "a. ", " a ", ".hidden"]
)
def test_upload_filename_sanitization_keeps_dot_like_names(filename: str):
    """Dot-like names that are not traversal tokens are kept unchanged."""
    assert _sanitize_upload_filename(filename) == filename


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("notes.txt:hidden_stream", "notes.txt_hidden_stream"),
        ("dir:x/file.txt", "dir_x/file.txt"),
        ("bad\x00name.txt", "bad_name.txt"),
        ("ctrl\x07\x1fname\x7f.txt", "ctrl__name_.txt"),
        ("tab\tnew\nline.txt", "tab_new_line.txt"),
        ("CON", "_CON"),
        ("nul", "_nul"),
        ("NUL.txt", "_NUL.txt"),
        ("con .txt", "_con .txt"),
        ("Aux.tar.gz", "_Aux.tar.gz"),
        ("COM1.log", "_COM1.log"),
        ("com\xb9", "_com\xb9"),
        ("LPT0", "_LPT0"),
        ("CONIN$", "_CONIN$"),
        ("sub/LPT1.dat", "sub/_LPT1.dat"),
        ("PRN/report.csv", "_PRN/report.csv"),
        ("CONSOLE.txt", "CONSOLE.txt"),
        ("COM10.log", "COM10.log"),
        ("my CON.txt", "my CON.txt"),
    ],
)
def test_upload_filename_sanitization_neutralizes_windows_names(
    filename: str, expected: str
):
    """Colons, control characters and Win32 device names are made inert."""
    assert _sanitize_upload_filename(filename) == expected


def test_buffered_upload_traversal_only_filename_falls_back():
    """A buffered upload named only with traversal tokens stays in the upload dir."""
    upload = StarletteUploadFile(file=io.BytesIO(b"data"), filename="..")
    reflex_upload = _upload_file_from_starlette(upload)

    assert reflex_upload.path == Path("upload")
    assert reflex_upload.name == "upload"


def test_upload_filename_sanitization_preserves_relative_directory():
    """Directory uploads retain safe relative path segments."""
    assert _sanitize_upload_filename("photos/2026/image.png") == (
        "photos/2026/image.png"
    )


def test_buffered_upload_file_path_preserves_relative_directory():
    """Buffered uploads expose safe relative directory paths."""
    upload = StarletteUploadFile(
        file=io.BytesIO(b"data"), filename="photos/2026/image.png"
    )
    reflex_upload = _upload_file_from_starlette(upload)

    assert reflex_upload.path is not None
    assert str(reflex_upload.path).replace("\\", "/") == "photos/2026/image.png"
    assert reflex_upload.name == "image.png"


def _multipart_body(
    boundary: str,
    *,
    args: str | None = None,
    file_first: bool = False,
    filename: str = "a.txt",
) -> bytes:
    """Build a multipart upload body, optionally with a bound-args field.

    Args:
        boundary: The multipart boundary token.
        args: The raw bound-args field value, or ``None`` to omit it.
        file_first: Place the file part before the args field (contract violation).
        filename: The raw multipart filename.

    Returns:
        The encoded multipart body.
    """
    args_part = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="__reflex_event_args"\r\n\r\n'
        f"{args}\r\n"
        if args is not None
        else ""
    )
    file_part = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="files"; filename="{filename}"\r\n'
        "Content-Type: text/plain\r\n\r\n"
        "hello\r\n"
    )
    parts = [file_part, args_part] if file_first else [args_part, file_part]
    return ("".join(parts) + f"--{boundary}--\r\n").encode()


async def _run_chunk_parser(
    body: bytes, boundary: str, *, charset: str | None = None
) -> tuple[str | None, list[bytes], list[str]]:
    """Drive the streaming chunk parser over a multipart body.

    Args:
        body: The multipart request body.
        boundary: The multipart boundary token.
        charset: Optional charset to advertise in the request Content-Type.

    Returns:
        The raw args field passed to dispatch, file chunk payloads, and chunk filenames.
    """

    async def _stream():
        # Deliver in two writes so dispatch fires between parser.write calls.
        mid = len(body) // 2
        for piece in (body[:mid], body[mid:]):
            await asyncio.sleep(0)
            yield piece

    args_received: asyncio.Queue[str | None] = asyncio.Queue()

    async def _on_args_ready(raw: str | None) -> None:
        await args_received.put(raw)

    content_type = f"multipart/form-data; boundary={boundary}"
    if charset is not None:
        content_type += f"; charset={charset}"

    chunk_iter = UploadChunkIterator(maxsize=8)
    parser = _UploadChunkMultipartParser(
        headers=Headers({"content-type": content_type}),
        stream=_stream(),
        chunk_iter=chunk_iter,
        on_args_ready=_on_args_ready,
    )
    await parser.parse()
    await chunk_iter.finish()
    chunks = [chunk async for chunk in chunk_iter]
    return (
        await args_received.get(),
        [chunk.data for chunk in chunks],
        [chunk.filename for chunk in chunks],
    )


async def test_handler_that_stops_reading_fails_the_next_chunk_only():
    """A chunked upload notices at its next chunk that its handler is over, not at its end."""
    chunk = UploadChunk(
        filename="a.txt", offset=0, content_type="text/plain", data=b"hello"
    )
    chunks = UploadChunkIterator()
    handler = asyncio.get_running_loop().create_future()
    chunks.set_consumer_task(handler)
    await chunks.push(chunk)
    handler.set_result(None)
    with pytest.raises(RuntimeError, match="before consuming all upload chunks"):
        await chunks.push(chunk)
    await chunks.finish()


async def test_chunk_parser_captures_bound_args_before_file():
    """The streaming parser captures the leading args field and emits the file."""
    raw, chunks, _ = await _run_chunk_parser(
        _multipart_body("BOUNDARY", args='{"field": "value"}'), "BOUNDARY"
    )
    assert _decode_event_args(raw) == {"field": "value"}
    assert b"".join(chunks) == b"hello"


async def test_chunk_parser_without_args_dispatches_empty():
    """A streaming upload with no args field still dispatches (with empty args)."""
    raw, chunks, _ = await _run_chunk_parser(_multipart_body("BOUNDARY"), "BOUNDARY")
    assert _decode_event_args(raw) == {}
    assert b"".join(chunks) == b"hello"


async def test_chunk_parser_bogus_charset_does_not_crash():
    """A bogus request charset must fall back, not raise LookupError -> 500."""
    raw, chunks, _ = await _run_chunk_parser(
        _multipart_body("BOUNDARY", args='{"field": "value"}'),
        "BOUNDARY",
        charset="bogus-cs",
    )
    assert _decode_event_args(raw) == {"field": "value"}
    assert b"".join(chunks) == b"hello"


@pytest.mark.parametrize(
    ("src", "charset", "expected"),
    [
        (b"\xc3\xbcber", "utf-8", "über"),
        (bytearray(b"\xf4\xe0\xe9\xeb"), "cp1251", "файл"),
        (b"\xfcber", "utf-8", "über"),
        (b"\xc3\xbcber", "bogus-cs", "Ã¼ber"),
    ],
    ids=["utf-8", "request-charset", "invalid-bytes", "unknown-charset"],
)
def test_decode_form_text(src: bytes | bytearray, charset: str, expected: str):
    """Multipart text decodes as the request charset, else as latin-1.

    Args:
        src: The raw bytes to decode.
        charset: The charset the request advertised.
        expected: The decoded text.
    """
    assert _decode_form_text(src, charset) == expected


async def test_chunk_parser_decodes_request_charset():
    """Filenames and bound args are decoded with the charset the request names."""
    body = (
        _multipart_body("BOUNDARY", filename="файл.txt", args='{"field": "значение"}')
        .decode()
        .encode("cp1251")
    )
    raw, chunks, filenames = await _run_chunk_parser(body, "BOUNDARY", charset="cp1251")
    assert _decode_event_args(raw) == {"field": "значение"}
    assert chunks == [b"hello"]
    assert filenames == ["файл.txt"]


async def test_chunk_parser_args_after_file_rejected():
    """Bound args sent after a file part are rejected, not silently dropped."""
    body = _multipart_body("BOUNDARY", args='{"field": "value"}', file_first=True)
    with pytest.raises(MultiPartException):
        await _run_chunk_parser(body, "BOUNDARY")


async def test_chunk_parser_preserves_relative_directory_filename():
    """Streaming uploads retain safe relative directory paths."""
    _, _, filenames = await _run_chunk_parser(
        _multipart_body("BOUNDARY", filename="photos/2026/image.png"), "BOUNDARY"
    )
    assert filenames == ["photos/2026/image.png"]


async def test_chunk_parser_drive_behind_dot_segment_keeps_basename():
    """A drive hidden behind a dot segment cannot root a streamed upload."""
    _, chunks, filenames = await _run_chunk_parser(
        _multipart_body("BOUNDARY", filename="./C:/target/file.txt"), "BOUNDARY"
    )
    assert filenames == ["file.txt"]
    assert b"".join(chunks) == b"hello"


async def test_chunk_parser_traversal_only_filename_falls_back():
    """Streamed uploads named only with traversal tokens get the fallback name."""
    _, chunks, filenames = await _run_chunk_parser(
        _multipart_body("BOUNDARY", filename=".."), "BOUNDARY"
    )
    assert filenames == ["upload"]
    assert b"".join(chunks) == b"hello"


async def test_chunk_parser_args_as_file_rejected():
    """A file under the args field name is rejected, not treated as a phantom file."""
    body = (
        b"--BOUNDARY\r\n"
        b'Content-Disposition: form-data; name="__reflex_event_args"; '
        b'filename="args.json"\r\n'
        b"Content-Type: application/json\r\n\r\n"
        b'{"field": "value"}\r\n'
        b"--BOUNDARY--\r\n"
    )
    with pytest.raises(MultiPartException):
        await _run_chunk_parser(body, "BOUNDARY")


async def test_chunk_parser_oversized_args_rejected(monkeypatch):
    """An oversized bound-args field is rejected instead of buffered unbounded."""
    monkeypatch.setattr(
        "reflex_components_core.core._upload.MAX_UPLOAD_EVENT_ARGS_BYTES", 8
    )
    body = _multipart_body("BOUNDARY", args='{"field": "much too long to fit"}')
    with pytest.raises(MultiPartException):
        await _run_chunk_parser(body, "BOUNDARY")


def test_styled_upload_create():
    styled_up_comp_1 = StyledUpload.create()
    assert isinstance(styled_up_comp_1, StyledUpload)
    assert styled_up_comp_1.is_used

    # reset is_used
    StyledUpload.is_used = False

    styled_up_comp_2 = StyledUpload.create(
        id="foo_id",
        on_drop=UploadStateTest.drop_handler([]),
    )
    assert isinstance(styled_up_comp_2, StyledUpload)
    assert styled_up_comp_2.is_used

    # reset is_used
    StyledUpload.is_used = False

    styled_up_comp_3 = StyledUpload.create(
        id="foo_id",
        on_drop=UploadStateTest.drop_handler,
    )
    assert isinstance(styled_up_comp_3, StyledUpload)
    assert styled_up_comp_3.is_used

    # reset is_used
    StyledUpload.is_used = False

    styled_up_comp_4 = StyledUpload.create(
        id="foo_id",
        on_drop=UploadStateTest.not_drop_handler([]),
    )
    assert isinstance(styled_up_comp_4, StyledUpload)
    assert styled_up_comp_4.is_used


def test_upload_namespace():
    up_ns = UploadNamespace()
    assert isinstance(up_ns, UploadNamespace)

    assert isinstance(up_ns(id="foo_id"), StyledUpload)
    assert isinstance(up_ns.root(id="foo_id"), Upload)
