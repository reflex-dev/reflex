import datetime
import json
import logging
import sys

import pytest
from click.testing import CliRunner
from pytest_mock import MockerFixture, MockFixture
from reflex_build_sdk.types import CreatedToken
from reflex_cli.utils import log
from reflex_cli.v2.deployments import hosting_cli

from .utils import api_error, as_click_command, fake_client

hosting_cli = as_click_command(hosting_cli)

runner = CliRunner()


def test_get_vm_types_success(mocker: MockFixture):
    """Test successful retrieval of VM types."""
    mock_get_vm_types = mocker.patch(
        "reflex_cli.utils.hosting.get_vm_types",
        return_value=[
            {"id": "1", "name": "Small", "cpu": 2, "ram": 4},
            {"id": "2", "name": "Medium", "cpu": 4, "ram": 8},
        ],
    )
    mock_console_print_table = mocker.patch("reflex_cli.utils.console.print_table")

    result = runner.invoke(hosting_cli, ["vmtypes"])

    assert result.exit_code == 0, result.output
    mock_get_vm_types.assert_called_once()
    mock_console_print_table.assert_called_once_with(
        [
            ["1", "Small", "2", "4"],
            ["2", "Medium", "4", "8"],
        ],
        headers=["id", "name", "cpu (cores)", "ram (gb)"],
    )


def test_get_vm_types_as_json(mocker: MockFixture):
    """Test retrieval of VM types with JSON output."""
    mock_get_vm_types = mocker.patch(
        "reflex_cli.utils.hosting.get_vm_types",
        return_value=[
            {"id": "1", "name": "Small", "cpu": 2, "ram": 4},
            {"id": "2", "name": "Medium", "cpu": 4, "ram": 8},
        ],
    )
    result = runner.invoke(hosting_cli, ["vmtypes", "--json"])

    assert result.exit_code == 0, result.output
    mock_get_vm_types.assert_called_once()
    assert json.loads(result.stdout) == [
        {"id": "1", "name": "Small", "cpu": 2, "ram": 4},
        {"id": "2", "name": "Medium", "cpu": 4, "ram": 8},
    ]


def test_get_vm_types_empty(mocker: MockFixture):
    """Test retrieval when no VM types are available."""
    mock_get_vm_types = mocker.patch(
        "reflex_cli.utils.hosting.get_vm_types", return_value=[]
    )
    mock_console_print = mocker.patch("reflex_cli.utils.console.print")

    result = runner.invoke(hosting_cli, ["vmtypes"])

    assert result.exit_code == 0, result.output
    mock_get_vm_types.assert_called_once()
    mock_console_print.assert_called_once_with("[]")


def test_get_vm_types_invalid_response(mocker: MockFixture):
    """Test handling of invalid server response."""
    mock_get_vm_types = mocker.patch(
        "reflex_cli.utils.hosting.get_vm_types",
        return_value=[{"invalid_key": "value"}],
    )
    mock_console_print_table = mocker.patch("reflex_cli.utils.console.print_table")

    result = runner.invoke(hosting_cli, ["vmtypes"])

    assert result.exit_code == 0, result.output
    mock_get_vm_types.assert_called_once()
    # Expect the invalid key will not match the displayed table
    mock_console_print_table.assert_called_once_with(
        [[]], headers=["id", "name", "cpu (cores)", "ram (gb)"]
    )


def test_get_vm_types_http_error(mocker: MockFixture, caplog: pytest.LogCaptureFixture):
    """A failed read exits non-zero rather than reading as an empty listing.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    client = mocker.MagicMock()
    client.deployments.vm_types.side_effect = api_error(500, "Invalid token")
    client.__enter__.return_value = client
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    mock_console_print = mocker.patch("reflex_cli.utils.console.print")
    result = runner.invoke(hosting_cli, ["vmtypes"])

    assert result.exit_code == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == ["Invalid token"]
    mock_console_print.assert_not_called()


def test_get_vm_types_http_error_writes_no_json_document(mocker: MockFixture):
    """A caller reading --json is not handed `[]` for a request that failed.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = mocker.MagicMock()
    client.deployments.vm_types.side_effect = api_error(500, "Invalid token")
    client.__enter__.return_value = client
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    result = runner.invoke(hosting_cli, ["vmtypes", "--json"])

    assert result.exit_code == 1
    assert result.stdout == ""


def test_get_deployment_regions_success(mocker: MockerFixture):
    """Test successful retrieval of regions with table output."""
    mock_get_regions = mocker.patch(
        "reflex_cli.utils.hosting.get_regions",
        return_value=[
            {"name": "Amsterdam, Netherlands", "code": "ams"},
            {"name": "Stockholm, Sweden", "code": "arn"},
        ],
    )
    mock_print_table = mocker.patch("reflex_cli.utils.console.print_table")

    result = runner.invoke(hosting_cli, ["regions"])

    assert result.exit_code == 0, result.output
    mock_get_regions.assert_called_once()
    mock_print_table.assert_called_once_with(
        [["Amsterdam, Netherlands", "ams"], ["Stockholm, Sweden", "arn"]],
        headers=["name", "code"],
    )


def test_get_deployment_regions_as_json(mocker: MockFixture):
    """Test successful retrieval of regions with JSON output."""
    mock_get_regions = mocker.patch(
        "reflex_cli.utils.hosting.get_regions",
        return_value=[
            {"name": "Amsterdam, Netherlands", "code": "ams"},
            {"name": "Stockholm, Sweden", "code": "arn"},
        ],
    )
    result = runner.invoke(hosting_cli, ["regions", "--json"])

    assert result.exit_code == 0, result.output
    mock_get_regions.assert_called_once()
    assert json.loads(result.stdout) == [
        {"name": "Amsterdam, Netherlands", "code": "ams"},
        {"name": "Stockholm, Sweden", "code": "arn"},
    ]


def test_get_deployment_regions_empty(mocker: MockFixture):
    """Test retrieval when no regions are available."""
    mock_get_regions = mocker.patch(
        "reflex_cli.utils.hosting.get_regions",
        return_value=[],
    )
    mocker.patch("reflex_cli.utils.console.print")

    result = runner.invoke(hosting_cli, ["regions"])

    assert result.exit_code == 0, result.output
    mock_get_regions.assert_called_once()


def test_get_deployment_regions_http_error(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """Test handling of an HTTP error.

    Args:
        mocker: Pytest mocker fixture.
        caplog: Pytest log capture fixture.
    """
    client = mocker.MagicMock()
    client.deployments.regions.side_effect = api_error(500, "Invalid token")
    client.__enter__.return_value = client
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    result = runner.invoke(hosting_cli, ["regions"])

    assert result.exit_code == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == ["Invalid token"]


def test_get_deployment_regions_http_error_writes_no_json_document(
    mocker: MockerFixture,
):
    """A caller reading --json is not handed `[]` for a request that failed.

    Args:
        mocker: Pytest mocker fixture.
    """
    client = mocker.MagicMock()
    client.deployments.regions.side_effect = api_error(500, "Invalid token")
    client.__enter__.return_value = client
    mocker.patch("reflex_cli.utils.hosting.new_client", return_value=client)

    result = runner.invoke(hosting_cli, ["regions", "--json"])

    assert result.exit_code == 1
    assert result.stdout == ""


def test_create_token_json_output(mocker: MockFixture):
    """Minting a token reports the token the server issued, not the one asked for.

    Args:
        mocker: The pytest-mock fixture.
    """
    client = fake_client()
    client.api.auth.tokens.create.return_value = CreatedToken(
        token="tok-1",
        name="ci",
        expires_at=datetime.datetime(2025, 3, 1, tzinfo=datetime.UTC),
    )
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=client
    )

    result = runner.invoke(
        hosting_cli, ["create-token", "ci", "--duration", "90", "--json"]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "name": "ci",
        "token": "tok-1",
        "expires_at": "2025-03-01T00:00:00+00:00",
    }


def test_create_token_json_output_without_an_expiry(mocker: MockFixture):
    """A token the server never expires reports a null expiry, not a missing key.

    Args:
        mocker: The pytest-mock fixture.
    """
    client = fake_client()
    client.api.auth.tokens.create.return_value = CreatedToken(
        token="tok-1", name="ci", expires_at=None
    )
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=client
    )

    result = runner.invoke(hosting_cli, ["create-token", "ci", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["expires_at"] is None


def test_create_token_reports_the_value(
    mocker: MockFixture, caplog: pytest.LogCaptureFixture
):
    """The log line carries the token itself, not the result carrying it.

    Args:
        mocker: The pytest-mock fixture.
        caplog: Pytest log capture fixture.
    """
    client = fake_client()
    client.api.auth.tokens.create.return_value = CreatedToken(
        token="tok-1", name="ci", expires_at=None
    )
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=client
    )

    result = runner.invoke(hosting_cli, ["create-token", "ci"])

    assert result.exit_code == 0, result.output
    assert [r.getMessage() for r in caplog.records if r.levelno == log.SUCCESS] == [
        "Token: tok-1"
    ]


def test_generate_cloud_config_json_output(mocker: MockFixture, tmp_path):
    """Generating a config reports the file it wrote.

    Args:
        mocker: The pytest-mock fixture.
        tmp_path: A temporary directory standing in for the app root.
    """
    written = tmp_path / "cloud.yml"
    mocker.patch("reflex_cli.utils.hosting.generate_config", return_value=written)

    result = runner.invoke(hosting_cli, ["config", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "generated": True,
        "path": str(written.resolve()),
    }


def test_generate_cloud_config_json_output_when_nothing_written(mocker: MockFixture):
    """A config that already exists is reported as not generated.

    Args:
        mocker: The pytest-mock fixture.
    """
    mocker.patch("reflex_cli.utils.hosting.generate_config", return_value=None)

    result = runner.invoke(hosting_cli, ["config", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"generated": False, "path": None}


def test_generate_cloud_config_json_without_pyyaml_writes_no_document(
    mocker: MockFixture, monkeypatch: pytest.MonkeyPatch
):
    """Missing PyYAML is a failure, not a config that was already there.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    # A None entry makes `import yaml` raise ImportError.
    monkeypatch.setitem(sys.modules, "yaml", None)
    get_client = mocker.patch("reflex_cli.utils.hosting.get_authenticated_client")

    result = runner.invoke(hosting_cli, ["config", "--json"])

    assert result.exit_code == 1
    assert result.stdout == ""
    get_client.assert_not_called()


def test_generate_cloud_config_without_pyyaml_exits_nonzero(
    mocker: MockFixture,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """Without --json, a missing PyYAML still fails the command.

    Args:
        mocker: The pytest-mock fixture.
        caplog: Pytest log capture fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setitem(sys.modules, "yaml", None)
    mock_console_print = mocker.patch("reflex_cli.utils.console.print")

    result = runner.invoke(hosting_cli, ["config"])

    assert result.exit_code == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == ["Please install PyYAML to use this command: pip install pyyaml"]
    mock_console_print.assert_not_called()
