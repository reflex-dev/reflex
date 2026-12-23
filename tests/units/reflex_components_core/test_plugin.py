from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_components_core.core.upload import Upload
from reflex_components_core.plugin import UploadPlugin, _ImplicitUploadPlugin
from starlette.routing import Mount, Route

import reflex as rx
from reflex.app import App

_UPLOAD_ENDPOINT = [("Route", "upload_file"), ("Mount", "uploaded_files")]


@pytest.fixture
def backend_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the web and uploaded files directories at a temporary directory.

    Args:
        tmp_path: The temporary directory.
        monkeypatch: pytest monkeypatch object.

    Returns:
        The backend directory the upload marker lives in.
    """
    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(tmp_path / ".web"))
    monkeypatch.setenv("REFLEX_UPLOADED_FILES_DIR", str(tmp_path / "uploaded_files"))
    return tmp_path / ".web" / constants.Dirs.BACKEND


def _use_config(mocker: MockerFixture, **kwargs) -> None:
    """Make an ``rx.Config`` with *kwargs* the config ``get_config`` returns.

    Args:
        mocker: pytest mocker object.
        **kwargs: The config values besides the app name.
    """
    conf = rx.Config(app_name="testing", **kwargs)
    mocker.patch("reflex_base.config._get_config", return_value=conf)


def _upload_routes(app: App) -> list[tuple[str, str | None]]:
    """The routes the app serves at the upload endpoint.

    Args:
        app: The app whose API routes are read.

    Returns:
        Each route or mount at the upload endpoint as (type, name), in order.
    """
    assert app._api is not None
    upload_path = str(constants.Endpoint.UPLOAD)
    return [
        (type(route).__name__, route.name)
        for route in app._api.routes
        if isinstance(route, (Mount, Route)) and route.path == upload_path
    ]


@pytest.mark.parametrize(
    ("plugins", "disable_plugins", "implicit"),
    [
        ([], [], True),
        ([UploadPlugin()], [], False),
        ([], [UploadPlugin], True),
        ([UploadPlugin()], [UploadPlugin], False),
    ],
    ids=["unconfigured", "configured", "disabled", "configured-and-disabled"],
)
@pytest.mark.usefixtures("clean_registration_context")
def test_an_app_that_configures_no_upload_plugin_gets_an_implicit_one(
    mocker: MockerFixture,
    plugins: list[UploadPlugin],
    disable_plugins: list[type[UploadPlugin]],
    implicit: bool,
):
    """``create_implicit`` stands in for a plugin the config does not configure.

    A disabled plugin still gets one, which serves nothing but keeps the upload
    marker current.

    Args:
        mocker: pytest mocker object.
        plugins: The configured plugins.
        disable_plugins: The disabled plugin types.
        implicit: Whether an implicit plugin is created.
    """
    _use_config(mocker, plugins=plugins, disable_plugins=disable_plugins)

    created = UploadPlugin.create_implicit()

    assert created == (_ImplicitUploadPlugin() if implicit else None)


@pytest.mark.parametrize(
    ("explicit", "disabled", "upload_is_used", "marker", "expected"),
    [
        (False, False, False, False, []),
        (False, False, True, False, _UPLOAD_ENDPOINT),
        (False, False, False, True, _UPLOAD_ENDPOINT),
        (True, False, False, False, _UPLOAD_ENDPOINT),
        (False, True, True, True, []),
        (True, True, True, True, []),
    ],
    ids=[
        "implicit-unused",
        "implicit-used",
        "implicit-marker-from-last-full-evaluation",
        "configured-unused",
        "disabled",
        "disabled-wins-over-configured",
    ],
)
@pytest.mark.usefixtures("clean_registration_context")
def test_upload_plugin_serves_the_endpoint_when_configured_or_used(
    backend_dir: Path,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    explicit: bool,
    disabled: bool,
    upload_is_used: bool,
    marker: bool,
    expected: list[tuple[str, str]],
):
    """A configured plugin always serves the endpoint; an implicit one when used.

    Args:
        backend_dir: The backend directory the marker lives in.
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
        explicit: Whether the plugin was configured rather than implicit.
        disabled: Whether the config lists UploadPlugin in disable_plugins.
        upload_is_used: Whether this process found the app using uploads.
        marker: Whether the last full evaluation left the upload marker.
        expected: The routes served at the upload endpoint.
    """
    _use_config(mocker, disable_plugins=[UploadPlugin] if disabled else [])
    monkeypatch.setattr(Upload, "is_used", upload_is_used)
    if marker:
        backend_dir.mkdir(parents=True)
        (backend_dir / constants.Dirs.UPLOAD_IS_USED).touch()
    app = App()

    (UploadPlugin if explicit else _ImplicitUploadPlugin)().post_compile(app=app)

    assert _upload_routes(app) == expected
    # Serving the uploaded files is not a use of uploads.
    assert Upload.is_used is upload_is_used
    # A start that sees uploads records them, whether or not it serves them.
    marker_path = backend_dir / constants.Dirs.UPLOAD_IS_USED
    assert marker_path.exists() is (marker or upload_is_used)


@pytest.mark.parametrize("upload_is_used", [False, True])
@pytest.mark.parametrize("marker", [False, True])
@pytest.mark.usefixtures("clean_registration_context")
def test_post_frontend_compile_marks_whether_the_evaluation_used_uploads(
    backend_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    upload_is_used: bool,
    marker: bool,
):
    """The marker records the evaluation's answer, removing one it no longer gives.

    Args:
        backend_dir: The backend directory the marker lives in.
        monkeypatch: pytest monkeypatch object.
        upload_is_used: Whether the evaluation found the app using uploads.
        marker: Whether an earlier evaluation left the marker.
    """
    monkeypatch.setattr(Upload, "is_used", upload_is_used)
    if marker:
        backend_dir.mkdir(parents=True)
        (backend_dir / constants.Dirs.UPLOAD_IS_USED).touch()

    _ImplicitUploadPlugin().post_frontend_compile(app=App())

    assert (backend_dir / constants.Dirs.UPLOAD_IS_USED).exists() is upload_is_used


@pytest.mark.usefixtures("backend_dir", "clean_registration_context")
def test_upload_plugin_serves_under_the_backend_path(mocker: MockerFixture):
    """The endpoint moves under ``backend_path`` with the rest of the backend.

    Args:
        mocker: pytest mocker object.
    """
    _use_config(mocker, backend_path="/api")
    app = App()

    UploadPlugin().post_compile(app=app)

    assert app._api is not None
    assert [
        (type(route).__name__, route.path)
        for route in app._api.routes
        if isinstance(route, (Mount, Route)) and route.path.endswith("_upload")
    ] == [("Route", "/api/_upload"), ("Mount", "/api/_upload")]
