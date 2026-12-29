from __future__ import annotations

import dataclasses
import importlib.metadata
import logging
import os
import uuid
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import click
import pytest
from packaging import version
from pytest_mock import MockerFixture, MockFixture
from reflex_base.config import Config, get_config
from reflex_base.registry import RegistrationContext
from reflex_base.utils.log import SUCCESS
from reflex_build_sdk import (
    APIConnectionError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
)
from reflex_build_sdk.types import (
    App,
    AppSummary,
    FullDeployChange,
    GcpConnection,
    GcpStatus,
    HostnameReservation,
    Project,
    ProjectRef,
    ProjectTier,
    ProviderChange,
)
from reflex_cli.utils import hosting
from reflex_cli.v2 import cli

from .utils import FakeClient, api_error, fake_client, patch_upload_client

_APP_ID = uuid.UUID(int=51)
_PROJECT_ID = uuid.UUID(int=52)
_RESERVATION = HostnameReservation(
    frontend_url="fake-hostname", backend_url="fake-server"
)
_SCALING_DETAIL = (
    "the app is currently being scaled; wait for the scale to finish, then deploy again"
)


def _authed(mocker: MockFixture):
    """Patch the client lookup and hand back a client with a fresh API mock.

    Args:
        mocker: The pytest-mock fixture.

    Returns:
        The client the deploy under test will receive.
    """
    client = fake_client()
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.apps.set_provider.return_value = ProviderChange(provider="fly")
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=client
    )
    patch_upload_client(mocker, client)
    return client


def app_summary(name: str = "fake-app", **fields) -> AppSummary:
    """Build an app as a search reports one.

    Args:
        name: The app's name.
        fields: Overrides for its other fields.

    Returns:
        The app.
    """
    return AppSummary(**{
        "id": _APP_ID,
        "name": name,
        "description": "",
        "project_id": _PROJECT_ID,
        "provider": "fly",
        "disable_secrets": False,
        **fields,
    })


def app(name: str = "fake-app", **fields) -> App:
    """Build an app as `apps get` reports one.

    Args:
        name: The app's name.
        fields: Overrides for its other fields.

    Returns:
        The app.
    """
    return App(**{
        "id": _APP_ID,
        "name": name,
        "description": "",
        "project_id": _PROJECT_ID,
        "org_id": None,
        "provider": "fly",
        "full_deploy": False,
        "min_instances": None,
        "max_instances": None,
        "has_deployments": True,
        "latest_deployment": None,
        "backend_url": None,
        "disable_secrets": False,
        "weekly_report_enabled": False,
        "source_thread_id": None,
        "unreleased_provider": None,
        "any_environment_live": False,
        "any_environment_stopped": False,
        "any_environment_paused": False,
        "any_environment_credit_paused": False,
        **fields,
    })


def project(name: str = "fake-project", **fields) -> Project:
    """Build a project as the API reports one.

    Args:
        name: The project's name.
        fields: Overrides for its other fields.

    Returns:
        The project.
    """
    return Project(**{
        "id": _PROJECT_ID,
        "name": name,
        "tier": ProjectTier(name="Pro", cpu_quota=4, ram_quota=8, deployment_quota=10),
        "owner_id": uuid.UUID(int=53),
        "owner_email": "owner@example.com",
        "seats": 1,
        "apps": [],
        "org_cpu_usage": 0.0,
        "org_ram_usage": 0.0,
        "org_running_deployments": 0,
        **fields,
    })


def _log_messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Return the captured log messages emitted at the given level.

    Args:
        caplog: The pytest log capture fixture.
        level: The numeric log level to filter records by.

    Returns:
        The formatted messages of the matching records.
    """
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def test_login_success_existing_token(mocker: MockFixture):
    mocker.patch(
        "reflex_cli.utils.hosting.authenticated_token",
        return_value=("fake-code", {}),
    )
    mock_authenticate_on_browser = mocker.patch(
        "reflex_cli.utils.hosting.authenticate_on_browser",
        return_value=("fake-token", {}),
    )
    cli.login()
    mock_authenticate_on_browser.assert_not_called()


def test_login_success_on_browser(mocker: MockFixture):
    mocker.patch(
        "reflex_cli.utils.hosting.authenticated_token",
        side_effect=[("", {}), ("fake-token", {})],
    )

    mock_authenticate_on_browser = mocker.patch(
        "reflex_cli.utils.hosting.authenticate_on_browser",
        return_value=("fake-token", {}),
    )
    cli.login()
    mock_authenticate_on_browser.assert_called_once()


def test_login_failure(mocker: MockFixture):
    mocker.patch(
        "reflex_cli.utils.hosting.authenticated_token",
        return_value=("", {}),
    )
    mock_authenticate_on_browser = mocker.patch(
        "reflex_cli.utils.hosting.authenticate_on_browser", return_value=("", {})
    )
    with pytest.raises(SystemExit):
        cli.login()
    mock_authenticate_on_browser.assert_called_once()


def test_logout(mocker: MockFixture, caplog: pytest.LogCaptureFixture):
    mock_delete_token = mocker.patch(
        "reflex_cli.utils.hosting.delete_token_from_config",
    )

    cli.logout()
    mock_delete_token.assert_called_once()
    assert _log_messages(caplog, SUCCESS) == ["Successfully logged out."]


@pytest.fixture(autouse=True)
def _isolate_badge_setting(monkeypatch: pytest.MonkeyPatch):
    """Keep the badge setting a deploy persists in the environment out of other tests.

    Args:
        monkeypatch: Fixture that removes the variable again after the test.
    """
    # Set (not deleted) so monkeypatch removes what the deploy persists.
    monkeypatch.setenv("REFLEX_SHOW_BUILT_WITH_REFLEX", "")


@pytest.fixture
def mock_export_fn():
    rx_version = version.parse(importlib.metadata.version("reflex"))
    breaking_version = version.parse("0.7.6")
    _mock_export_fn = (
        (lambda arg1, arg2, arg3, arg4, arg5, arg6: ...)
        if rx_version <= breaking_version
        else (lambda arg1, arg2, arg3, arg4, arg5, arg6, arg7: ...)
    )

    return MagicMock(side_effect=_mock_export_fn)


@pytest.fixture
def mock_export_import_error_fn():
    # Takes *args so it raises ImportError under both export_fn arities: reflex
    # > 0.7.6 passes 7 arguments, and a fixed 6-argument signature would raise
    # TypeError there instead, never exercising the ImportError path.
    def _mock_export_fn(*args: str | bool) -> None:
        raise ImportError

    return MagicMock(side_effect=_mock_export_fn)


def test_deploy_non_interactive_with_invalid_app_name(mocker: MockFixture):
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    _authed(mocker)

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(app_name="", export_fn=MagicMock(), interactive=False)


@pytest.mark.parametrize("refused", [True, False])
def test_deploy_non_interactive_app_not_found(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    refused: bool,
):
    """A missing app is created, and a refused hostname aborts the deploy.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The export the deploy drives.
        refused: Whether the hostname reservation is refused.
    """
    client = _authed(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    client.api.apps.create.return_value = app("fake-app")
    if refused:
        client.api.apps.reserve_hostname.side_effect = api_error(409, "hostname taken")
    watch_deployment = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )

    if refused:
        with pytest.raises(click.exceptions.Exit):
            cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)
        client.api.apps.create.assert_called_once()
        return

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)
    client.api.apps.create.assert_called_once()
    client.api.deployments.create.assert_called_once()
    watch_deployment.assert_called_once()


def test_deploy_create_deployment_failure(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _authed(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.deployments.create.side_effect = api_error(400, "deployment failed")
    watch_deployment = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)
    client.api.deployments.create.assert_called_once()
    watch_deployment.assert_not_called()


def test_deploy_non_interactive_project_name(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _authed(mocker)
    client.api.projects.get.return_value = project("fake-project")
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    search_project = mocker.patch(
        "reflex_cli.utils.hosting.search_project",
        return_value=ProjectRef(id=_PROJECT_ID, name="fake-project"),
    )
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    mocker.patch(
        "reflex_cli.utils.hosting.read_config",
        return_value={},
    )
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    watch_deployment = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        project_name="fake-project",
    )
    search_project.assert_called_once()
    client.api.deployments.create.assert_called_once()
    watch_deployment.assert_called_once()


def test_deploy_non_interactive_project_name_multiple_values(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    caplog: pytest.LogCaptureFixture,
):
    client = _authed(mocker)
    client.api.projects.search.return_value = [
        ProjectRef(id=_PROJECT_ID, name="fake-project"),
        ProjectRef(id=uuid.UUID(int=71), name="fake-project"),
    ]
    client.api.projects.get.return_value = project("fake-project")
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )

    client.api.apps.reserve_hostname.return_value = _RESERVATION
    mocker.patch(
        "reflex_cli.utils.hosting.read_config",
        return_value={},
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            project_name="fake-project",
        )
    assert _log_messages(caplog, logging.ERROR) == [
        "Multiple projects with the name 'fake-project' found. Please provide a unique name."
    ]


def test_deploy_interactive_project_name_multiple_values(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _authed(mocker)
    client.api.projects.search.return_value = [
        ProjectRef(id=_PROJECT_ID, name="fake-project"),
        ProjectRef(id=uuid.UUID(int=71), name="fake-project"),
    ]
    client.api.projects.get.return_value = project("fake-project")
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )

    client.api.apps.reserve_hostname.return_value = _RESERVATION
    mocker.patch(
        "reflex_cli.utils.hosting.read_config",
        return_value={},
    )
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )

    def answer(question: str, **kwargs):
        # "0" picks the first of the two matches; everything else is confirmed.
        return "0" if "would you like to use" in question else "y"

    console_ask = mocker.patch("reflex_cli.utils.console.ask", side_effect=answer)

    cli.deploy(
        app_name="fake-app", export_fn=mock_export_fn, project_name="fake-project"
    )
    # One prompt: the project to use, resolved out of the two that matched.
    assert any(
        "would you like to use" in call.args[0] for call in console_ask.call_args_list
    )
    client.api.projects.get.assert_any_call(str(_PROJECT_ID))


@pytest.mark.parametrize(
    "app_name, app_id",
    [
        (None, None),
        ("", ""),
    ],
)
def test_deploy_non_interactive_no_app_name_and_id(
    mocker: MockerFixture,
    app_name: str | None,
    app_id: str | None,
    caplog: pytest.LogCaptureFixture,
):
    _authed(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name=app_name, app_id=app_id, export_fn=MagicMock(), interactive=False
        )

    assert _log_messages(caplog, logging.ERROR) == [
        "Please provide a valid app name or ID for the deployed instance."
    ]


@pytest.mark.parametrize(
    ("tier", "configured", "exported", "persisted"),
    [
        # Without a paid plan the badge is forced on, whatever the app sets.
        ("Free", False, True, "True"),
        ("Inactive", None, True, "True"),
        # Paid plans keep an explicit setting.
        ("Pro", True, True, ""),
        ("Enterprise", False, False, ""),
        # An unset setting on a paid plan hides the badge, so the compiler
        # never resolves it from a login other than the deploy token.
        ("Pro", None, False, "False"),
    ],
)
def test_deploy_resolves_badge_from_token_tier(
    mocker: MockerFixture,
    tier: str,
    configured: bool | None,
    exported: bool,
    persisted: str,
):
    """A deploy exports with the badge setting that the deploy token's tier allows.

    Args:
        mocker: The pytest-mock fixture.
        tier: The tier of the deploying org.
        configured: The app's own show_built_with_reflex setting.
        exported: The setting the export should see.
        persisted: The value the deploy should leave in the environment.
    """
    _common_deploy_mocks(mocker, tier=tier)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app", return_value=app_summary("fake-app")
    )
    exported_with: list[bool | None] = []
    with RegistrationContext():
        config = Config(app_name="fake_app", show_built_with_reflex=configured)
        mocker.patch("reflex_base.config._get_config", return_value=config)

        cli.deploy(
            app_name="fake-app",
            export_fn=lambda *_: exported_with.append(
                get_config().show_built_with_reflex
            ),
            interactive=False,
        )

    assert exported_with == [exported, exported]
    assert os.environ["REFLEX_SHOW_BUILT_WITH_REFLEX"] == persisted


def test_deploy_non_interactive_export_failure(
    mocker: MockerFixture, mock_export_import_error_fn: MagicMock
):
    client = _authed(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    watch_deployment = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_import_error_fn,
            interactive=False,
        )

    client.api.deployments.create.assert_not_called()
    watch_deployment.assert_not_called()


def test_deploy_envfile_missing_python_dotenv_exits(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    caplog: pytest.LogCaptureFixture,
):
    """Deploy should exit when --envfile is used without python-dotenv.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked export function.
        caplog: The pytest log capture fixture.
    """
    import builtins

    client = _authed(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    watch_deployment = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )
    real_import = builtins.__import__

    def _mock_import(name: str, *args, **kwargs):
        if name == "dotenv":
            raise ImportError
        return real_import(name, *args, **kwargs)

    mocker.patch("builtins.__import__", side_effect=_mock_import)

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            envfile=".env",
        )

    assert (
        """The `python-dotenv` package is required to load environment variables from a file. Run `pip install "python-dotenv>=1.0.1"`."""
        in _log_messages(caplog, logging.ERROR)
    )
    mock_export_fn.assert_not_called()
    client.api.deployments.create.assert_not_called()
    watch_deployment.assert_not_called()


def test_deploy_non_interactive_with_invalid_project(
    mocker: MockFixture, caplog: pytest.LogCaptureFixture
):
    client = _authed(mocker)
    client.api.projects.get.side_effect = api_error(404, "project does not exist")
    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="app-name",
            export_fn=MagicMock(),
            project="fake-project",
            interactive=False,
        )

    errors = _log_messages(caplog, logging.ERROR)
    assert errors[-1] == "project does not exist"


def test_deploy_missing_project_name_does_not_fall_back_to_selected_project(
    mocker: MockerFixture,
    caplog: pytest.LogCaptureFixture,
):
    client = _common_deploy_mocks(mocker, selected_project="selected-project-id")
    client.api.projects.search.return_value = []
    export_fn = MagicMock()

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_id=str(_APP_ID),
            export_fn=export_fn,
            project_name="missing-project",
            interactive=False,
        )

    client.api.apps.get.assert_not_called()
    export_fn.assert_not_called()
    assert "No project found with the name 'missing-project'." in _log_messages(
        caplog, logging.ERROR
    )


@pytest.mark.parametrize("project_selector", ["project_name", "project_id"])
def test_deploy_rejects_app_id_from_another_requested_project(
    mocker: MockerFixture,
    project_selector: str,
):
    client = _common_deploy_mocks(mocker)
    other_project_id = uuid.UUID(int=71)
    selected_project_name: str | None = None
    selected_project_id: str | None = None
    if project_selector == "project_name":
        client.api.projects.search.return_value = [
            ProjectRef(id=other_project_id, name="other-project")
        ]
        selected_project_name = "other-project"
    else:
        selected_project_id = str(other_project_id)
    client.api.apps.get.return_value = app()
    export_fn = MagicMock()

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_id=str(_APP_ID),
            export_fn=export_fn,
            interactive=False,
            project=selected_project_id,
            project_name=selected_project_name,
        )

    client.api.deployments.check.assert_not_called()
    client.api.apps.reserve_hostname.assert_not_called()
    export_fn.assert_not_called()


def test_deploy_rejects_project_name_that_disagrees_with_project_id(
    mocker: MockerFixture,
):
    client = _common_deploy_mocks(mocker)
    client.api.projects.search.return_value = [
        ProjectRef(id=uuid.UUID(int=71), name="named-project")
    ]

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_id=str(_APP_ID),
            export_fn=MagicMock(),
            project=str(_PROJECT_ID),
            project_name="named-project",
            interactive=False,
        )

    client.api.apps.get.assert_not_called()


def test_deploy_project_id_disambiguates_duplicate_project_names(
    mocker: MockerFixture,
):
    client = _common_deploy_mocks(mocker)
    client.api.projects.search.return_value = [
        ProjectRef(id=uuid.UUID(int=71), name="shared-project"),
        ProjectRef(id=_PROJECT_ID, name="shared-project"),
    ]
    client.api.projects.get.return_value = project("shared-project")
    client.api.apps.get.return_value = app()

    cli.deploy(
        app_id=str(_APP_ID),
        export_fn=MagicMock(),
        project=str(_PROJECT_ID),
        project_name="shared-project",
        interactive=False,
    )

    client.api.projects.search.assert_called_once_with("shared-project")
    client.api.projects.get.assert_called_once_with(str(_PROJECT_ID))
    client.api.deployments.create.assert_called_once()


@pytest.mark.parametrize("project_name", [None, "chosen-project"])
@pytest.mark.parametrize(
    "project_id",
    [
        "abcdefab-1234-4567-89ab-abcdefabcdef",
        "ABCDEFAB-1234-4567-89AB-ABCDEFABCDEF",
        "abcdefab1234456789ababcdefabcdef",
    ],
)
def test_deploy_accepts_equivalent_project_ids(
    mocker: MockerFixture, project_id: str, project_name: str | None
):
    """Accept equivalent UUID spellings with or without a project name.

    Args:
        mocker: The mock fixture.
        project_id: The project ID spelling supplied to deploy.
        project_name: The optional project name to validate against the ID.
    """
    client = _common_deploy_mocks(mocker)
    project_uuid = uuid.UUID(project_id)
    client.api.projects.search.return_value = [
        ProjectRef(id=project_uuid, name="chosen-project")
    ]
    client.api.projects.get.return_value = project("chosen-project", id=project_uuid)
    client.api.apps.get.return_value = app(project_id=project_uuid)

    cli.deploy(
        app_id=str(_APP_ID),
        export_fn=MagicMock(),
        project=project_id,
        project_name=project_name,
        interactive=False,
    )

    client.api.projects.get.assert_called_once_with(str(project_uuid))
    assert client.api.deployments.check.call_args.kwargs["project_id"] == str(
        project_uuid
    )
    client.api.deployments.create.assert_called_once()


def test_deploy_project_name_ignores_apps_in_other_projects(
    mocker: MockerFixture,
):
    client = _common_deploy_mocks(mocker)
    client.api.projects.search.return_value = [
        ProjectRef(id=_PROJECT_ID, name="chosen-project")
    ]
    client.api.projects.get.return_value = project("chosen-project")
    client.api.apps.search.side_effect = lambda _name, *, project_id: (
        []
        if project_id == str(_PROJECT_ID)
        else [app_summary("fake-app", project_id=uuid.UUID(int=71))]
    )
    client.api.apps.create.return_value = app()
    mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(
        app_name="fake-app",
        export_fn=MagicMock(),
        project_name="chosen-project",
        interactive=True,
        description="",
    )

    client.api.apps.search.assert_called_once_with(
        "fake-app", project_id=str(_PROJECT_ID)
    )
    client.api.apps.create.assert_called_once()
    client.api.deployments.create.assert_called_once()


def test_deploy_create_deployment_multiple_apps_non_interactive(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    caplog: pytest.LogCaptureFixture,
):
    client = _authed(mocker)
    client.api.apps.search.return_value = [
        app_summary("fake-app"),
        app_summary("fake-app", id=uuid.UUID(int=72)),
    ]
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )

    client.api.apps.reserve_hostname.return_value = _RESERVATION
    mocker.patch(
        "reflex_cli.utils.hosting.authenticated_token",
        return_value=("fake-code", {}),
    )
    mocker.patch(
        "reflex_cli.utils.hosting.authenticate_on_browser",
        return_value=("fake-token", {}),
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            token="fake-token",
        )
    assert _log_messages(caplog, logging.ERROR) == [
        "Multiple apps with the name 'fake-app' found. Please provide a unique name."
    ]


def test_deploy_create_deployment_multiple_apps_interactive(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _authed(mocker)
    client.api.apps.search.return_value = [
        app_summary("fake-app"),
        app_summary("fake-app", id=uuid.UUID(int=72)),
    ]
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value="fake-project",
    )

    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )
    mocker.patch(
        "reflex_cli.utils.hosting.authenticated_token",
        return_value=("fake-code", {}),
    )
    mocker.patch(
        "reflex_cli.utils.hosting.authenticate_on_browser",
        return_value=("fake-token", {}),
    )
    mocker.patch("reflex_cli.utils.console.print")

    def answer(question: str, **kwargs):
        # "0" picks the first of the two matches; everything else is confirmed.
        return "0" if "would you like to use" in question else "y"

    console_ask = mocker.patch("reflex_cli.utils.console.ask", side_effect=answer)

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=True)
    assert any(
        "would you like to use" in call.args[0] for call in console_ask.call_args_list
    )
    client.api.apps.reserve_hostname.assert_called_once_with(
        _APP_ID, "fake-app", hostname=None
    )


def _common_deploy_mocks(
    mocker: MockerFixture, *, selected_project: str | None = None, **identity: Any
):
    """Set up a deploy that reaches the submit without any of it being real.

    Args:
        mocker: The pytest-mock fixture.
        selected_project: The project the config has selected, if any.
        identity: Overrides for the identity behind the token, e.g. ``tier``.

    Returns:
        The client the deploy under test will receive.
    """
    client = fake_client(user_id="user-uuid", **identity)
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    client.api.apps.set_provider.return_value = ProviderChange(provider="fly")
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=client
    )
    mocker.patch(
        "reflex_cli.utils.hosting.get_selected_project",
        return_value=selected_project,
    )
    mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        return_value=hosting.WatchResult(hosting.WatchOutcome.SUCCEEDED, "ready"),
    )
    patch_upload_client(mocker, client)
    return client


def test_deploy_interactive_existing_app_names_its_project(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    client.api.projects.get.return_value = project("RealProject")
    console_ask = mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=True)

    client.api.projects.get.assert_called_once_with(str(_PROJECT_ID))
    prompts = [call.args[0] for call in console_ask.call_args_list]
    deploy_prompt = next(p for p in prompts if p.startswith("Deploy to app"))
    assert "RealProject" in deploy_prompt


def test_deploy_interactive_new_app_resolved_project_reuses_validation(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    mocker.patch(
        "reflex_cli.utils.hosting.search_project",
        return_value=ProjectRef(id=_PROJECT_ID, name="ChosenProject"),
    )
    client.api.projects.get.return_value = project("ChosenProject")
    client.api.apps.create.return_value = app("fake-app")
    console_ask = mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        project_name="ChosenProject",
        interactive=True,
    )

    client.api.projects.get.assert_called_once_with(str(_PROJECT_ID))
    client.api.apps.create.assert_called_once()
    create_prompt = next(
        call.args[0]
        for call in console_ask.call_args_list
        if call.args and call.args[0].startswith("Create and deploy")
    )
    assert "ChosenProject" in create_prompt


def test_deploy_interactive_new_app_non_default_project_shows_name(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker, selected_project="default-project-id")
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    mocker.patch(
        "reflex_cli.utils.hosting.search_project",
        return_value=ProjectRef(id=_PROJECT_ID, name="OtherProject"),
    )
    client.api.projects.get.return_value = project("OtherProject")
    client.api.apps.create.return_value = app("fake-app")
    console_ask = mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        project_name="OtherProject",
        interactive=True,
    )

    client.api.apps.create.assert_called_once()
    create_prompt = next(
        call.args[0]
        for call in console_ask.call_args_list
        if call.args and call.args[0].startswith("Create and deploy")
    )
    assert "OtherProject" in create_prompt


def test_deploy_interactive_existing_app_falls_back_to_the_project_id(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    # The project could not be read, so the prompt falls back to its id.
    client.api.projects.get.side_effect = api_error(403, "no access")
    console_ask = mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=True)

    deploy_prompt = next(
        call.args[0]
        for call in console_ask.call_args_list
        if call.args and call.args[0].startswith("Deploy to app")
    )
    assert str(_PROJECT_ID) in deploy_prompt


def test_deploy_interactive_existing_app_user_declines_exits_cleanly(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("RealProject"),
    )
    mocker.patch("reflex_cli.utils.console.ask", return_value="n")

    with pytest.raises(click.exceptions.Exit) as exc_info:
        cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=True)

    assert exc_info.value.exit_code == 0
    client.api.deployments.create.assert_not_called()


def test_deploy_interactive_new_app_user_declines_create_exits_cleanly(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    mocker.patch(
        "reflex_cli.utils.hosting.search_project",
        return_value=ProjectRef(id=_PROJECT_ID, name="ChosenProject"),
    )
    client.api.projects.get.return_value = project("ChosenProject")
    mocker.patch("reflex_cli.utils.console.ask", side_effect=["y", "n"])

    with pytest.raises(click.exceptions.Exit) as exc_info:
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            project_name="ChosenProject",
            interactive=True,
        )

    assert exc_info.value.exit_code == 0
    client.api.apps.create.assert_not_called()
    client.api.deployments.create.assert_not_called()


def test_deploy_interactive_get_project_failure_exits_before_prompting(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_project",
        return_value=ProjectRef(id=_PROJECT_ID, name="BrokenProject"),
    )
    client.api.projects.get.side_effect = api_error(400, "bad project")
    search_app = mocker.patch("reflex_cli.utils.hosting.search_app")
    console_ask = mocker.patch("reflex_cli.utils.console.ask")

    with pytest.raises(click.exceptions.Exit) as exc_info:
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            project_name="BrokenProject",
            interactive=True,
        )

    assert exc_info.value.exit_code == 1
    console_ask.assert_not_called()
    search_app.assert_not_called()
    client.api.apps.create.assert_not_called()


def test_deploy_interactive_new_app_no_selected_project_shows_default_name(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    client = _common_deploy_mocks(mocker)
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    client.api.projects.get.return_value = project("MyPersonalProject")
    client.api.apps.create.return_value = app("fake-app")
    console_ask = mocker.patch("reflex_cli.utils.console.ask", return_value="y")

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=True)

    client.api.projects.get.assert_called_once_with("user-uuid")
    client.api.apps.create.assert_called_once()
    create_prompt = next(
        call.args[0]
        for call in console_ask.call_args_list
        if call.args and call.args[0].startswith("Create and deploy")
    )
    assert "MyPersonalProject" in create_prompt


def test_deploy_empty_project_in_config_is_not_forwarded_to_create_app(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    from reflex_cli.core.config import Config

    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.read_config",
        return_value=Config(name="fake-app", project="   "),
    )
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    client.api.apps.create.return_value = app("fake-app")

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    client.api.projects.get.assert_not_called()
    client.api.apps.create.assert_called_once()
    assert client.api.apps.create.call_args.kwargs.get("project_id") is None


def _deploy_call_recorder(mocker: MockerFixture) -> tuple[MagicMock, FakeClient]:
    """Set up a succeeding non-interactive deploy on an existing app.

    Returns:
        A parent mock recording ``set_instance_bounds`` and ``client.api.deployments.create``
        in call order.

    """
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app"),
    )
    client.api.deployments.create.return_value = uuid.UUID(int=41)
    recorder = MagicMock()
    recorder.attach_mock(
        mocker.patch("reflex_cli.utils.hosting.set_instance_bounds", return_value=None),
        "set_instance_bounds",
    )
    recorder.attach_mock(client.api.deployments.create, "create_deployment")
    return recorder, client


def test_deploy_forwards_vmtype_to_create_deployment(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """--vmtype reaches the deployment submit unchanged, with no CLI validation."""
    recorder, _ = _deploy_call_recorder(mocker)

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        vmtype="c2m2",
    )

    assert recorder.create_deployment.call_args.kwargs["vm_type"] == "c2m2"


@pytest.mark.parametrize(
    ("config", "from_option", "searched"),
    [
        ({"vmtype": "c1m1"}, False, "fake-app"),
        ({"name": "config-app"}, False, "config-app"),
        ({"name": "config-app"}, True, "fake-app"),
        ({"name": "config-app", "appid": "config-app-id"}, True, "fake-app"),
        ({"appid": "config-app-id"}, True, "fake-app"),
    ],
)
def test_deploy_resolves_app_name_against_config(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    config: dict[str, Any],
    from_option: bool,
    searched: str,
):
    """--app-name beats the config file, which beats the framework's app name.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        config: The fields the config file sets.
        from_option: Whether the app name was given with --app-name.
        searched: The name the app must be looked up by.
    """
    from reflex_cli.core.config import Config

    recorder, client = _deploy_call_recorder(mocker)
    search_app = mocker.patch(
        "reflex_cli.utils.hosting.search_app", return_value=app_summary(searched)
    )
    mocker.patch("reflex_cli.utils.hosting.read_config", return_value=Config(**config))

    cli.deploy(
        app_name="fake-app",
        app_name_from_option=from_option,
        export_fn=mock_export_fn,
        interactive=False,
    )

    search_app.assert_called_once()
    assert search_app.call_args.kwargs["app_name"] == searched
    client.api.apps.get.assert_not_called()
    recorder.create_deployment.assert_called_once()
    assert recorder.create_deployment.call_args.args == (_APP_ID,)


def test_deploy_uses_config_appid_without_app_name_option(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """The configured appid still selects the app when --app-name is not given.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
    """
    from reflex_cli.core.config import Config

    recorder, client = _deploy_call_recorder(mocker)
    search_app = mocker.patch("reflex_cli.utils.hosting.search_app")
    client.api.apps.get.return_value = app("config-app")
    mocker.patch(
        "reflex_cli.utils.hosting.read_config",
        return_value=Config(name="config-app", appid="config-app-id"),
    )

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    search_app.assert_not_called()
    client.api.apps.get.assert_called_once_with("config-app-id")
    recorder.create_deployment.assert_called_once()


def _scaling_deploy_recorder(
    mocker: MockerFixture,
) -> tuple[MagicMock, FakeClient]:
    """Record a deployment using the real instance-bounds helper.

    Args:
        mocker: The pytest-mock fixture.

    Returns:
        The calls recorder and authenticated API client.
    """
    client = _common_deploy_mocks(mocker)
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=app_summary())
    client.api.apps.get.return_value = app(min_instances=1, max_instances=4)
    recorder = MagicMock()
    recorder.attach_mock(client.api.apps.set_instance_bounds, "bounds")
    recorder.attach_mock(client.api.deployments.create, "submit")
    recorder.attach_mock(mocker.patch("reflex_cli.utils.deploy.time.sleep"), "sleep")
    return recorder, client


def _bounds_scaling_refusal(
    base_url: str = "https://build.reflex.dev",
) -> APIStatusError:
    """Build a refused bounds update because the app is being scaled.

    Args:
        base_url: The configured backend URL, including any path prefix.

    Returns:
        The SDK exception for the bounds scaling conflict.
    """
    return api_error(
        409,
        "a scale operation is already running",
        code="instance_bounds_scale_conflict",
        method="POST",
        path=f"apps/{_APP_ID}/instance_bounds",
        base_url=base_url,
    )


def _unknown_deploy_outcome(failure: str, refusal: APIStatusError) -> BaseException:
    """Build an exception that leaves a write's outcome unknown.

    Args:
        failure: The kind of unknown outcome.
        refusal: A previous refusal supplying the request metadata.

    Returns:
        The exception raised before the write is acknowledged.
    """
    if failure == "connection":
        return APIConnectionError("connection lost", request=refusal.request)
    if failure == "timeout":
        return APITimeoutError("request timed out", request=refusal.request)
    if failure == "response":
        return APIResponseValidationError(
            "invalid response",
            response=dataclasses.replace(
                refusal.response, status_code=200, content=b"invalid JSON"
            ),
        )
    if failure == "interrupt":
        return KeyboardInterrupt()
    return ValueError("invalid JSON")


@pytest.mark.parametrize("max_instances", [None, 8])
@pytest.mark.parametrize(
    "backend_url", ["https://build.reflex.dev", "https://build.reflex.dev/proxy"]
)
def test_deploy_retries_instance_bounds_scaling_conflict(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    max_instances: int | None,
    backend_url: str,
):
    """A refused scaling operation waits and retries without exporting again.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        max_instances: An explicit maximum, or None to preserve the latest value.
        backend_url: The configured backend URL, including any path prefix.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    client.api.base_url = backend_url
    client.api.apps.set_instance_bounds.side_effect = [
        _bounds_scaling_refusal(backend_url),
        None,
    ]
    client.api.apps.get.side_effect = [app(max_instances=4), app(max_instances=6)]

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        min_instances=2,
        max_instances=max_instances,
    )

    assert [call[0] for call in recorder.mock_calls] == [
        "bounds",
        "sleep",
        "bounds",
        "submit",
    ]
    assert recorder.bounds.call_args_list[0].kwargs == {
        "min_instances": 2,
        "max_instances": 4 if max_instances is None else max_instances,
    }
    assert recorder.bounds.call_args_list[1].kwargs == {
        "min_instances": 2,
        "max_instances": 6 if max_instances is None else max_instances,
    }
    recorder.sleep.assert_called_once_with(15)
    assert [call.args[3:5] for call in mock_export_fn.call_args_list] == [
        (False, True),
        (True, False),
    ]


def test_deploy_exhausts_bounds_scaling_conflicts_without_another_sleep(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    caplog: pytest.LogCaptureFixture,
):
    """Persistent scaling conflicts stop at a bounded number of attempts.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    recorder.bounds.side_effect = _bounds_scaling_refusal()

    with pytest.raises(click.exceptions.Exit) as exc_info:
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert exc_info.value.exit_code == 1
    assert recorder.bounds.call_count == 8
    assert recorder.sleep.call_count == 7
    assert all(call.args == (15,) for call in recorder.sleep.call_args_list)
    warnings = _log_messages(caplog, logging.WARNING)
    assert not any(
        "may or may not have been applied" in message for message in warnings
    )
    assert not any("even though this deploy failed" in message for message in warnings)
    recorder.submit.assert_not_called()
    assert mock_export_fn.call_count == 2


@pytest.mark.parametrize("previous_conflict", [False, True])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", 400),
        ("code", "unrelated_conflict"),
        ("code", ""),
        ("method", "GET"),
        ("path", "deployments/check"),
        ("path", f"apps/{uuid.UUID(int=999)}/instance_bounds"),
        ("base_url", "https://other.example"),
        ("base_url", "https://build.reflex.dev/other-proxy"),
    ],
)
@pytest.mark.parametrize(
    "backend_url", ["https://build.reflex.dev", "https://build.reflex.dev/proxy"]
)
def test_deploy_does_not_retry_other_bounds_refusals(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    previous_conflict: bool,
    field: str,
    value: str | int,
    backend_url: str,
    caplog: pytest.LogCaptureFixture,
):
    """Only the exact refused scaling operation permits a retry.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        previous_conflict: Whether a retryable refusal preceded the final error.
        field: The response or request field that does not match.
        value: The nonmatching field value.
        backend_url: The configured backend URL, including any path prefix.
        caplog: The captured log messages.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    client.api.base_url = backend_url
    refusal = _bounds_scaling_refusal(backend_url)
    other_refusal = api_error(
        value if field == "status" and isinstance(value, int) else 409,
        refusal.detail,
        code=str(value) if field == "code" else refusal.code,
        method=str(value) if field == "method" else "POST",
        path=str(value) if field == "path" else f"apps/{_APP_ID}/instance_bounds",
        base_url=str(value) if field == "base_url" else backend_url,
    )
    recorder.bounds.side_effect = (
        [refusal, other_refusal] if previous_conflict else [other_refusal]
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert recorder.bounds.call_count == 1 + previous_conflict
    assert recorder.sleep.call_count == int(previous_conflict)
    assert not any(
        "may or may not have been applied" in message
        for message in _log_messages(caplog, logging.WARNING)
    )
    recorder.submit.assert_not_called()


@pytest.mark.parametrize(
    "detail",
    [
        "the app already has a deployment in progress",
        "a scale operation is already running",
        _SCALING_DETAIL + ".",
        "",
    ],
)
def test_deploy_does_not_retry_other_app_busy_reasons(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    detail: str,
):
    """A generic app-busy conflict does not prove that submission is safe to retry.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        detail: A busy explanation other than the exact scaling refusal.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    client.api.deployments.create.side_effect = api_error(
        409, detail, code="app_busy", method="POST", path="deployments"
    )

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    recorder.submit.assert_called_once()
    recorder.sleep.assert_not_called()


@pytest.mark.parametrize("previous_conflict", [False, True])
@pytest.mark.parametrize("failure", ["connection", "timeout", "decode"])
def test_deploy_does_not_retry_unknown_bounds_outcomes(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    previous_conflict: bool,
    failure: str,
    caplog: pytest.LogCaptureFixture,
):
    """An unanswered write is never repeated even after a confirmed refusal.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        previous_conflict: Whether a scaling refusal preceded the unanswered write.
        failure: The kind of unknown response outcome.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    refusal = _bounds_scaling_refusal()
    error = _unknown_deploy_outcome(failure, refusal)
    recorder.bounds.side_effect = [refusal, error] if previous_conflict else [error]
    expected_error = type(error) if failure == "decode" else click.exceptions.Exit

    with pytest.raises(expected_error):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert recorder.bounds.call_count == 1 + previous_conflict
    assert recorder.sleep.call_count == int(previous_conflict)
    recorder.submit.assert_not_called()
    assert any(
        "may or may not have been applied" in message
        for message in _log_messages(caplog, logging.WARNING)
    )


@pytest.mark.parametrize("previous_conflict", [False, True])
def test_deploy_stops_after_undecodable_bounds_success(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    previous_conflict: bool,
    caplog: pytest.LogCaptureFixture,
):
    """An undecodable success stops deployment without retrying changed bounds.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        previous_conflict: Whether a scaling refusal preceded the successful write.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    refusal = _bounds_scaling_refusal()
    error = _unknown_deploy_outcome("response", refusal)
    recorder.bounds.side_effect = [refusal, error] if previous_conflict else [error]

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert recorder.bounds.call_count == 1 + previous_conflict
    assert recorder.sleep.call_count == int(previous_conflict)
    recorder.submit.assert_not_called()
    warnings = _log_messages(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "server reported success" in warnings[0]
    assert "response could not be decoded" in warnings[0]
    assert "bounds may have changed" in warnings[0]
    assert "may or may not have been applied" not in warnings[0]


@pytest.mark.parametrize("previous_conflict", [False, True])
@pytest.mark.parametrize("during_write", [False, True])
@pytest.mark.parametrize("status_code", [500, 502, 503, 504])
def test_deploy_bounds_server_error_warns_only_after_write(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    previous_conflict: bool,
    during_write: bool,
    status_code: int,
    caplog: pytest.LogCaptureFixture,
):
    """Only a failed write has an uncertain outcome, and neither failure retries.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        previous_conflict: Whether a scaling refusal preceded the server error.
        during_write: Whether the error came from the write or preliminary read.
        status_code: The server error returned by the API.
        caplog: The captured log messages.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    error = api_error(
        status_code,
        "unavailable",
        method="POST" if during_write else "GET",
        path=f"apps/{_APP_ID}/instance_bounds" if during_write else f"apps/{_APP_ID}",
    )
    if during_write:
        recorder.bounds.side_effect = (
            [_bounds_scaling_refusal(), error] if previous_conflict else [error]
        )
    else:
        client.api.apps.get.side_effect = [app(), error] if previous_conflict else error
        recorder.bounds.side_effect = _bounds_scaling_refusal()

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert recorder.bounds.call_count == int(previous_conflict) + during_write
    assert recorder.sleep.call_count == int(previous_conflict)
    recorder.submit.assert_not_called()
    assert (
        any(
            "may or may not have been applied" in message
            for message in _log_messages(caplog, logging.WARNING)
        )
        == during_write
    )


@pytest.mark.parametrize("previous_conflict", [False, True])
@pytest.mark.parametrize(
    "failure", ["connection", "timeout", "response", "decode", "interrupt"]
)
def test_deploy_failed_bounds_read_does_not_warn_about_a_write(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    previous_conflict: bool,
    failure: str,
    caplog: pytest.LogCaptureFixture,
):
    """A failed read cannot apply bounds, even after a prior write was refused.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        previous_conflict: Whether a refused write preceded the failed read.
        failure: The failure encountered while reading the app.
        caplog: The captured log messages.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    error = _unknown_deploy_outcome(
        failure, api_error(503, "unavailable", path=f"apps/{_APP_ID}")
    )
    client.api.apps.get.side_effect = [app(), error] if previous_conflict else error
    recorder.bounds.side_effect = _bounds_scaling_refusal()
    expected_error = (
        type(error) if failure in {"decode", "interrupt"} else click.exceptions.Exit
    )

    with pytest.raises(expected_error):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    assert recorder.bounds.call_count == int(previous_conflict)
    assert recorder.sleep.call_count == int(previous_conflict)
    recorder.submit.assert_not_called()
    assert not _log_messages(caplog, logging.WARNING)


@pytest.mark.parametrize("during_wait", [False, True])
def test_deploy_interrupted_bounds_does_not_retry_or_submit(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    during_wait: bool,
    caplog: pytest.LogCaptureFixture,
):
    """Interrupts preserve whether the last bounds write was refused or unanswered.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        during_wait: Whether interruption happens after the write was refused.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    recorder.bounds.side_effect = (
        _bounds_scaling_refusal() if during_wait else KeyboardInterrupt()
    )
    recorder.sleep.side_effect = KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    recorder.bounds.assert_called_once()
    assert recorder.sleep.call_count == int(during_wait)
    recorder.submit.assert_not_called()
    warnings = _log_messages(caplog, logging.WARNING)
    assert any(
        "may or may not have been applied" in message for message in warnings
    ) == (not during_wait)
    assert not any("even though this deploy failed" in message for message in warnings)


@pytest.mark.parametrize(
    "failure", ["connection", "timeout", "response", "decode", "interrupt"]
)
def test_deploy_does_not_resubmit_unknown_submission_outcomes(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    failure: str,
    caplog: pytest.LogCaptureFixture,
):
    """An SDK submit with an unknown outcome is called only once.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        failure: The kind of unknown submission outcome.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    refusal = api_error(
        409, _SCALING_DETAIL, code="app_busy", method="POST", path="deployments"
    )
    error = _unknown_deploy_outcome(failure, refusal)
    recorder.submit.side_effect = error
    expected_error = (
        type(error) if failure in {"decode", "interrupt"} else click.exceptions.Exit
    )

    with pytest.raises(expected_error):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    recorder.bounds.assert_called_once()
    recorder.submit.assert_called_once()
    recorder.sleep.assert_not_called()
    assert any(
        "even though this deploy failed" in message
        for message in _log_messages(caplog, logging.WARNING)
    )


def test_deploy_watcher_failure_does_not_resubmit(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    caplog: pytest.LogCaptureFixture,
):
    """A lost watcher response cannot resubmit an accepted deployment.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        caplog: The captured log messages.
    """
    recorder, _ = _scaling_deploy_recorder(mocker)
    watch = mocker.patch(
        "reflex_cli.utils.hosting.watch_deployment_status",
        side_effect=APIConnectionError(
            "connection lost", request=_bounds_scaling_refusal().request
        ),
    )

    with pytest.raises(APIConnectionError):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=2,
        )

    recorder.bounds.assert_called_once()
    recorder.submit.assert_called_once()
    watch.assert_called_once()
    recorder.sleep.assert_not_called()
    assert not any(
        "even though this deploy failed" in message
        for message in _log_messages(caplog, logging.WARNING)
    )


@pytest.mark.parametrize("regions", [None, ["iad"]])
def test_deploy_gcp_preserves_vmtype_and_region_notice_across_bounds_retry(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
    regions: list[str] | None,
    caplog: pytest.LogCaptureFixture,
):
    """GCP retries keep VM sizing and drop only regions, with one region notice.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The mocked build exporter.
        regions: The regions explicitly requested by the caller.
        caplog: The captured log messages.
    """
    recorder, client = _scaling_deploy_recorder(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app", return_value=app_summary(provider="gcp")
    )
    client.api.apps.get.return_value = app(
        provider="gcp", min_instances=1, max_instances=4
    )
    recorder.bounds.side_effect = [_bounds_scaling_refusal(), None]

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        regions=regions,
        vmtype="c2m2",
        min_instances=2,
    )

    assert recorder.bounds.call_count == 2
    recorder.submit.assert_called_once()
    assert recorder.submit.call_args.kwargs["vm_type"] == "c2m2"
    assert recorder.submit.call_args.kwargs["regions"] is None
    assert client.api.deployments.check.call_args.kwargs["vm_type"] == "c2m2"
    assert client.api.deployments.check.call_args.kwargs["regions"] is None
    notices = [
        message
        for message in _log_messages(caplog, logging.INFO)
        if "Ignoring" in message
    ]
    assert len(notices) == int(bool(regions))
    assert all("--region" in message and "vmtype" not in message for message in notices)
    assert mock_export_fn.call_count == 2


@pytest.mark.parametrize(
    ("min_instances", "max_instances"),
    [(1, 4), (2, None), (None, 8)],
)
def test_deploy_sets_instance_bounds_before_submitting(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    min_instances: int | None,
    max_instances: int | None,
):
    """Bounds are applied to the app before the deployment that reads them."""
    recorder, _ = _deploy_call_recorder(mocker)

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        min_instances=min_instances,
        max_instances=max_instances,
    )

    assert [call[0] for call in recorder.mock_calls] == [
        "set_instance_bounds",
        "create_deployment",
    ]
    bounds_kwargs = recorder.set_instance_bounds.call_args.kwargs
    assert bounds_kwargs["app_id"] == str(_APP_ID)
    assert bounds_kwargs["min_instances"] == min_instances
    assert bounds_kwargs["max_instances"] == max_instances
    assert bounds_kwargs["retry_scaling"] is True


def test_deploy_without_instance_bounds_flags_skips_the_call(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """An app keeps its platform defaults when neither bound is passed."""
    recorder, _ = _deploy_call_recorder(mocker)

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    recorder.set_instance_bounds.assert_not_called()
    recorder.create_deployment.assert_called_once()


def test_deploy_non_interactive_skips_provider_availability_lookup(
    mocker: MockerFixture,
    mock_export_fn: MagicMock,
):
    """A non-interactive deploy exports and submits without probing unused targets."""
    recorder, _ = _deploy_call_recorder(mocker)
    available = mocker.patch(
        "reflex_cli.utils.hosting.gcp_deploy_available",
        return_value=GcpStatus(
            configured=True, allowed=True, project_id=None, region=None, connections=[]
        ),
    )

    cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    available.assert_not_called()
    assert mock_export_fn.call_count == 2
    recorder.create_deployment.assert_called_once()


def test_deploy_failed_export_does_not_apply_instance_bounds(
    mocker: MockerFixture,
    mock_export_import_error_fn: Callable[[str, str, str, bool, bool, bool], None],
):
    """A build that never produces a deployment leaves the bounds untouched."""
    recorder, _ = _deploy_call_recorder(mocker)

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_import_error_fn,
            interactive=False,
            min_instances=3,
            max_instances=9,
        )

    recorder.set_instance_bounds.assert_not_called()
    recorder.create_deployment.assert_not_called()


@pytest.mark.parametrize(
    ("submit_result", "expected_exc"),
    [
        # The submit is refused...
        ({"side_effect": api_error(413, "too large")}, click.exceptions.Exit),
        # ...or dies before answering at all (transport error, interrupt).
        ({"side_effect": KeyError("no route")}, KeyError),
        ({"side_effect": KeyboardInterrupt()}, KeyboardInterrupt),
    ],
)
def test_deploy_warns_when_bounds_outlive_a_failed_submit(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    submit_result: dict[str, object],
    expected_exc: type[BaseException],
    caplog: pytest.LogCaptureFixture,
):
    """Bounds that stuck without a deployment are called out on every exit path."""
    _, client = _deploy_call_recorder(mocker)
    client.api.deployments.create.configure_mock(**submit_result)

    with pytest.raises(expected_exc):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=3,
        )

    assert any(
        "even though this deploy failed" in msg
        for msg in _log_messages(caplog, logging.WARNING)
    )


def test_deploy_hedges_when_the_bounds_response_is_lost(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    caplog: pytest.LogCaptureFixture,
):
    """A dropped response leaves the outcome unknown, so neither is asserted."""
    recorder, _ = _scaling_deploy_recorder(mocker)
    recorder.bounds.side_effect = KeyError("no route")

    with pytest.raises(KeyError):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=3,
        )

    warning = next(
        msg
        for msg in _log_messages(caplog, logging.WARNING)
        if "instance bounds" in msg
    )
    assert "may or may not have been applied" in warning
    recorder.submit.assert_not_called()


def test_deploy_does_not_warn_about_bounds_it_never_applied(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    caplog: pytest.LogCaptureFixture,
):
    """A deploy that failed without touching the bounds stays quiet about them."""
    recorder, _ = _deploy_call_recorder(mocker)
    recorder.create_deployment.side_effect = api_error(413, "too large")

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    assert not any(
        "instance bounds" in msg for msg in _log_messages(caplog, logging.WARNING)
    )


@pytest.mark.parametrize(
    "detail",
    [
        "set instance bounds failed: min_instances must be <= max_instances",
        "set instance bounds failed: platform does not support instance bounds",
        "set instance bounds failed: a scale operation is already running",
    ],
)
def test_deploy_rejected_instance_bounds_aborts_before_submitting(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    detail: str,
    caplog: pytest.LogCaptureFixture,
):
    """A rejected bound surfaces the server message and stops the deploy."""
    recorder, _ = _deploy_call_recorder(mocker)
    recorder.set_instance_bounds.return_value = detail

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            min_instances=5,
            max_instances=1,
        )

    assert _log_messages(caplog, logging.ERROR) == [detail]
    recorder.create_deployment.assert_not_called()


def test_deploy_forwards_strategy_to_create_deployment(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """--strategy reaches the deployment submit without a config file."""
    recorder, _ = _deploy_call_recorder(mocker)

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        strategy="rolling",
    )

    assert recorder.create_deployment.call_args.kwargs["strategy"] == "rolling"


def test_deploy_applies_full_deploy_before_reserving_the_hostname(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """The hosting mode is written first: the reserved URL is compiled in."""
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app", provider="gcp"),
    )
    client.api.apps.set_full_deploy.return_value = FullDeployChange(
        full_deploy=True, stopped=False, stop_confirmed=True
    )
    client.api.apps.reserve_hostname.return_value = _RESERVATION
    recorder = MagicMock()
    recorder.attach_mock(client.api.apps.set_full_deploy, "set_app_full_deploy")
    recorder.attach_mock(client.api.apps.reserve_hostname, "get_hostname")

    cli.deploy(
        app_name="fake-app",
        export_fn=mock_export_fn,
        interactive=False,
        full_deploy=True,
    )

    assert [call[0] for call in recorder.mock_calls] == [
        "set_app_full_deploy",
        "get_hostname",
    ]
    recorder.set_app_full_deploy.assert_called_once_with(_APP_ID, True)


def test_deploy_validates_arguments_before_changing_the_hosting_mode(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """A rejected argument must not take a running app down first."""
    client = _common_deploy_mocks(mocker)
    mocker.patch(
        "reflex_cli.utils.hosting.search_app",
        return_value=app_summary("fake-app", provider="gcp"),
    )
    client.api.deployments.check.side_effect = api_error(400, "unknown vmtype")

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            full_deploy=True,
            vmtype="nope",
        )

    client.api.apps.set_full_deploy.assert_not_called()
    # And no hostname was reserved for a deploy that was never going to submit.
    client.api.apps.reserve_hostname.assert_not_called()


def test_apply_full_deploy_skips_the_call_when_turning_it_off_elsewhere(
    mocker: MockFixture,
):
    """`--no-full-deploy` off GCP is a no-op, not a refusal.

    The mode is GCP-only and the provider write clears it for an app leaving
    GCP, so there is nothing to turn off -- and refusing would fail every
    Reflex Cloud deploy driven by a config file carrying `full_deploy: false`.
    """
    client = fake_client()

    assert cli._apply_full_deploy(app("myapp"), False, "fly", client) is (False)
    client.api.apps.set_full_deploy.assert_not_called()


def test_apply_full_deploy_hedges_when_the_response_is_lost(
    mocker: MockFixture, caplog: pytest.LogCaptureFixture
):
    """A dropped connection may still have stopped the app; say so."""
    client = fake_client()
    client.api.apps.set_full_deploy.side_effect = ConnectionError("dropped")

    with pytest.raises(ConnectionError):
        cli._apply_full_deploy(app("myapp"), True, "gcp", client)

    # The warning context is never entered on this path, so the hedge has to
    # come from the call itself.
    assert "Lost contact" in _log_messages(caplog, logging.WARNING)[-1]


def test_deploy_full_deploy_on_reflex_cloud_never_reaches_the_server(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
):
    """Full deploy is a provider capability, so the CLI refuses it up front."""
    recorder, client = _deploy_call_recorder(mocker)

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(
            app_name="fake-app",
            export_fn=mock_export_fn,
            interactive=False,
            full_deploy=True,
        )

    client.api.apps.set_full_deploy.assert_not_called()
    recorder.create_deployment.assert_not_called()


def test_resolve_deploy_provider_explicit_gcp_switches(mocker: MockFixture):
    """--provider gcp on a fly app switches it and returns the new provider."""
    client = fake_client()
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="fly")
    result = cli._resolve_deploy_provider(
        the_app, "gcp", interactive=False, app_was_created=True, client=client
    )
    assert result == "gcp"
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=None, service_name=None
    )


def test_resolve_deploy_provider_hostname_names_the_gcp_service(
    mocker: MockFixture,
):
    """On the deploy that first lands on GCP, --hostname doubles as the service name."""
    client = fake_client()
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="fly")
    result = cli._resolve_deploy_provider(
        the_app,
        "gcp",
        interactive=False,
        app_was_created=True,
        client=client,
        hostname="Sales-Dashboard",
    )
    assert result == "gcp"
    # Lowercased into the service-name grammar before it is sent.
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=None, service_name="sales-dashboard"
    )


def test_resolve_deploy_provider_unusable_hostname_lets_the_server_mint(
    mocker: MockFixture,
):
    """A hostname the service-name grammar refuses is skipped, not fatal."""
    client = fake_client()
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="fly")
    result = cli._resolve_deploy_provider(
        the_app,
        "gcp",
        interactive=False,
        app_was_created=True,
        client=client,
        # Valid DNS label, invalid Cloud Run service name (leading digit).
        hostname="2048game",
    )
    assert result == "gcp"
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=None, service_name=None
    )


def test_gcp_service_name_from_hostname_grammar():
    """Only hostnames Cloud Run would accept as service names pass through."""
    assert cli._gcp_service_name_from_hostname("sales-dashboard") == "sales-dashboard"
    assert cli._gcp_service_name_from_hostname("MyApp") == "myapp"
    assert cli._gcp_service_name_from_hostname(None) is None
    assert cli._gcp_service_name_from_hostname("") is None
    assert cli._gcp_service_name_from_hostname("2048game") is None
    assert cli._gcp_service_name_from_hostname("-dash") is None
    assert cli._gcp_service_name_from_hostname("dash-") is None
    assert cli._gcp_service_name_from_hostname("a" * 50) is None
    # The derived-name namespace of apps that store no name is reserved.
    assert (
        cli._gcp_service_name_from_hostname("app-8b2f4a1c-1234-5678-9abc-def012345678")
        is None
    )
    assert cli._gcp_service_name_from_hostname("app-metrics") == "app-metrics"


def test_resolve_deploy_provider_reflex_cloud_no_switch(mocker: MockFixture):
    """--provider reflex-cloud on a fly app is a no-op (already Reflex Cloud)."""
    client = fake_client()
    the_app = app("myapp", provider="fly")
    result = cli._resolve_deploy_provider(
        the_app, "reflex-cloud", interactive=False, app_was_created=False, client=client
    )
    assert result == "fly"
    client.api.apps.set_provider.assert_not_called()


@pytest.mark.parametrize("provider", [None, "fly", "gcp"])
def test_resolve_deploy_provider_non_interactive_keeps_current(
    mocker: MockFixture, provider: str | None
):
    """Non-interactive deploys keep their provider without a lookup or prompt."""
    client = fake_client()
    available = mocker.patch(
        "reflex_cli.utils.hosting.gcp_deploy_available",
        return_value=GcpStatus(
            configured=True, allowed=True, project_id=None, region=None, connections=[]
        ),
    )
    ask = mocker.patch("reflex_cli.utils.console.ask")
    the_app = app("myapp", provider=provider)
    result = cli._resolve_deploy_provider(
        the_app, None, interactive=False, app_was_created=False, client=client
    )
    assert result == provider
    available.assert_not_called()
    ask.assert_not_called()
    client.api.apps.set_provider.assert_not_called()


def test_resolve_deploy_provider_switch_failure_exits(mocker: MockFixture):
    """A rejected provider switch aborts the deploy."""
    client = fake_client()
    client.api.apps.set_provider.side_effect = api_error(403, "Enterprise required")
    the_app = app("myapp", provider="fly")
    with pytest.raises(click.exceptions.Exit):
        cli._resolve_deploy_provider(
            the_app, "gcp", interactive=False, app_was_created=True, client=client
        )


def test_resolve_deploy_provider_switch_confirm_defaults_to_cancel(
    mocker: MockFixture,
):
    """Switching a deployed app's provider requires an explicit yes (default n)."""
    client = fake_client()
    ask = mocker.patch("reflex_cli.utils.console.ask", return_value="n")
    the_app = app("myapp", provider="fly")

    with pytest.raises(click.exceptions.Exit):
        cli._resolve_deploy_provider(
            the_app, "gcp", interactive=True, app_was_created=False, client=client
        )

    client.api.apps.set_provider.assert_not_called()
    # The teardown confirmation must default to "n" so Enter alone cancels.
    assert ask.call_args.kwargs.get("default") == "n"


def test_resolve_deploy_provider_interactive_prompt_selects_gcp(mocker: MockFixture):
    """When GCP is available and the user picks it, the app switches to GCP."""
    client = fake_client()
    available = mocker.patch(
        "reflex_cli.utils.hosting.gcp_deploy_available",
        return_value=GcpStatus(
            configured=True,
            allowed=True,
            project_id=None,
            region="us-central1",
            connections=[],
        ),
    )
    mocker.patch("reflex_cli.utils.console.ask", return_value="gcp")
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="fly")
    result = cli._resolve_deploy_provider(
        the_app, None, interactive=True, app_was_created=True, client=client
    )
    assert result == "gcp"
    available.assert_called_once_with(client)
    client.api.apps.set_provider.assert_called_once()


def test_restore_provider_on_failure_restores_on_error(mocker: MockFixture):
    """A failure after a switch re-pins the previous provider, then re-raises."""
    client = fake_client()
    client.api.apps.set_provider.return_value = ProviderChange(provider="fly")
    the_app = app("myapp")
    error = ValueError("boom")

    with (
        pytest.raises(ValueError),
        cli._restore_provider_on_failure(the_app, "fly", client),
    ):
        raise error

    client.api.apps.set_provider.assert_called_once_with(_APP_ID, "fly")


def test_restore_provider_on_failure_noop_without_switch(mocker: MockFixture):
    """With no prior switch, a failure leaves the provider untouched."""
    client = fake_client()
    the_app = app("myapp")
    error = ValueError("boom")

    with (
        pytest.raises(ValueError),
        cli._restore_provider_on_failure(the_app, None, client),
    ):
        raise error

    client.api.apps.set_provider.assert_not_called()


def test_restore_provider_on_failure_noop_on_success(mocker: MockFixture):
    """On success the provider is left as the newly-switched one."""
    client = fake_client()
    the_app = app("myapp")

    with cli._restore_provider_on_failure(the_app, "fly", client):
        pass

    client.api.apps.set_provider.assert_not_called()


def test_resolve_deploy_provider_named_connection_is_pinned(mocker: MockFixture):
    """--gcp-connection resolves to a connection id and rides the switch."""
    client = fake_client()
    mocker.patch(
        "reflex_cli.utils.hosting.list_gcp_connections",
        return_value=[
            GcpConnection(
                id=uuid.UUID(int=61),
                name="eu-prod",
                is_default=False,
                project_id="p2",
                region="europe-west1",
            )
        ],
    )
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="fly")

    result = cli._resolve_deploy_provider(
        the_app,
        "gcp",
        interactive=False,
        app_was_created=True,
        client=client,
        gcp_connection="eu-prod",
    )

    assert result == "gcp"
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=uuid.UUID(int=61), service_name=None
    )


def test_resolve_deploy_provider_repoints_without_a_provider_switch(
    mocker: MockFixture,
):
    """An app already on GCP is still repointed when a connection is named."""
    client = fake_client()
    mocker.patch(
        "reflex_cli.utils.hosting.list_gcp_connections",
        return_value=[
            GcpConnection(
                id=uuid.UUID(int=62),
                name="eu-prod",
                is_default=False,
                project_id="p",
                region="europe-west1",
            )
        ],
    )
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="gcp")

    result = cli._resolve_deploy_provider(
        the_app,
        "gcp",
        interactive=False,
        app_was_created=False,
        client=client,
        gcp_connection="eu-prod",
    )

    assert result == "gcp"
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=uuid.UUID(int=62), service_name=None
    )


def test_resolve_deploy_provider_gcp_redeploy_keeps_the_pinned_name(
    mocker: MockFixture,
):
    """An app already on GCP never re-sends a service name.

    The name is pinned to a live service by then, so a --hostname on a later
    deploy must not reach the server as a rename request.
    """
    client = fake_client()
    mocker.patch(
        "reflex_cli.utils.hosting.list_gcp_connections",
        return_value=[
            GcpConnection(
                id=uuid.UUID(int=62),
                name="eu-prod",
                is_default=False,
                project_id="p",
                region="europe-west1",
            )
        ],
    )
    client.api.apps.set_provider.return_value = ProviderChange(provider="gcp")
    the_app = app("myapp", provider="gcp")

    result = cli._resolve_deploy_provider(
        the_app,
        "gcp",
        interactive=False,
        app_was_created=False,
        client=client,
        gcp_connection="eu-prod",
        hostname="sales-dashboard",
    )

    assert result == "gcp"
    client.api.apps.set_provider.assert_called_once_with(
        _APP_ID, "gcp", provider_account_id=uuid.UUID(int=62), service_name=None
    )


def test_resolve_deploy_provider_unknown_connection_aborts(mocker: MockFixture):
    """A connection name nothing matches stops the deploy before it starts."""
    client = fake_client()
    mocker.patch(
        "reflex_cli.utils.hosting.list_gcp_connections",
        return_value=[
            GcpConnection(
                id=uuid.UUID(int=61),
                name="us-prod",
                is_default=False,
                project_id="p",
                region="europe-west1",
            )
        ],
    )
    the_app = app("myapp", provider="fly")

    with pytest.raises(click.exceptions.Exit):
        cli._resolve_deploy_provider(
            the_app,
            "gcp",
            interactive=False,
            app_was_created=True,
            client=client,
            gcp_connection="eu-prod",
        )

    client.api.apps.set_provider.assert_not_called()


def test_resolve_deploy_provider_connection_requires_gcp(mocker: MockFixture):
    """--gcp-connection on a Reflex Cloud deploy is refused, not ignored."""
    client = fake_client()
    mock_list = mocker.patch("reflex_cli.utils.hosting.list_gcp_connections")
    the_app = app("myapp", provider="fly")

    with pytest.raises(click.exceptions.Exit):
        cli._resolve_deploy_provider(
            the_app,
            "reflex-cloud",
            interactive=False,
            app_was_created=False,
            client=client,
            gcp_connection="eu-prod",
        )

    mock_list.assert_not_called()
    client.api.apps.set_provider.assert_not_called()


def test_resolve_deploy_provider_unreadable_connections_abort(mocker: MockFixture):
    """A failed connection lookup aborts rather than silently using the default."""
    client = fake_client()
    mocker.patch(
        "reflex_cli.utils.hosting.list_gcp_connections", side_effect=Exception("boom")
    )
    the_app = app("myapp", provider="gcp")

    with pytest.raises(click.exceptions.Exit):
        cli._resolve_deploy_provider(
            the_app,
            "gcp",
            interactive=False,
            app_was_created=False,
            client=client,
            gcp_connection="eu-prod",
        )

    client.api.apps.set_provider.assert_not_called()


def test_apply_full_deploy_noop_when_unset(mocker: MockFixture):
    """No --full-deploy flag leaves the app's hosting mode alone."""
    client = fake_client()
    the_app = app("myapp")

    assert cli._apply_full_deploy(the_app, None, "gcp", client) is False
    client.api.apps.set_full_deploy.assert_not_called()


def test_apply_full_deploy_requires_gcp(mocker: MockFixture):
    """--full-deploy on a Reflex Cloud deploy is refused before any call."""
    client = fake_client()
    the_app = app("myapp")

    with pytest.raises(click.exceptions.Exit):
        cli._apply_full_deploy(the_app, True, "fly", client)

    client.api.apps.set_full_deploy.assert_not_called()


def test_apply_full_deploy_reports_a_stopped_app(mocker: MockFixture):
    """A flip that stopped the app says so, for the failure warning to use."""
    client = fake_client()
    client.api.apps.set_full_deploy.return_value = FullDeployChange(
        full_deploy=True, stopped=True, stop_confirmed=True
    )
    the_app = app("myapp")

    assert cli._apply_full_deploy(the_app, True, "gcp", client) is True
    client.api.apps.set_full_deploy.assert_called_once_with(_APP_ID, True)


def test_apply_full_deploy_warns_on_an_unconfirmed_stop(
    mocker: MockFixture, caplog: pytest.LogCaptureFixture
):
    """An unconfirmed teardown is surfaced: the deploy may be refused."""
    client = fake_client()
    client.api.apps.set_full_deploy.return_value = FullDeployChange(
        full_deploy=True, stopped=True, stop_confirmed=False
    )

    assert cli._apply_full_deploy(app("myapp"), True, "gcp", client)
    assert "did not confirm" in _log_messages(caplog, logging.WARNING)[-1]


def test_apply_full_deploy_refusal_aborts(mocker: MockFixture):
    """A server refusal stops the deploy instead of exporting for the old mode."""
    client = fake_client()
    client.api.apps.set_full_deploy.side_effect = api_error(403, "Enterprise required")

    with pytest.raises(click.exceptions.Exit):
        cli._apply_full_deploy(app("myapp"), True, "gcp", client)


def test_warn_if_full_deploy_outlives_deploy(caplog: pytest.LogCaptureFixture):
    """A stopped app whose deploy then failed is reported as still down."""
    error = RuntimeError("export failed")

    with (
        pytest.raises(RuntimeError),
        cli._warn_if_full_deploy_outlives_deploy("myapp", True),
    ):
        raise error

    assert "stays down" in _log_messages(caplog, logging.WARNING)[-1]


def test_warn_if_full_deploy_outlives_deploy_stays_quiet_when_nothing_stopped(
    caplog: pytest.LogCaptureFixture,
):
    """Nothing was stopped, so a failed deploy left nothing behind to report."""
    error = RuntimeError("export failed")

    with (
        pytest.raises(RuntimeError),
        cli._warn_if_full_deploy_outlives_deploy("myapp", False),
    ):
        raise error

    assert _log_messages(caplog, logging.WARNING) == []


def test_deploy_expired_token_says_to_log_in(
    mocker: MockerFixture,
    mock_export_fn: Callable[[str, str, str, bool, bool, bool, bool], None],
    caplog: pytest.LogCaptureFixture,
):
    """A token that expires mid-deploy is named as one, not as a deploy failure.

    Args:
        mocker: The pytest-mock fixture.
        mock_export_fn: The export the deploy drives.
        caplog: The pytest log capture fixture.
    """
    client = _common_deploy_mocks(mocker)
    mocker.patch("reflex_cli.utils.hosting.search_app", return_value=None)
    client.api.apps.create.side_effect = api_error(401, "expired")

    with pytest.raises(click.exceptions.Exit):
        cli.deploy(app_name="fake-app", export_fn=mock_export_fn, interactive=False)

    assert _log_messages(caplog, logging.ERROR) == [
        "You are not authenticated. Run `reflex login` to authenticate."
    ]
