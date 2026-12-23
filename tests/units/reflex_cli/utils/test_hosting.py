from __future__ import annotations

import datetime
import json
import logging
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, mock_open
from urllib.parse import parse_qs, urlsplit

import click
import pytest
from pytest_mock import MockerFixture, MockFixture
from reflex_base.utils.log import SUCCESS
from reflex_build_sdk import (
    APIConnectionError,
    APIResponseValidationError,
    APITimeoutError,
    DeploymentTimeoutError,
    LoginDeniedError,
)
from reflex_build_sdk._sync.resources.deployments import Deployments
from reflex_build_sdk.transports import Request
from reflex_build_sdk.types import (
    DeploymentReport,
    GcpConnection,
    GcpStatus,
    LoginRequest,
)
from reflex_cli import constants
from reflex_cli.utils import hosting
from reflex_cli.utils.exceptions import TokenAccessDeniedError, TokenValidationError
from reflex_cli.utils.hosting import (
    _WATCH_UNREACHABLE_GRACE,
    ScaleParams,
    ScaleType,
    TokenSource,
    WatchOutcome,
    _report_deployment_failure,
    _strip_terminal_controls,
    as_json_document,
    authenticated_token,
    delete_token_from_config,
    deployment_status_failed,
    find_gcp_connection,
    gcp_deploy_available,
    get_auth_request_id,
    get_authenticated_client,
    get_existing_access_token,
    get_existing_access_token_with_source,
    get_selected_project,
    get_token_org_id,
    get_token_tier,
    list_gcp_connections,
    normalize_project_id,
    normalize_provider,
    provider_display_name,
    save_token_to_config,
    set_instance_bounds,
    stored_access_token,
    validate_token,
    validate_token_with_retries,
    watch_deployment_status,
)

from tests.units.reflex_build_sdk.conftest import MockAPI, MockTransport, reply
from tests.units.reflex_cli.sdk import api_error, fake_client

_client = fake_client


def test_upload_client_uses_sdk_default_transport(mocker: MockerFixture):
    """The upload client's retry wrapper preserves SDK transport selection.

    Args:
        mocker: The pytest-mock fixture.
    """
    transport = MagicMock()
    default_transport = mocker.patch(
        "reflex_cli.utils.hosting.default_transport",
        return_value=transport,
        create=True,
    )

    with hosting.upload_client(_client()):
        default_transport.assert_called_once_with()
        transport.close.assert_not_called()

    transport.close.assert_called_once_with()


@pytest.mark.parametrize("base_path", ["", "/proxy", "/nested/proxy/"])
@pytest.mark.parametrize("refusal_code", ["app_busy", "app_scaling"])
def test_upload_client_retries_submission_without_uploading_again(
    mocker: MockerFixture, tmp_path: Path, base_path: str, refusal_code: str
):
    """Scaling retries reuse the uploaded build and close their HTTP transport.

    Args:
        mocker: The pytest-mock fixture.
        tmp_path: The directory for the build archives.
        base_path: The backend URL's optional path prefix.
        refusal_code: The server's legacy or dedicated scaling refusal code.
    """
    mocker.patch.object(
        constants.Hosting, "HOSTING_SERVICE", f"https://build.example{base_path}"
    )
    deployments_path = f"{base_path.rstrip('/')}/api/v1/deployments"
    mock_api = MockAPI()
    transport = MockTransport(mock_api)
    mocker.patch("reflex_cli.utils.hosting.default_transport", return_value=transport)
    sleep = mocker.patch("time.sleep")
    client = _client()
    client.api.token = "test-token"
    deployment_id = str(uuid.UUID(int=41))
    archives = [tmp_path / name for name in ("backend.zip", "frontend.zip")]
    for archive in archives:
        archive.write_bytes(b"build")
        mock_api.add("PUT", f"/{archive.name}", reply(200))
    mock_api.add(
        "POST",
        f"{deployments_path}/reserve",
        reply(
            200,
            json={
                "deployment_id": deployment_id,
                "backend": {
                    "url": "https://storage.example/backend.zip",
                    "headers": {},
                },
                "frontend": {
                    "url": "https://storage.example/frontend.zip",
                    "headers": {},
                },
                "expires_in": 1800,
            },
        ),
    )
    mock_api.add(
        "POST",
        deployments_path,
        reply(
            409,
            headers={"x-reflex-error-code": refusal_code},
            json={
                "detail": (
                    "the app is currently being scaled; wait for the scale to finish, then deploy again"
                    if refusal_code == "app_busy"
                    else "Scaling is underway. Please retry later."
                )
            },
        ),
        reply(201, json=deployment_id),
    )

    with hosting.upload_client(client) as uploader:
        result = uploader.deployments.create(
            uuid.UUID(int=51), backend=archives[0], frontend=archives[1]
        )

    assert str(result) == deployment_id
    paths = [urlsplit(request.url).path for request in mock_api.requests]
    assert paths.count(f"{deployments_path}/reserve") == 1
    assert paths.count("/backend.zip") == paths.count("/frontend.zip") == 1
    submits = mock_api.requests[-2:]
    assert paths[-2:] == [deployments_path] * 2
    assert [request.method for request in submits] == ["POST"] * 2
    assert submits[0].url == submits[1].url
    assert submits[0].headers["X-Request-ID"] == submits[1].headers["X-Request-ID"]
    assert submits[0].content == submits[1].content
    assert isinstance(submits[0].content, bytes)
    assert parse_qs(submits[0].content.decode())["stored_build_id"] == [deployment_id]
    sleep.assert_called_once_with(15)
    assert mock_api.closed


@pytest.mark.parametrize(
    "config_content, expected_token",
    [
        ('{"access_token": "valid_token"}', "valid_token"),
        ("{}", ""),
        (None, ""),
    ],
)
def test_get_existing_access_token(
    mocker: MockerFixture, config_content: str | None, expected_token: str
):
    mocker.patch("os.environ.get", return_value="")
    mocker.patch("pathlib.Path.open", mock_open(read_data=config_content))
    assert get_existing_access_token() == expected_token

    mocker.patch("pathlib.Path.open", side_effect=FileNotFoundError("Test exception"))
    assert get_existing_access_token() == ""


def test_get_existing_access_token_prefers_the_environment(
    monkeypatch: pytest.MonkeyPatch,
):
    """An exported token is an explicit choice; the config file is ambient state.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_ACCESS_TOKEN", "env_token")
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "config_token"}')

    assert get_existing_access_token_with_source() == (
        "env_token",
        TokenSource.ENVIRONMENT,
    )


def test_get_existing_access_token_falls_back_to_the_config_file(
    monkeypatch: pytest.MonkeyPatch,
):
    """Without the environment variable the stored token is used.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_ACCESS_TOKEN", raising=False)
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "config_token"}')

    assert get_existing_access_token_with_source() == (
        "config_token",
        TokenSource.CONFIG,
    )


def test_get_existing_access_token_ignores_an_empty_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
):
    """An empty export is not a token and must not shadow the config file.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_ACCESS_TOKEN", "")
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "config_token"}')

    assert get_existing_access_token_with_source() == (
        "config_token",
        TokenSource.CONFIG,
    )


def test_get_existing_access_token_with_no_token_anywhere(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("REFLEX_ACCESS_TOKEN", raising=False)
    mocker.patch("pathlib.Path.open", side_effect=FileNotFoundError("Test exception"))

    assert get_existing_access_token_with_source() == ("", TokenSource.NONE)


@pytest.mark.parametrize(
    "config_content, expected",
    [
        ('{"access_token": "valid_token"}', {}),
        ('{"access_token": "valid_token", "project": "p1"}', {"project": "p1"}),
        ('{"another_key": "value"}', {"another_key": "value"}),
    ],
)
def test_delete_token_from_config(config_content: str, expected: dict):
    """Only the token is removed; everything else in the config survives.

    Args:
        config_content: The starting contents of the config file.
        expected: The config expected to remain afterwards.
    """
    constants.Hosting.HOSTING_JSON.write_text(config_content)

    delete_token_from_config()

    assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == expected


@pytest.mark.parametrize(
    "stored_token, token, removed",
    [
        ("old_token", "old_token", True),
        ("new_token", "old_token", False),
        ("new_token", "", False),
        ("", "", True),
        (None, "old_token", False),
    ],
)
def test_delete_token_from_config_only_removes_matching_token(
    stored_token: str | None, token: str, removed: bool
):
    """Conditional deletion preserves a different token and unrelated settings.

    Args:
        stored_token: The token stored in the config, or None if absent.
        token: The token expected to be removed.
        removed: Whether the stored token should be removed.
    """
    config = {"project": "p1"}
    if stored_token is not None:
        config["access_token"] = stored_token
    original = json.dumps(config, indent=2)
    constants.Hosting.HOSTING_JSON.write_text(original)

    delete_token_from_config(token)

    if removed:
        assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == {
            "project": "p1"
        }
    else:
        assert constants.Hosting.HOSTING_JSON.read_text() == original


@pytest.mark.parametrize("token", [None, "old_token"])
def test_delete_token_from_config_without_a_config_file(token: str | None):
    """Deleting when no config exists is a no-op rather than an error.

    Args:
        token: The optional token expected to be removed.
    """
    assert not constants.Hosting.HOSTING_JSON.exists()

    delete_token_from_config(token)

    assert not constants.Hosting.HOSTING_JSON.exists()


def test_delete_token_from_config_keeps_the_config_when_the_write_fails(
    mocker: MockerFixture,
):
    """A failed delete must leave the existing config readable, not truncated.

    Args:
        mocker: Pytest mocker fixture.
    """
    original = '{"access_token": "good_token", "project": "p1"}'
    constants.Hosting.HOSTING_JSON.write_text(original)
    mocker.patch("json.dump", side_effect=OSError("disk full"))

    delete_token_from_config()

    assert constants.Hosting.HOSTING_JSON.read_text() == original
    assert list(constants.Hosting.HOSTING_JSON.parent.iterdir()) == [
        constants.Hosting.HOSTING_JSON
    ]


def test_delete_token_from_config_keeps_an_unreadable_config(
    mocker: MockerFixture,
):
    """A config that cannot be parsed is left alone rather than replaced.

    Args:
        mocker: Pytest mocker fixture.
    """
    malformed = '{"access_token": "good_token", "project": "p1"'
    constants.Hosting.HOSTING_JSON.write_text(malformed)

    delete_token_from_config()

    assert constants.Hosting.HOSTING_JSON.read_text() == malformed


def test_save_token_to_config_recovers_from_an_unreadable_config():
    """Re-authenticating still works when the config is malformed."""
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "good_token"')

    save_token_to_config("new_token")

    assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == {
        "access_token": "new_token"
    }


def test_stored_access_token_distinguishes_absent_from_unreadable():
    """A missing config reads as no token; a malformed one is an error."""
    assert stored_access_token() == ""

    constants.Hosting.HOSTING_JSON.write_text('{"project": "p1"}')
    assert stored_access_token() == ""

    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "tok"}')
    assert stored_access_token() == "tok"

    constants.Hosting.HOSTING_JSON.write_text("{not json")
    with pytest.raises(ValueError):
        stored_access_token()

    # Valid JSON that is not an object is still unusable, not empty.
    constants.Hosting.HOSTING_JSON.write_text('["not", "an", "object"]')
    with pytest.raises(ValueError):
        stored_access_token()


def test_delete_token_from_config_tolerates_an_unremovable_legacy_file(
    mocker: MockerFixture,
):
    """The legacy cleanup must not abort the token removal it follows.

    Args:
        mocker: Pytest mocker fixture.
    """
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "valid_token"}')
    constants.Hosting.HOSTING_JSON_V0.write_text("{}")
    mocker.patch("pathlib.Path.unlink", side_effect=PermissionError("denied"))

    delete_token_from_config()

    assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == {}


def test_delete_token_from_config_removes_the_legacy_file():
    """The pre-v1 hosting file is removed alongside the token."""
    constants.Hosting.HOSTING_JSON.write_text('{"access_token": "valid_token"}')
    constants.Hosting.HOSTING_JSON_V0.write_text("{}")

    delete_token_from_config()

    assert not constants.Hosting.HOSTING_JSON_V0.exists()


def test_save_token_to_config_creates_the_config():
    """Saving works when neither the directory nor the file exists yet."""
    save_token_to_config("test_token")

    assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == {
        "access_token": "test_token"
    }


def test_save_token_to_config_preserves_other_keys():
    """Saving a token leaves unrelated config entries untouched."""
    constants.Hosting.HOSTING_JSON.write_text(
        '{"access_token": "old_token", "project": "p1"}'
    )

    save_token_to_config("new_token")

    assert json.loads(constants.Hosting.HOSTING_JSON.read_text()) == {
        "access_token": "new_token",
        "project": "p1",
    }


def test_save_token_to_config_keeps_the_old_token_when_the_write_fails(
    mocker: MockerFixture,
):
    """A failed write must not truncate the credentials already on disk.

    Args:
        mocker: Pytest mocker fixture.
    """
    original = '{"access_token": "good_token", "project": "p1"}'
    constants.Hosting.HOSTING_JSON.write_text(original)
    mocker.patch("json.dump", side_effect=OSError("disk full"))

    save_token_to_config("new_token")

    assert constants.Hosting.HOSTING_JSON.read_text() == original
    # The temporary file used for the atomic replace is cleaned up.
    assert list(constants.Hosting.HOSTING_JSON.parent.iterdir()) == [
        constants.Hosting.HOSTING_JSON
    ]


def test_authenticated_token_found_and_valid(mocker: MockFixture):
    """A stored token that validates comes back with the identity behind it.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token", return_value="valid_token"
    )
    mocker.patch("reflex_cli.utils.hosting._validate", return_value=_client().me)

    token, info = authenticated_token()

    assert token == "valid_token"
    assert info["tier"] == "Pro"
    assert info["user_id"] == str(uuid.UUID(int=1))


def test_authenticated_token_not_found(mocker: MockFixture):
    """With nothing stored there is nothing to validate.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch("reflex_cli.utils.hosting.get_existing_access_token", return_value="")

    assert authenticated_token() == ("", {})


def test_authenticated_token_found_but_invalid(mocker: MockFixture):
    """A refused token is reported as no token at all, and is discarded.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token", return_value="bad_token"
    )
    mocker.patch(
        "reflex_cli.utils.hosting._validate",
        side_effect=TokenAccessDeniedError("access denied", request_id="req-1"),
    )
    delete_token = mocker.patch("reflex_cli.utils.hosting.delete_token_from_config")

    assert authenticated_token() == ("", {})
    delete_token.assert_called_once_with("bad_token")


@pytest.mark.parametrize("interactive", [True, False])
def test_validation_failure_preserves_a_replacement_token(
    mocker: MockFixture, interactive: bool
):
    """A token saved during validation survives rejection of the previous token.

    Args:
        mocker: Pytest mocker fixture.
        interactive: Whether to use the interactive validation helper.
    """
    save_token_to_config("old_token")
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("old_token", TokenSource.CONFIG),
    )

    def replace_token_and_reject(access_token: str, api=None):
        """Simulate a concurrent login before the validation response arrives.

        Args:
            access_token: The token being validated.
            api: The optional client used for validation.

        Raises:
            TokenAccessDeniedError: When the old token is rejected.
        """
        assert access_token == "old_token"
        save_token_to_config("new_token")
        msg = "access denied"
        raise TokenAccessDeniedError(msg, request_id="req-1")

    mocker.patch(
        "reflex_cli.utils.hosting._validate", side_effect=replace_token_and_reject
    )

    if interactive:
        assert validate_token_with_retries("old_token") == {}
    else:
        with pytest.raises(click.exceptions.Exit):
            get_authenticated_client(token=None, interactive=False)
    assert stored_access_token() == "new_token"


def test_authenticated_token_found_but_validation_fails(mocker: MockFixture):
    """A validation that could not be completed is not an identity.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token", return_value="some_token"
    )
    mocker.patch(
        "reflex_cli.utils.hosting._validate",
        side_effect=TokenValidationError("server error", request_id="req-1"),
    )

    assert authenticated_token() == ("", {})


def test_authenticate_without_token_in_non_interactive_mode(mocker: MockerFixture):
    """Non-interactive with nothing to authenticate with is an error, not a prompt.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("", TokenSource.NONE),
    )
    with pytest.raises(click.exceptions.Exit):
        get_authenticated_client(token=None, interactive=False)


def test_authenticate_with_env_token_in_non_interactive_mode(mocker: MockerFixture):
    """An exported token is enough to authenticate without a browser.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("env_token", TokenSource.ENVIRONMENT),
    )
    client = _client()
    new_client = mocker.patch(
        "reflex_cli.utils.hosting.new_client", return_value=client.api
    )
    validate = mocker.patch(
        "reflex_cli.utils.hosting._validate", return_value=client.me
    )
    browser = mocker.patch("reflex_cli.utils.hosting._authenticate_on_browser")

    result = get_authenticated_client(token=None, interactive=False)

    assert result.api is client.api
    assert result.me is client.me
    new_client.assert_called_once_with("env_token")
    validate.assert_called_once_with("env_token", client.api)
    browser.assert_not_called()


@pytest.mark.parametrize(
    ("token", "source"),
    [
        (None, TokenSource.ENVIRONMENT),
        ("bogus-token", TokenSource.OPTION),
    ],
)
def test_rejected_token_in_non_interactive_mode_does_not_prompt(
    mocker: MockerFixture,
    caplog: pytest.LogCaptureFixture,
    token: str | None,
    source: TokenSource,
):
    """A rejected token fails straight away instead of starting a browser login.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
        token: The token passed with --token, if any.
        source: Where the rejected token came from.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("bogus-token", TokenSource.ENVIRONMENT),
    )
    mocker.patch(
        "reflex_cli.utils.hosting._validate",
        side_effect=TokenAccessDeniedError("access denied", request_id="req-1"),
    )
    browser = mocker.patch(
        "reflex_cli.utils.hosting._authenticate_on_browser", return_value=("", None)
    )

    with pytest.raises(click.exceptions.Exit) as exc_info:
        get_authenticated_client(token=token, interactive=False)

    assert exc_info.value.exit_code == 1
    browser.assert_not_called()
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].startswith(
        f"The access token from the {source.value} was rejected: access denied (auth request id: req-1)"
    )
    assert "reflex login" in errors[0]


def test_rejected_config_token_in_non_interactive_mode_is_removed(
    mocker: MockerFixture,
):
    """A saved token the control plane refuses is dropped from the config.

    Args:
        mocker: Pytest mocker fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("stale-token", TokenSource.CONFIG),
    )
    mocker.patch(
        "reflex_cli.utils.hosting._validate",
        side_effect=TokenAccessDeniedError("access denied", request_id="req-1"),
    )
    delete = mocker.patch("reflex_cli.utils.hosting.delete_token_from_config")

    with pytest.raises(click.exceptions.Exit):
        get_authenticated_client(token=None, interactive=False)

    delete.assert_called_once_with("stale-token")


def test_unvalidated_token_in_non_interactive_mode_is_not_called_rejected(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """A timeout or server error fails without calling the token rejected.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    mocker.patch(
        "reflex_cli.utils.hosting.get_existing_access_token_with_source",
        return_value=("saved-token", TokenSource.CONFIG),
    )
    mocker.patch(
        "reflex_cli.utils.hosting._validate",
        side_effect=TokenValidationError("server error", request_id="req-2"),
    )
    delete = mocker.patch("reflex_cli.utils.hosting.delete_token_from_config")
    browser = mocker.patch("reflex_cli.utils.hosting._authenticate_on_browser")

    with pytest.raises(click.exceptions.Exit) as exc_info:
        get_authenticated_client(token=None, interactive=False)

    assert exc_info.value.exit_code == 1
    delete.assert_not_called()
    browser.assert_not_called()
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == [
        "Unable to validate the access token from the config file: server error (auth request id: req-2). Please try again later."
    ]


def test_scale_arguments_are_pure_when_type_is_unspecified():
    """Reading the scale arguments must not settle the type on the object."""
    scale_params = ScaleParams(vm_type="shared-1x")

    first = scale_params.as_scale_arguments()
    second = scale_params.as_scale_arguments()

    assert scale_params.type is None
    assert first == second == {"regions": {}}


def test_scale_arguments_by_size():
    """A size scale names the machine rather than the regions."""
    scale_params = ScaleParams(type=ScaleType.SIZE, vm_type="c1m1")

    assert scale_params.as_scale_arguments() == {"vm_type": "c1m1"}


def test_normalize_provider():
    """User-facing provider names map to backend values (or None if unknown)."""
    from reflex_cli.utils.hosting import PROVIDER_GCP, PROVIDER_REFLEX_CLOUD

    assert normalize_provider("reflex-cloud") == PROVIDER_REFLEX_CLOUD
    assert normalize_provider("Reflex") == PROVIDER_REFLEX_CLOUD
    assert normalize_provider("GCP") == PROVIDER_GCP
    assert normalize_provider("google-cloud") == PROVIDER_GCP
    assert normalize_provider("aws") is None
    # The backend wire value is not exposed as a user-facing name.
    assert normalize_provider("fly") is None


def test_provider_display_name():
    """Backend provider values render human-facing labels, defaulting to Cloud."""
    assert provider_display_name("gcp") == "Google Cloud (GCP)"
    assert provider_display_name("fly") == "Reflex Cloud"
    assert provider_display_name(None) == "Reflex Cloud"


def test_get_token_org_and_tier():
    """org_id/tier come from the identity behind the token, None when absent."""
    client = _client(org_id="org-1", tier="Enterprise")
    assert get_token_org_id(client) == "org-1"
    assert get_token_tier(client) == "Enterprise"
    assert get_token_org_id(_client(org_id="")) is None
    assert get_token_tier(_client(tier="")) is None


def _status(**fields: object) -> GcpStatus:
    """Build an org's GCP status.

    Args:
        fields: Overrides for the status fields.

    Returns:
        The status.
    """
    defaults: dict[str, object] = {
        "configured": True,
        "allowed": True,
        "project_id": None,
        "region": None,
        "connections": [],
    }
    defaults.update(fields)
    return GcpStatus(**defaults)  # pyright: ignore[reportArgumentType]


def test_gcp_deploy_available_configured_and_allowed():
    """GCP is offered only when it's both connected and tier-allowed."""
    client = _client(org_id="o")
    status = _status(region="us-central1")
    client.api.providers.gcp_status.return_value = status

    assert gcp_deploy_available(client) is status


def test_gcp_deploy_available_not_allowed():
    """A connected-but-not-allowed org does not get GCP offered."""
    client = _client(org_id="o")
    client.api.providers.gcp_status.return_value = _status(allowed=False)

    assert gcp_deploy_available(client) is None


def test_gcp_deploy_available_swallows_errors():
    """A lookup failure falls back to no GCP rather than aborting the deploy."""
    client = _client(org_id="o")
    client.api.providers.gcp_status.side_effect = api_error(500, "boom")

    assert gcp_deploy_available(client) is None


def test_gcp_deploy_available_without_org():
    """No resolvable org id means GCP cannot be offered."""
    assert gcp_deploy_available(_client(org_id="")) is None


def _connection(name: str, number: int) -> GcpConnection:
    """Build a GCP connection.

    Args:
        name: The connection's name.
        number: Seeds its id.

    Returns:
        The connection.
    """
    return GcpConnection(
        id=uuid.UUID(int=number),
        name=name,
        is_default=False,
        project_id="p",
        region="us-central1",
    )


def test_list_gcp_connections_reads_the_status():
    """Connections come from the member-visible GCP status."""
    client = _client(org_id="org-1")
    connection = _connection("prod", 1)
    client.api.providers.gcp_status.return_value = _status(connections=[connection])

    assert list_gcp_connections(client) == [connection]


def test_list_gcp_connections_without_org():
    """No resolvable org id means there is nothing to list."""
    assert list_gcp_connections(_client(org_id="")) == []


def test_list_gcp_connections_explicit_org():
    """An explicit org id wins over the token's own."""
    client = _client(org_id="token-org")
    client.api.providers.gcp_status.return_value = _status()

    assert list_gcp_connections(client, org_id="other-org") == []
    client.api.providers.gcp_status.assert_called_once_with("other-org")


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [
        ("prod", 1),
        ("PROD", 1),
        ("  prod  ", 1),
        ("staging", 2),
        ("nope", None),
    ],
)
def test_find_gcp_connection(wanted: str, expected: int | None):
    """Connections match on id first, then on name, case-insensitively.

    Args:
        wanted: The name or id the user asked for.
        expected: The seed of the connection that should match, if any.
    """
    connections = [_connection("prod", 1), _connection("Staging", 2)]
    match = find_gcp_connection(connections, wanted)

    assert (match.id if match else None) == (
        uuid.UUID(int=expected) if expected else None
    )


def test_find_gcp_connection_by_id():
    """A connection is found by its id as well as by its name."""
    connections = [_connection("prod", 1), _connection("Staging", 2)]

    match = find_gcp_connection(connections, str(uuid.UUID(int=2)))

    assert match is not None
    assert match.name == "Staging"


@pytest.mark.parametrize(
    ("min_instances", "max_instances", "expected"),
    [
        (0, 5, {"min_instances": 0, "max_instances": 5}),
        (2, None, {"min_instances": 2, "max_instances": 9}),
        (None, 10, {"min_instances": 3, "max_instances": 10}),
    ],
)
def test_set_instance_bounds_keeps_the_bound_it_was_not_given(
    min_instances: int | None,
    max_instances: int | None,
    expected: dict[str, int],
):
    """The endpoint replaces both bounds, so the app supplies the missing one.

    Args:
        min_instances: The minimum the caller asked for, if any.
        max_instances: The maximum the caller asked for, if any.
        expected: The bounds that should be sent.
    """
    client = _client()
    client.api.apps.get.return_value.min_instances = 3
    client.api.apps.get.return_value.max_instances = 9

    assert (
        set_instance_bounds(
            "app-1",
            client,
            min_instances=min_instances,
            max_instances=max_instances,
        )
        is None
    )
    client.api.apps.set_instance_bounds.assert_called_once_with("app-1", **expected)


@pytest.mark.parametrize(
    ("status_code", "detail"),
    [
        (400, "min_instances must be less than or equal to max_instances"),
        (400, "platform does not support instance bounds"),
        (409, "a scale operation is already running for this app"),
    ],
)
def test_set_instance_bounds_error(status_code: int, detail: str):
    """Validation, unsupported-platform and conflict details reach the caller.

    Args:
        status_code: The status the API refused with.
        detail: The API's explanation.
    """
    client = _client()
    client.api.apps.set_instance_bounds.side_effect = api_error(status_code, detail)

    result = set_instance_bounds("app-1", client, min_instances=1, max_instances=0)

    assert result is not None
    assert result.startswith("set instance bounds failed")
    assert detail in result


def test_set_instance_bounds_preserves_scaling_refusal():
    """The deploy retry receives the typed refusal, including its request id."""
    client = _client()
    error = api_error(
        409,
        "the app is being scaled; change instance bounds after it finishes",
        code="instance_bounds_scale_conflict",
        method="POST",
        path="apps/app-1/instance_bounds",
    )
    client.api.apps.set_instance_bounds.side_effect = error

    with pytest.raises(type(error)) as raised:
        set_instance_bounds("app-1", client, min_instances=2)

    assert raised.value is error
    client.api.apps.set_instance_bounds.assert_called_once()


@pytest.mark.parametrize("status_code", [500, 502, 503, 504])
def test_set_instance_bounds_preserves_server_errors(
    status_code: int, caplog: pytest.LogCaptureFixture
):
    """A server error cannot confirm whether the bounds write took effect.

    Args:
        status_code: The server error returned after the write.
        caplog: The captured log messages.
    """
    client = _client()
    error = api_error(
        status_code,
        "unavailable",
        method="POST",
        path="apps/app-1/instance_bounds",
    )
    client.api.apps.set_instance_bounds.side_effect = error

    with pytest.raises(type(error)) as raised:
        set_instance_bounds("app-1", client, min_instances=2)

    assert raised.value is error
    client.api.apps.set_instance_bounds.assert_called_once()
    assert any(
        record.levelno == logging.WARNING
        and "may or may not have been applied" in record.getMessage()
        for record in caplog.records
    )


@pytest.mark.parametrize("error_type", [APIConnectionError, APITimeoutError])
def test_set_instance_bounds_preserves_uncertain_outcomes(
    error_type: type[APIConnectionError],
):
    """A write without a usable answer must reach the deploy's uncertainty guard.

    Args:
        error_type: The SDK failure that leaves the write's result unknown.
    """
    client = _client()
    response = api_error(200, "invalid response").response
    error = error_type("lost response", request=response.request)
    client.api.apps.set_instance_bounds.side_effect = error

    with pytest.raises(error_type) as raised:
        set_instance_bounds("app-1", client, min_instances=2)

    assert raised.value is error
    client.api.apps.set_instance_bounds.assert_called_once()


@pytest.mark.parametrize("during_write", [False, True])
def test_set_instance_bounds_warns_about_undecodable_success(
    during_write: bool, caplog: pytest.LogCaptureFixture
):
    """An undecodable write response still carries the server's success status.

    Args:
        during_write: Whether decoding failed after the write or preliminary read.
        caplog: The captured log messages.
    """
    client = _client()
    client.api.apps.get.return_value.name = "my-app"
    response = api_error(
        200,
        "invalid response",
        method="POST" if during_write else "GET",
        path="apps/app-1/instance_bounds" if during_write else "apps/app-1",
    ).response
    error = APIResponseValidationError("invalid response", response=response)
    operation = (
        client.api.apps.set_instance_bounds if during_write else client.api.apps.get
    )
    operation.side_effect = error

    with pytest.raises(APIResponseValidationError) as raised:
        set_instance_bounds("app-1", client, min_instances=2)

    assert raised.value is error
    assert client.api.apps.set_instance_bounds.call_count == int(during_write)
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
    ]
    if during_write:
        assert len(warnings) == 1
        assert "server reported success" in warnings[0]
        assert "response could not be decoded" in warnings[0]
        assert "bounds may have changed" in warnings[0]
        assert "my-app" in warnings[0]
        assert "may or may not have been applied" not in warnings[0]
    else:
        assert not warnings


def test_validate_token_names_the_product_it_logs_in_through(
    mocker: MockerFixture,
):
    """The identity call records which product the login came from.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = MagicMock()
    client.__enter__.return_value = client
    client.auth.me.return_value = _client(tier="Enterprise").me
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)
    mocker.patch(
        "reflex_cli.utils.hosting.is_reflex_enterprise_installed", return_value=False
    )

    assert validate_token("some-token")["tier"] == "Enterprise"
    client.auth.me.assert_called_once_with(source="reflex")


def test_validate_token_with_retries_warns_with_request_id(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """A failed validation surfaces the request id for support correlation.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    client = MagicMock()
    client.__enter__.return_value = client
    client.auth.me.side_effect = api_error(500, "boom")
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    assert validate_token_with_retries("some-token") == {}

    request_id = get_auth_request_id()
    assert request_id
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings
    assert request_id in warnings[-1]


def test_validate_token_with_retries_access_denied_reports_request_id(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """The access denied error message includes the auth request id.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    client = MagicMock()
    client.__enter__.return_value = client
    client.auth.me.side_effect = api_error(403, "denied")
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)
    mocker.patch("reflex_cli.utils.hosting.delete_token_from_config")

    assert validate_token_with_retries("some-token") == {}

    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors
    assert get_auth_request_id() in errors[-1]


@pytest.mark.parametrize(
    ("status_code", "retryable"),
    [
        (400, False),
        (404, False),
        (422, False),
        (408, True),
        (429, True),
        (500, True),
        (503, True),
    ],
)
def test_validate_reports_the_status_of_a_refused_request(
    status_code: int, retryable: bool
):
    """A refused validation request reports its status and whether to retry.

    Args:
        status_code: The status the API answered with.
        retryable: Whether trying again later may help.
    """
    client = _client()
    client.api.auth.me.side_effect = api_error(
        status_code, "Malformed authentication request"
    )

    with pytest.raises(TokenValidationError) as exc_info:
        hosting._validate("fictional-token", client.api)

    assert not isinstance(exc_info.value, TokenAccessDeniedError)
    assert str(exc_info.value) == f"HTTP {status_code}"
    assert exc_info.value.retryable is retryable


@pytest.mark.parametrize("status_code", [401, 403])
def test_validate_does_not_call_a_rejected_token_retryable(status_code: int):
    """A token the control plane refused is not worth trying again.

    Args:
        status_code: The status the API answered with.
    """
    client = _client()
    client.api.auth.me.side_effect = api_error(status_code, "denied")

    with pytest.raises(TokenAccessDeniedError) as exc_info:
        hosting._validate("fictional-token", client.api)

    assert exc_info.value.retryable is False
    assert isinstance(exc_info.value, TokenValidationError)


def test_token_access_denied_error_is_never_retryable():
    """The error is not retryable however it is built."""
    assert TokenAccessDeniedError("access denied").retryable is False
    assert TokenAccessDeniedError("access denied", "req-1").retryable is False
    assert TokenValidationError("server error").retryable is True


@pytest.mark.parametrize("error", [APIConnectionError, APITimeoutError])
def test_validate_retries_connection_failures(error: type[APIConnectionError]):
    """A request that never got an answer is worth trying again.

    Args:
        error: The connection failure the SDK raises.
    """
    client = _client()
    client.api.auth.me.side_effect = error("no answer", request=MagicMock())

    with pytest.raises(TokenValidationError) as exc_info:
        hosting._validate("fictional-token", client.api)

    assert exc_info.value.retryable is True


@pytest.mark.parametrize(
    "detail",
    [
        "Invalid token fictional-token-abc123",
        "Authorization: Bearer fictional-token-abc123 was malformed",
        "fictional%2Dtoken%2Dabc123",
        "fictional\\u002dtoken\\u002dabc123",
        "fictional-\ntoken-abc123",
        "Basic ZmljdGlvbmFsOnBhc3M= api_key=other-credential-xyz password=hunter2",
        "x" * 5000,
    ],
)
def test_validate_does_not_surface_the_api_detail(
    caplog: pytest.LogCaptureFixture, detail: str
):
    """The API's explanation, which may echo the request, is never shown or logged.

    Args:
        caplog: Pytest log capture fixture.
        detail: An explanation that echoes what the request carried.
    """
    caplog.set_level(logging.DEBUG)
    client = _client()
    client.api.auth.me.side_effect = api_error(400, detail)

    with pytest.raises(TokenValidationError) as exc_info:
        hosting._validate("fictional-token-abc123", client.api)

    assert str(exc_info.value) == "HTTP 400"
    for record in caplog.records:
        message = record.getMessage()
        assert detail[:20] not in message
        assert "abc123" not in message
        assert "other-credential-xyz" not in message
        assert "hunter2" not in message


@pytest.mark.parametrize(
    ("status_code", "advises_retry"), [(400, False), (429, True), (503, True)]
)
def test_non_interactive_validation_failure_advises_retry_only_when_it_may_help(
    mocker: MockerFixture,
    caplog: pytest.LogCaptureFixture,
    status_code: int,
    advises_retry: bool,
):
    """Only a failure worth trying again is told to try again later.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
        status_code: The status the API answered with.
        advises_retry: Whether the report suggests trying again.
    """
    client = _client()
    client.api.auth.me.side_effect = api_error(status_code, "Malformed request")
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client.api)
    delete = mocker.patch("reflex_cli.utils.hosting.delete_token_from_config")

    with pytest.raises(click.exceptions.Exit):
        get_authenticated_client(token="fictional-token", interactive=False)

    delete.assert_not_called()
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert f"HTTP {status_code} (auth request id:" in errors[0]
    assert ("Please try again later." in errors[0]) is advises_retry


def test_validate_token_failure_carries_request_id_on_exception(
    mocker: MockerFixture,
):
    """Validation errors carry the request id of their own request.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = MagicMock()
    client.__enter__.return_value = client
    client.auth.me.side_effect = api_error(500, "boom")
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    with pytest.raises(TokenValidationError) as exc_info:
        validate_token("some-token")

    assert exc_info.value.request_id == get_auth_request_id() != ""


@pytest.mark.parametrize(
    ("status", "failed"),
    [
        ("deployment completed successfully", False),
        ("AwaitingApproval", False),
        ("bad response. received a bad response from cloud service.", False),
        ("Deployment is running smoothly.", False),
        ("build error", True),
        ("deployment failed", True),
        ("error: something went wrong", True),
        ("unable to find status for given id", True),
    ],
)
def test_deployment_status_failed(status: str, failed: bool):
    """A status is classified the same way wherever it is read.

    Args:
        status: The status string the hosting service returned.
        failed: Whether it should read as a failure.
    """
    assert deployment_status_failed(status) is failed


def test_as_json_document_renders_ids_and_timestamps_as_strings():
    """A document keeps the shape it had when response bodies were printed."""
    connection = _connection("prod", 1)
    when = datetime.datetime(2026, 7, 1, tzinfo=datetime.UTC)

    assert as_json_document(connection) == {
        "id": str(uuid.UUID(int=1)),
        "name": "prod",
        "is_default": False,
        "project_id": "p",
        "region": "us-central1",
    }
    assert as_json_document({"at": when}) == {"at": "2026-07-01T00:00:00+00:00"}
    assert as_json_document([connection.id]) == [str(uuid.UUID(int=1))]


def _log_messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Return the captured log messages emitted at the given level.

    Args:
        caplog: The pytest log capture fixture.
        level: The numeric log level to filter records by.

    Returns:
        The formatted messages of the matching records.
    """
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def _report(**fields: object) -> DeploymentReport:
    """Build a deployment's final report.

    Args:
        fields: Overrides for the report's fields.

    Returns:
        The report.
    """
    report: dict[str, object] = {
        "status": "Failed",
        "code": None,
        "fault": None,
        "reason": "",
        "guidance": "",
        "build_log_excerpt": None,
    }
    report.update(fields)
    return DeploymentReport(**report)  # pyright: ignore[reportArgumentType]


def test_failure_report_prints_reason_and_build_log(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
):
    """A build failure shows its reason, its guidance and the log's tail.

    Args:
        caplog: Pytest log capture fixture.
        capsys: Pytest stdout capture fixture.
    """
    report = _report(
        code="build_failed",
        fault="customer",
        reason="Deployment error: the build failed",
        guidance="Your app failed to build.",
        build_log_excerpt="ERROR: no matching distribution for pandas==9.9",
    )

    _report_deployment_failure("dep-1", report)

    assert "Deployment error: the build failed" in _log_messages(caplog, logging.ERROR)
    assert "Your app failed to build." in _log_messages(caplog, logging.WARNING)
    printed = capsys.readouterr().out
    assert "no matching distribution for pandas==9.9" in printed
    assert "reflex cloud apps build-logs dep-1" in printed


def test_failure_report_falls_back_when_no_reason_was_recorded(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
):
    """A report with nothing to say still reports what the watch ended on.

    Args:
        caplog: Pytest log capture fixture.
        capsys: Pytest stdout capture fixture.
    """
    _report_deployment_failure("dep-1", _report(), "deployment dep-1 failed")

    assert _log_messages(caplog, logging.ERROR) == ["deployment dep-1 failed"]
    assert capsys.readouterr().out == ""


def test_an_unreadable_log_is_reported_rather_than_passed_over(
    caplog: pytest.LogCaptureFixture,
):
    """A log the server holds but could not read is not a build without one.

    Args:
        caplog: Pytest log capture fixture.
    """
    report = _report(
        reason="Deployment error: the build failed",
        build_log_excerpt=None,
        build_log_unreadable=True,
    )

    _report_deployment_failure("dep-1", report)

    assert "could not be read" in _log_messages(caplog, logging.WARNING)[-1]


def test_a_build_that_stored_no_log_says_nothing_extra(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
):
    """A failure before the build ran has no log to point at.

    Args:
        caplog: Pytest log capture fixture.
        capsys: Pytest stdout capture fixture.
    """
    _report_deployment_failure("dep-1", _report(reason="Quota exceeded"))

    assert "Quota exceeded" in _log_messages(caplog, logging.ERROR)
    assert _log_messages(caplog, logging.WARNING) == []
    assert capsys.readouterr().out == ""


def test_the_printed_excerpt_is_stripped(capsys: pytest.CaptureFixture[str]):
    """The excerpt is printed without the sequences the build wrote into it.

    Args:
        capsys: Pytest stdout capture fixture.
    """
    report = _report(
        code="build_failed",
        reason="Deployment error: the build failed",
        build_log_excerpt="\x1b]52;c;cHduZWQ=\x07ERROR: \x1b[31mno such package\x1b[0m",
    )

    _report_deployment_failure("dep-1", report)

    printed = capsys.readouterr().out
    assert "ERROR: no such package" in printed
    assert "\x1b" not in printed


@pytest.mark.parametrize(
    "config_content, expected",
    [
        ('{"project": "abc-uuid"}', "abc-uuid"),
        ('{"project": ""}', None),
        ('{"project": "   "}', None),
        ('{"project": null}', None),
        ('{"project": 123}', None),
        ('{"project": []}', None),
        ("{}", None),
    ],
)
def test_get_selected_project_normalizes_empty_to_none(
    mocker: MockerFixture, config_content: str, expected: str | None
):
    mocker.patch("pathlib.Path.open", mock_open(read_data=config_content))
    assert get_selected_project() == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("abc-uuid", "abc-uuid"),
        ("  abc-uuid  ", "abc-uuid"),
        (
            "abcdefab-1234-4567-89ab-abcdefabcdef",
            "abcdefab-1234-4567-89ab-abcdefabcdef",
        ),
        (
            "ABCDEFAB-1234-4567-89AB-ABCDEFABCDEF",
            "abcdefab-1234-4567-89ab-abcdefabcdef",
        ),
        (
            "abcdefab1234456789ababcdefabcdef",
            "abcdefab-1234-4567-89ab-abcdefabcdef",
        ),
        (
            "  ABCDEFAB1234456789ABABCDEFABCDEF  ",
            "abcdefab-1234-4567-89ab-abcdefabcdef",
        ),
        ("", None),
        ("   ", None),
        (None, None),
        (123, None),
        ([], None),
        ({}, None),
    ],
)
def test_normalize_project_id(value: object, expected: str | None):
    """Canonicalize UUIDs while preserving other IDs and missing-value handling.

    Args:
        value: The raw project ID.
        expected: The normalized project ID.
    """
    assert normalize_project_id(value) == expected


@pytest.mark.parametrize(
    "hostile, banned",
    [
        # OSC 52: writes the reader's clipboard.
        ("\x1b]52;c;bWFsaWNpb3Vz\x07error: build failed", "\x1b]52"),
        # OSC 8: renders as one destination and links to another.
        ("\x1b]8;;https://evil.example\x07docs\x1b]8;;\x07", "\x1b]8"),
        # CSI: erases the lines above it, hiding what really happened.
        ("done\x1b[2J\x1b[1;1Hbuild succeeded", "\x1b["),
        # A carriage return overwrites the line in place.
        ("real error\rbuild succeeded", "\r"),
    ],
)
def test_a_build_log_cannot_drive_the_terminal(hostile: str, banned: str):
    """Build output is the app's own dependencies, printed without being asked for.

    Args:
        hostile: Build output carrying a terminal control sequence.
        banned: The sequence that must not survive.
    """
    cleaned = _strip_terminal_controls(hostile)

    assert banned not in cleaned
    assert "\x1b" not in cleaned


def test_stripping_keeps_the_text_worth_reading():
    """Colour is dropped; the words, newlines and tabs that carry the answer stay."""
    log = "\x1b[31mERROR\x1b[0m: no matching distribution\n\tfor pandas==9.9\n"

    assert (
        _strip_terminal_controls(log)
        == "ERROR: no matching distribution\n\tfor pandas==9.9\n"
    )


@pytest.mark.parametrize(
    "hostile",
    [
        "A\x1b7B",  # DECSC: final byte 0x37, outside the CSI and OSC shapes
        "A\x1b=B",  # DECKPAM
        "A\x1bcB",  # RIS: a full terminal reset
        "A\x1b(0B",  # a designator with an intermediate byte
    ],
)
def test_a_two_character_escape_leaves_no_stray_byte(hostile: str):
    """The final byte goes with the ESC, rather than printing as garbage.

    Args:
        hostile: Build output carrying a non-CSI escape sequence.
    """
    cleaned = _strip_terminal_controls(hostile)

    assert cleaned == "AB"


def test_validate_token_names_reflex_enterprise_when_it_is_installed(
    mocker: MockerFixture,
):
    """An install with reflex-enterprise logs in as that product.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = MagicMock()
    client.__enter__.return_value = client
    client.auth.me.return_value = _client().me
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)
    mocker.patch(
        "reflex_cli.utils.hosting.is_reflex_enterprise_installed", return_value=True
    )

    validate_token("some-token")

    client.auth.me.assert_called_once_with(source="reflex-enterprise")


def _watch_report(status: str = "Running") -> DeploymentReport:
    """Build the report a finished wait returns.

    Args:
        status: The deployment's recorded status.

    Returns:
        The report.
    """
    return _report(status=status, reason="")


def test_watch_reports_a_deployment_that_went_live(caplog: pytest.LogCaptureFixture):
    """A deployment that ran is reported as a success.

    Args:
        caplog: Pytest log capture fixture.
    """
    client = _client()
    client.api.deployments.wait.return_value = _watch_report()

    with caplog.at_level(SUCCESS, logger="reflex_cli.utils.hosting"):
        assert (
            watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
            is WatchOutcome.SUCCEEDED
        )
    assert "completed successfully" in _log_messages(caplog, SUCCESS)[-1]


def test_watch_reports_the_message_the_api_narrated():
    """The status is the sentence the API wrote, as `apps status` reports it."""
    client = _client()

    def wait(_deployment_id, *, on_status, **_kwargs):
        on_status("Deployment completed successfully! app running at https://x")
        return _watch_report()

    client.api.deployments.wait.side_effect = wait

    result = watch_deployment_status(str(uuid.UUID(int=5)), client)

    assert result.outcome is WatchOutcome.SUCCEEDED
    assert (
        result.status == "Deployment completed successfully! app running at https://x"
    )


def test_watch_prefers_the_report_over_a_stale_message():
    """A message the SDK could not read an outcome from is not the answer.

    The SDK reads the report precisely because the message went stale, so
    handing that message back would report the line it fetched the report to
    get past.
    """
    client = _client()

    def wait(_deployment_id, *, on_status, **_kwargs):
        on_status("got bad response from the deployment service")
        return _watch_report()

    client.api.deployments.wait.side_effect = wait

    result = watch_deployment_status(str(uuid.UUID(int=5)), client)

    assert result.outcome is WatchOutcome.SUCCEEDED
    assert result.status == "Running"


def test_watch_reports_a_build_awaiting_approval(caplog: pytest.LogCaptureFixture):
    """A build held for approval says so rather than claiming it deployed.

    Args:
        caplog: Pytest log capture fixture.
    """
    client = _client()
    client.api.deployments.wait.return_value = _watch_report("AwaitingApproval")

    with caplog.at_level(SUCCESS, logger="reflex_cli.utils.hosting"):
        assert (
            watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
            is WatchOutcome.SUCCEEDED
        )
    assert "approval" in _log_messages(caplog, SUCCESS)[-1]


def test_watch_reports_a_failure_from_the_error_it_was_given(
    caplog: pytest.LogCaptureFixture,
):
    """The report the failure carries is the one reported, without re-reading it.

    Args:
        caplog: Pytest log capture fixture.
    """
    from reflex_build_sdk import DeploymentFailedError

    deployment = uuid.UUID(int=5)
    report = _report(reason="the build failed", guidance="Check your imports.")
    client = _client()
    client.api.deployments.wait.side_effect = DeploymentFailedError(deployment, report)

    assert watch_deployment_status(str(deployment), client).failed
    assert "the build failed" in _log_messages(caplog, logging.ERROR)
    assert "Check your imports." in _log_messages(caplog, logging.WARNING)
    client.api.deployments.report.assert_not_called()


def test_watch_rejects_an_id_that_is_not_one(caplog: pytest.LogCaptureFixture):
    """A malformed id is reported rather than raised out of the command.

    Args:
        caplog: Pytest log capture fixture.
    """
    client = _client()

    assert watch_deployment_status("not-a-uuid", client).failed
    assert _log_messages(caplog, logging.ERROR) == [
        "'not-a-uuid' is not a deployment id."
    ]
    client.api.deployments.wait.assert_not_called()


def test_watch_reports_an_id_that_names_nothing(caplog: pytest.LogCaptureFixture):
    """An id that parses but resolves to no deployment is a failure, not a pass.

    Args:
        caplog: Pytest log capture fixture.
    """
    deployment = uuid.UUID(int=5)
    client = _client()
    client.api.deployments.wait.side_effect = api_error(404, "no such deployment")

    assert watch_deployment_status(str(deployment), client).failed
    assert _log_messages(caplog, logging.ERROR) == [
        f"no deployment with id {deployment}."
    ]


def test_watch_waits_out_a_dropped_connection(mocker: MockerFixture):
    """The deployment outlives the connection, so the watch does too.

    Args:
        mocker: Pytest mocker fixture.
    """
    from reflex_build_sdk import APIConnectionError
    from reflex_build_sdk.transports import Request

    mocker.patch("reflex_cli.utils.hosting.time.sleep")
    request = Request(method="GET", url="https://build.reflex.dev", headers={})
    client = _client()
    client.api.deployments.wait.side_effect = [
        APIConnectionError("dropped", request=request),
        APIConnectionError("dropped again", request=request),
        _watch_report(),
    ]

    assert (
        watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
        is WatchOutcome.SUCCEEDED
    )
    assert client.api.deployments.wait.call_count == 3


def test_watch_stops_following_when_the_api_refuses(
    caplog: pytest.LogCaptureFixture,
):
    """A refusal ends the watch without claiming the deployment failed.

    Args:
        caplog: Pytest log capture fixture.
    """
    deployment = uuid.UUID(int=5)
    client = _client()
    client.api.deployments.wait.side_effect = api_error(500, "boom")

    assert (
        watch_deployment_status(str(deployment), client).outcome
        is WatchOutcome.UNFINISHED
    )
    warning = _log_messages(caplog, logging.WARNING)[-1]
    assert "stopped following" in warning
    assert f"apps status {deployment} --watch" in warning


def test_as_json_document_keeps_the_keys_the_api_sent():
    """A field the client renamed is written back under the API's own key."""
    from reflex_build_sdk.types import AppDeployment

    deployment = AppDeployment(
        id=uuid.UUID(int=8),
        url="https://example.com",
        status="Running",
        pause_reason=None,
        reflex_version="1.2.3",
        python_version="3.12",
        created_at=datetime.datetime(2026, 7, 1, tzinfo=datetime.UTC),
        regions=[],
        vm_type_name="c1m1",
        vm_type_cpu=1.0,
        vm_type_ram=1.0,
        updated_at=None,
        updated_by=None,
        strategy="rolling",
        persistent=False,
        screenshot_uri=None,
    )

    document = as_json_document(deployment)

    # `created_at` is this client's name for it; `timestamp` is the API's.
    assert "created_at" not in document
    assert document["timestamp"] == "2026-07-01T00:00:00+00:00"


class _WatchClock:
    """A fake monotonic clock for the deployment watch, advanced by its sleeps."""

    def __init__(self, mocker: MockerFixture):
        """Patch the watch's clock and sleep with this clock.

        Args:
            mocker: Pytest mocker fixture.
        """
        self.now = 0.0
        mocker.patch("reflex_cli.utils.hosting.monotonic", side_effect=lambda: self.now)
        mocker.patch("reflex_cli.utils.hosting.time.sleep", side_effect=self.advance)

    def advance(self, seconds: float) -> None:
        """Let time pass, as a sleep or a long-running wait does.

        Args:
            seconds: How long passes.
        """
        self.now += seconds


def test_watch_hands_back_a_control_plane_that_stays_unreachable(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """Waiting out a blip is not waiting forever; the command has to return.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    from reflex_build_sdk import APIConnectionError
    from reflex_build_sdk.transports import Request

    clock = _WatchClock(mocker)
    request = Request(method="GET", url="https://build.reflex.dev", headers={})
    deployment = uuid.UUID(int=5)
    client = _client()
    client.api.deployments.wait.side_effect = APIConnectionError(
        "no route", request=request
    )

    assert (
        watch_deployment_status(str(deployment), client).outcome
        is WatchOutcome.UNFINISHED
    )
    # The watch gives up once the grace period has passed, rather than spinning
    # against a control plane that is not coming back.
    assert clock.now == _WATCH_UNREACHABLE_GRACE.total_seconds()
    warnings = _log_messages(caplog, logging.WARNING)
    assert "lost contact" in warnings[0]
    assert f"apps status {deployment} --watch" in warnings[-1]


def test_watch_grace_restarts_after_the_service_answers(mocker: MockerFixture):
    """Each outage gets its own grace period once a status has come through.

    A watch that reconnected and kept streaming for longer than the grace
    period must not give up on the very next blip, counting from the first.

    Args:
        mocker: Pytest mocker fixture.
    """
    clock = _WatchClock(mocker)
    request = Request(method="GET", url="https://build.reflex.dev", headers={})
    attempts = iter([
        APIConnectionError("dropped", request=request),
        APIConnectionError("dropped later", request=request),
    ])

    def wait(deployment_id: str, *, on_status: Callable[[str], None], **_kwargs):
        """Drop the connection twice, with a new status between the drops.

        Args:
            deployment_id: The deployment being watched.
            on_status: The watch's status callback.

        Returns:
            The deployment's report, once both drops are over.

        Raises:
            APIConnectionError: For each drop.
        """
        error = next(attempts, None)
        if error is None:
            return _watch_report()
        if str(error) == "dropped later":
            on_status("building")
            # The second outage starts well past the grace period of the first.
            clock.advance(_WATCH_UNREACHABLE_GRACE.total_seconds() + 10)
        raise error

    client = _client()
    client.api.deployments.wait.side_effect = wait

    assert (
        watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
        is WatchOutcome.SUCCEEDED
    )
    assert client.api.deployments.wait.call_count == 3


def test_watch_grace_runs_out_when_only_the_same_status_gets_through(
    mocker: MockerFixture,
):
    """A status repeated by each retry does not restart the grace period.

    Every ``wait()`` call reports the current status first, so a report fetch
    that keeps failing after it would otherwise retry forever.

    Args:
        mocker: Pytest mocker fixture.
    """
    clock = _WatchClock(mocker)
    request = Request(method="GET", url="https://build.reflex.dev", headers={})

    def wait(deployment_id: str, *, on_status: Callable[[str], None], **_kwargs):
        """Report the same status, then fail the report fetch half a minute in.

        Args:
            deployment_id: The deployment being watched.
            on_status: The watch's status callback.

        Raises:
            APITimeoutError: On every call, as the report fetch times out.
        """
        on_status("building")
        clock.advance(30)
        msg = "report timed out"
        raise APITimeoutError(msg, request=request)

    client = _client()
    client.api.deployments.wait.side_effect = wait

    assert (
        watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
        is WatchOutcome.UNFINISHED
    )
    # It gave up within one grace period of the first failure.
    assert clock.now < 2 * _WATCH_UNREACHABLE_GRACE.total_seconds()


def test_watch_grace_restarts_after_a_window_that_runs_out(mocker: MockerFixture):
    """A wait window that runs out with the build in progress ends the outage.

    A build can report the same status for a long time. The watch waits in
    windows of one grace period; one that times out had every request in it
    answered, so the next blip gets a grace period of its own.

    Args:
        mocker: Pytest mocker fixture.
    """
    clock = _WatchClock(mocker)
    request = Request(method="GET", url="https://build.reflex.dev", headers={})
    attempts = iter(range(4))

    def wait(
        deployment_id: str,
        *,
        on_status: Callable[[str], None],
        timeout: float,
        **_kwargs,
    ):
        """Drop, answer for a whole window, then drop again, all on one status.

        Args:
            deployment_id: The deployment being watched.
            on_status: The watch's status callback.
            timeout: The length of the wait window.

        Returns:
            The deployment's report, on the fourth attempt.

        Raises:
            APIConnectionError: On the first and third attempts.
            DeploymentTimeoutError: When the second attempt's window runs out.
        """
        attempt = next(attempts)
        on_status("building")
        if attempt == 0:
            msg = "dropped"
            raise APIConnectionError(msg, request=request)
        if attempt == 1:
            clock.advance(timeout)
            msg = "still in progress"
            raise DeploymentTimeoutError(msg)
        if attempt == 2:
            msg = "dropped again"
            raise APIConnectionError(msg, request=request)
        return _watch_report()

    client = _client()
    client.api.deployments.wait.side_effect = wait
    client.api.deployments.report.return_value = _watch_report("Pending")

    assert (
        watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
        is WatchOutcome.SUCCEEDED
    )
    assert client.api.deployments.wait.call_count == 4


@pytest.mark.parametrize(
    ("recorded", "outcome"),
    [("Failed", WatchOutcome.FAILED), ("AwaitingApproval", WatchOutcome.SUCCEEDED)],
)
def test_watch_reads_the_report_slow_polls_never_reach(
    recorded: str, outcome: WatchOutcome, mocker: MockerFixture
):
    """A window that runs out reads the report, which slow polls never reach.

    The SDK reads the report only every 15 polls, counted per ``wait()``.
    Status requests taking 25 s each end a five-minute window after 12, so a
    state the deployment recorded under an unchanged message is only seen if
    the watch reads the report itself. This runs the SDK's own wait loop.

    Args:
        recorded: The status the deployment's report records.
        outcome: How the watch should end.
        mocker: Pytest mocker fixture.
    """
    clock = _WatchClock(mocker)
    mocker.patch(
        "reflex_build_sdk._sync.resources.deployments.monotonic",
        side_effect=lambda: clock.now,
    )

    class SlowDeployments:
        """The SDK's real wait loop over a service with slow status requests."""

        wait = Deployments.wait

        def __init__(self):
            """Start counting status requests."""
            self.status_calls = 0

        def status(self, deployment_id: str) -> str:
            """Answer a status request, slowly.

            Args:
                deployment_id: The deployment.

            Returns:
                An unchanged, non-final message, until a watch that never read
                the report gives up waiting for it and is told it went live.
            """
            self.status_calls += 1
            clock.advance(25)
            if self.status_calls < 100:
                return "building"
            return "Deployment completed successfully! app running at https://x"

        def report(self, deployment_id: str) -> DeploymentReport:
            """Read the deployment's report.

            Args:
                deployment_id: The deployment.

            Returns:
                The report, with the recorded status.
            """
            return _watch_report(recorded)

    client = _client()
    client.api.deployments = SlowDeployments()

    result = watch_deployment_status(str(uuid.UUID(int=5)), client)

    assert result.outcome is outcome
    assert result.status == recorded


def test_watch_grace_runs_out_however_long_a_failing_attempt_ran(
    mocker: MockerFixture,
):
    """A failed attempt never ends the outage, however long it ran first.

    Only a window that runs out, or a new status, shows the service answering;
    a report fetch that keeps failing after slow polls must still end the watch.

    Args:
        mocker: Pytest mocker fixture.
    """
    clock = _WatchClock(mocker)
    request = Request(method="GET", url="https://build.reflex.dev", headers={})
    calls = iter(range(10))

    def wait(deployment_id: str, *, on_status: Callable[[str], None], **_kwargs):
        """Poll the same status slowly past the grace period, then fail the report.

        Args:
            deployment_id: The deployment being watched.
            on_status: The watch's status callback.

        Returns:
            The deployment's report, if the watch retries ten times.

        Raises:
            APITimeoutError: Otherwise, as the report fetch times out.
        """
        if next(calls, None) is None:
            return _watch_report()
        on_status("building")
        clock.advance(_WATCH_UNREACHABLE_GRACE.total_seconds() + 30)
        msg = "report timed out"
        raise APITimeoutError(msg, request=request)

    client = _client()
    client.api.deployments.wait.side_effect = wait

    assert (
        watch_deployment_status(str(uuid.UUID(int=5)), client).outcome
        is WatchOutcome.UNFINISHED
    )
    assert client.api.deployments.wait.call_count == 2


def test_generate_config_without_pyyaml_raises(
    mocker: MockFixture, monkeypatch: pytest.MonkeyPatch
):
    """A missing PyYAML stops before authenticating, and is not reported as None.

    Args:
        mocker: Pytest mocker fixture.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setitem(sys.modules, "yaml", None)
    get_client = mocker.patch("reflex_cli.utils.hosting.get_authenticated_client")

    with pytest.raises(click.exceptions.Exit) as exc_info:
        hosting.generate_config(interactive=False)

    assert exc_info.value.exit_code == 1
    get_client.assert_not_called()


def test_generate_config_with_existing_file_returns_none(
    mocker: MockFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An existing cloud.yml is left alone and reported as nothing written.

    Args:
        mocker: Pytest mocker fixture.
        tmp_path: A temporary directory standing in for the app root.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "cloud.yml").write_text("name: existing\n")
    get_client = mocker.patch("reflex_cli.utils.hosting.get_authenticated_client")

    assert hosting.generate_config(interactive=False) is None
    assert (tmp_path / "cloud.yml").read_text() == "name: existing\n"
    get_client.assert_not_called()


def test_a_browser_login_prints_the_code_the_approval_page_asks_for(
    mocker: MockerFixture,
):
    """The code is what lets the person approving tell this login from another.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = mocker.MagicMock()
    client.__enter__.return_value = client
    client.auth.begin_login.return_value = LoginRequest(
        request_id="0" * 32,
        url="https://build.example.com/cli/login?request_id=" + "0" * 32,
        code="NKDN-PR3Q",
    )
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)
    mocker.patch("reflex_cli.utils.hosting.webbrowser.open", return_value=True)
    mocker.patch("reflex_cli.utils.console.ask")
    mocker.patch(
        "reflex_cli.utils.hosting.fetch_token", side_effect=LoginDeniedError("denied")
    )
    printed = mocker.patch("reflex_cli.utils.console.print")

    assert hosting._authenticate_on_browser() == ("", None)

    printed.assert_any_call(
        "Your login code is NKDN-PR3Q. Enter it on that page to approve this login, "
        "and approve only a code shown here.",
        markup=False,
    )
