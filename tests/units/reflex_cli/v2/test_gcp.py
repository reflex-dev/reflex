from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from unittest import mock

import pytest
from click.testing import CliRunner
from pytest_mock import MockFixture
from reflex_build_sdk.types import CloudRunManifest
from reflex_cli.v2.deployments import hosting_cli

from .utils import api_error, as_click_command, fake_client

hosting_cli = as_click_command(hosting_cli)

runner = CliRunner()

DOCKERFILE = "FROM python:3.13-slim\nWORKDIR /app\n"
# A realistic-shaped Reflex deploy script — the rewrite logic targets the
# `gcloud builds submit ... .` block in here.
DEPLOY_SCRIPT = (
    "#!/usr/bin/env bash\n"
    "set -euo pipefail\n"
    'IMAGE="us-central1-docker.pkg.dev/${GCP_PROJECT}/reflex/${SERVICE_NAME}:${VERSION}"\n'
    "AUTH=${CLOUD_RUN_ALLOW_UNAUTHENTICATED:-true}\n"
    "gcloud builds submit \\\n"
    '    --tag "${IMAGE}" \\\n'
    '    --project "${GCP_PROJECT}" \\\n'
    "    .\n"
    'gcloud run deploy "${SERVICE_NAME}" --image "${IMAGE}"\n'
)
MANIFEST = {"dockerfile": DOCKERFILE, "deploy_command": DEPLOY_SCRIPT}


_CLIENT = fake_client()


def _patch_environment(
    mocker: MockFixture, account: str = "user@example.com"
) -> mock.MagicMock:
    """Patch auth + tool detection. Returns the deploy-script subprocess mock."""
    _CLIENT.api.reset_mock(return_value=True, side_effect=True)
    _CLIENT.api.providers.cloud_run_manifest.return_value = CloudRunManifest(
        dockerfile=DOCKERFILE, deploy_command=DEPLOY_SCRIPT
    )
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=_CLIENT
    )

    def fake_which(name: str) -> str | None:
        return f"/usr/bin/{name}"

    mocker.patch("reflex_cli.v2.gcp.shutil.which", side_effect=fake_which)
    mocker.patch("reflex_cli.v2.gcp._get_active_gcp_account", return_value=account)
    return mocker.patch("reflex_cli.v2.gcp._run_deploy_script", return_value=0)


def _mock_manifest_response(
    body: dict[str, str] = MANIFEST,
    status_code: int = 200,
    detail: str = "boom",
) -> mock.MagicMock:
    """Make the manifest read answer with `body`, or refuse with `status_code`.

    Args:
        body: The manifest the API returns, when it answers.
        status_code: The status to refuse with, or 200 to answer.
        detail: The API's explanation, when it refuses.

    Returns:
        The mocked manifest call.
    """
    manifest = _CLIENT.api.providers.cloud_run_manifest
    if status_code >= 400:
        manifest.side_effect = api_error(status_code, detail)
    else:
        manifest.return_value = CloudRunManifest(
            dockerfile=body["dockerfile"], deploy_command=body["deploy_command"]
        )
    return manifest


def test_gcp_deploy_runs_script_from_source_with_cloudbuild_yaml(
    mocker: MockFixture, tmp_path: Path
):
    """Happy path: script runs with cwd=source, REFLEX_CLOUDBUILD_YAML points at a
    tempfile that contains the generated cloudbuild.yaml, the script is rewritten
    to use --config=, and the source tree is never written to.
    """
    captured: dict = {}

    def capture(**kwargs):
        cloudbuild_path = Path(kwargs["env_overrides"]["REFLEX_CLOUDBUILD_YAML"])
        captured["cloudbuild_existed_during_run"] = cloudbuild_path.exists()
        captured["cloudbuild_path"] = cloudbuild_path
        captured["cloudbuild_yaml"] = cloudbuild_path.read_text()
        captured["script"] = kwargs["script"]
        captured["cwd"] = Path(kwargs["cwd"])
        captured["env_overrides"] = kwargs["env_overrides"]
        return 0

    run_mock = _patch_environment(mocker)
    run_mock.side_effect = capture
    get_mock = _mock_manifest_response()

    # Pre-populate the source with a file and an existing Dockerfile that
    # must NOT be touched.
    (tmp_path / "app.py").write_text("print('hi')\n")
    (tmp_path / "Dockerfile").write_text("FROM existing\n")

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "my-gcp-project",
            "--region",
            "europe-west1",
            "--service-name",
            "myapp",
            "--ar-repo",
            "myrepo",
            "--version",
            "v1",
            "--source",
            str(tmp_path),
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    # Source tree is untouched.
    assert (tmp_path / "Dockerfile").read_text() == "FROM existing\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Dockerfile", "app.py"]

    # cwd is the user's source dir — no temp build context.
    assert captured["cwd"] == tmp_path.resolve()

    # cloudbuild.yaml existed during the run and is removed after.
    assert captured["cloudbuild_existed_during_run"]
    assert not captured["cloudbuild_path"].exists()

    # cloudbuild.yaml embeds the Reflex Dockerfile via heredoc and builds/pushes.
    yaml = captured["cloudbuild_yaml"]
    assert "cat > Dockerfile <<'REFLEX_DOCKERFILE_EOF'" in yaml
    # Each Dockerfile line shows up in the YAML (indented under the literal block).
    for line in DOCKERFILE.splitlines():
        assert f"      {line}" in yaml
    assert 'docker build -t "$_IMAGE" .' in yaml
    assert 'docker push "$_IMAGE"' in yaml
    assert "images:" in yaml

    # The script's `gcloud builds submit --tag X .` was rewritten to --config=.
    script = captured["script"]
    assert "--tag" not in script
    assert '--config="${REFLEX_CLOUDBUILD_YAML}"' in script
    assert '--substitutions=_IMAGE="${IMAGE}"' in script
    # Surrounding lines (run deploy etc.) are preserved.
    assert 'gcloud run deploy "${SERVICE_NAME}"' in script

    assert captured["env_overrides"]["GCP_PROJECT"] == "my-gcp-project"
    assert captured["env_overrides"]["GCP_REGION"] == "europe-west1"
    assert captured["env_overrides"]["SERVICE_NAME"] == "myapp"
    assert captured["env_overrides"]["AR_REPO"] == "myrepo"
    assert captured["env_overrides"]["VERSION"] == "v1"

    assert run_mock.call_count == 1
    get_mock.assert_called_once_with()


def test_gcp_deploy_forwards_resource_flags(mocker: MockFixture, tmp_path: Path):
    """--cpu / --memory / --min-instances flow through to the deploy script env."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--cpu",
            "4",
            "--memory",
            "2Gi",
            "--min-instances",
            "0",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_CPU"] == "4"
    assert env_overrides["CLOUD_RUN_MEMORY"] == "2Gi"
    assert env_overrides["CLOUD_RUN_MIN_INSTANCES"] == "0"


def test_gcp_deploy_legacy_name_still_works_and_says_so(
    mocker: MockFixture, tmp_path: Path
):
    """`reflex cloud deploy` keeps working, warning that it is not the managed path."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["deploy", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
        # Wide enough that the warning is not wrapped mid-sentence.
        env={"COLUMNS": "200"},
    )

    assert result.exit_code == 0, result.output
    run_mock.assert_called_once()
    assert "gcp-standalone" in result.output
    assert "reflex deploy --provider gcp" in result.output


def test_gcp_deploy_new_name_does_not_warn(mocker: MockFixture, tmp_path: Path):
    """Reached by its own name, the command has nothing to correct."""
    _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert "is now" not in result.output


def test_gcp_deploy_legacy_name_is_hidden_from_help():
    """Only the name that says what the command does is offered."""
    result = runner.invoke(hosting_cli, ["--help"])

    assert result.exit_code == 0, result.output
    assert "gcp-standalone" in result.output
    assert "\n  deploy " not in result.output


def test_gcp_deploy_resource_flags_have_defaults(mocker: MockFixture, tmp_path: Path):
    """When the user omits the new flags, defaults reach the deploy script env."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_CPU"] == "1"
    assert env_overrides["CLOUD_RUN_MEMORY"] == "1Gi"
    assert env_overrides["CLOUD_RUN_MIN_INSTANCES"] == "1"


def test_gcp_deploy_forwards_max_instances(mocker: MockFixture, tmp_path: Path):
    """--max-instances threads through to CLOUD_RUN_MAX_INSTANCES."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--max-instances",
            "42",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_MAX_INSTANCES"] == "42"


def test_gcp_deploy_max_instances_default(mocker: MockFixture, tmp_path: Path):
    """Default --max-instances is 100, matching Cloud Run's own default."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_MAX_INSTANCES"] == "100"


def test_gcp_deploy_rejects_max_less_than_min(mocker: MockFixture, tmp_path: Path):
    """--max-instances < --min-instances is caught at the CLI, not inside gcloud."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--min-instances",
            "5",
            "--max-instances",
            "3",
        ],
    )

    assert result.exit_code == 2
    assert "max-instances" in result.output.lower()
    assert "min-instances" in result.output.lower()
    assert run_mock.call_count == 0


def test_gcp_deploy_allow_unauthenticated_defaults_true(
    mocker: MockFixture, tmp_path: Path
):
    """Default is --allow-unauthenticated (public service), matching prior behavior."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_ALLOW_UNAUTHENTICATED"] == "true"


def test_gcp_deploy_no_allow_unauthenticated_requires_backend_support(
    mocker: MockFixture, tmp_path: Path
):
    """--no-allow-unauthenticated aborts when the fetched script doesn't honor it.

    The deploy script's auth flag is read from CLOUD_RUN_ALLOW_UNAUTHENTICATED.
    If we shipped a CLI build against an older backend that still hard-codes
    --allow-unauthenticated, the user's --no-allow-unauthenticated would be
    silently ignored and the service would deploy as PUBLIC. Catch the
    mismatch at the CLI before we deploy anything.
    """
    run_mock = _patch_environment(mocker)
    # Manifest from an older backend that doesn't reference the env var —
    # built from scratch so it doesn't inherit DEPLOY_SCRIPT's auth env var.
    legacy_script = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'IMAGE="us-central1-docker.pkg.dev/${GCP_PROJECT}/reflex/${SERVICE_NAME}:${VERSION}"\n'
        "gcloud builds submit \\\n"
        '    --tag "${IMAGE}" \\\n'
        '    --project "${GCP_PROJECT}" \\\n'
        "    .\n"
        'gcloud run deploy "${SERVICE_NAME}" --image "${IMAGE}" --allow-unauthenticated\n'
    )
    _mock_manifest_response(
        body={"dockerfile": DOCKERFILE, "deploy_command": legacy_script}
    )

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--no-allow-unauthenticated",
        ],
    )

    assert result.exit_code == 1
    assert "CLOUD_RUN_ALLOW_UNAUTHENTICATED" in result.output
    assert "PUBLIC" in result.output
    assert run_mock.call_count == 0


def test_gcp_deploy_no_allow_unauthenticated(mocker: MockFixture, tmp_path: Path):
    """--no-allow-unauthenticated produces the 'false' value."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--no-allow-unauthenticated",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert env_overrides["CLOUD_RUN_ALLOW_UNAUTHENTICATED"] == "false"


def test_gcp_deploy_no_env_vars_means_no_env_vars_file(
    mocker: MockFixture, tmp_path: Path
):
    """Without --env or --envfile, REFLEX_ENV_VARS_FILE is absent from env_overrides."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert "REFLEX_ENV_VARS_FILE" not in env_overrides


def test_gcp_deploy_forwards_env_flag(mocker: MockFixture, tmp_path: Path):
    """--env KEY=VALUE writes a tempfile and forwards its path via REFLEX_ENV_VARS_FILE.

    Captures the file's contents during the run (the tempfile is unlinked
    afterward) and verifies the YAML body uses json-encoded values.
    """
    captured: dict = {}

    def capture(**kwargs):
        path = Path(kwargs["env_overrides"]["REFLEX_ENV_VARS_FILE"])
        captured["existed_during_run"] = path.exists()
        captured["path"] = path
        captured["yaml"] = path.read_text()
        return 0

    run_mock = _patch_environment(mocker)
    run_mock.side_effect = capture
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--env",
            "DB_URL=postgres://u:p@h/d",
            "--env",
            "FEATURE_FLAG=on",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert captured["existed_during_run"]
    assert not captured["path"].exists()  # cleaned up after run
    # YAML uses json.dumps per value, so embedded special chars are escaped.
    assert captured["yaml"] == 'DB_URL: "postgres://u:p@h/d"\nFEATURE_FLAG: "on"\n'


def test_gcp_deploy_envfile_loads_dotenv(mocker: MockFixture, tmp_path: Path):
    """--envfile reads a .env file via dotenv_values and forwards its contents."""
    envfile = tmp_path / ".env"
    envfile.write_text('DB_URL="postgres://u:p@h/d"\nFEATURE_FLAG=on\n')

    captured: dict = {}

    def capture(**kwargs):
        path = Path(kwargs["env_overrides"]["REFLEX_ENV_VARS_FILE"])
        captured["yaml"] = path.read_text()
        return 0

    run_mock = _patch_environment(mocker)
    run_mock.side_effect = capture
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--envfile",
            str(envfile),
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    yaml = captured["yaml"]
    assert 'DB_URL: "postgres://u:p@h/d"' in yaml
    assert 'FEATURE_FLAG: "on"' in yaml


def test_gcp_deploy_envfile_takes_precedence_over_env_with_warning(
    mocker: MockFixture, tmp_path: Path
):
    """When both --envfile and --env are passed, --envfile wins (matches existing flow)."""
    envfile = tmp_path / ".env"
    envfile.write_text("FROM_FILE=yes\n")

    captured: dict = {}

    def capture(**kwargs):
        path = Path(kwargs["env_overrides"]["REFLEX_ENV_VARS_FILE"])
        captured["yaml"] = path.read_text()
        return 0

    run_mock = _patch_environment(mocker)
    run_mock.side_effect = capture
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--envfile",
            str(envfile),
            "--env",
            "FROM_FLAG=no",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert "FROM_FILE" in captured["yaml"]
    assert "FROM_FLAG" not in captured["yaml"]
    assert "envfile" in result.output.lower()
    assert "ignoring --env" in result.output


def test_format_env_vars_yaml_escapes_specials():
    """Values with quotes, backslashes, and newlines round-trip via json.dumps."""
    from reflex_cli.v2 import gcp as gcp_module

    envs = {
        "QUOTED": 'has "quotes" and \\ backslash',
        "MULTILINE": "line1\nline2",
        "EMPTY": "",
    }
    yaml = gcp_module._format_env_vars_yaml(envs)
    # Each line is `KEY: <json-encoded-value>`.
    assert 'QUOTED: "has \\"quotes\\" and \\\\ backslash"' in yaml
    assert 'MULTILINE: "line1\\nline2"' in yaml
    assert 'EMPTY: ""' in yaml


def test_gcp_deploy_forwards_service_account(mocker: MockFixture, tmp_path: Path):
    """--service-account threads through to CLOUD_RUN_SERVICE_ACCOUNT."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--service-account",
            "my-sa@p.iam.gserviceaccount.com",
        ],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert (
        env_overrides["CLOUD_RUN_SERVICE_ACCOUNT"] == "my-sa@p.iam.gserviceaccount.com"
    )


def test_gcp_deploy_omits_service_account_when_unset(
    mocker: MockFixture, tmp_path: Path
):
    """Without --service-account, CLOUD_RUN_SERVICE_ACCOUNT is not in env_overrides.

    The deploy script defaults it to empty, so Cloud Run falls back to the
    project's default compute SA. Leaving the key out of env_overrides (rather
    than sending an empty string) keeps the dry-run output tidy.
    """
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env_overrides = run_mock.call_args.kwargs["env_overrides"]
    assert "CLOUD_RUN_SERVICE_ACCOUNT" not in env_overrides


def test_gcp_deploy_rejects_empty_service_account(mocker: MockFixture, tmp_path: Path):
    """An explicit --service-account "" errors instead of silently falling back.

    A common footgun is `--service-account "$VAR"` in CI where VAR is unset; the
    flag would otherwise resolve to the default compute SA against user intent.
    """
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--service-account",
            "",
        ],
        input="y\n",
    )

    assert result.exit_code == 2
    run_mock.assert_not_called()


def test_gcp_deploy_rejects_negative_min_instances(mocker: MockFixture, tmp_path: Path):
    """--min-instances is IntRange(min=0); negative values fail at the CLI layer."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--min-instances",
            "-1",
        ],
    )

    assert result.exit_code == 2
    assert "min-instances" in result.output.lower()
    assert run_mock.call_count == 0


def test_gcp_deploy_aborts_on_no(mocker: MockFixture, tmp_path: Path):
    """Declining the run prompt aborts before any staging."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--interactive",
        ],
        input="n\n",
    )

    assert result.exit_code == 1
    # Nothing was written into the source tree.
    assert not (tmp_path / "Dockerfile").exists()
    assert run_mock.call_count == 0


def test_gcp_deploy_propagates_script_failure(mocker: MockFixture, tmp_path: Path):
    run_mock = _patch_environment(mocker)
    run_mock.return_value = 7
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 7


def test_gcp_deploy_dry_run(
    mocker: MockFixture, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="reflex_cli.v2.gcp")
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert run_mock.call_count == 0
    assert not (tmp_path / "Dockerfile").exists()
    assert (
        "reflex_cli.v2.gcp",
        logging.INFO,
        "Dry run — nothing staged or executed.",
    ) in caplog.record_tuples


def test_gcp_deploy_existing_dockerfile_in_source_is_preserved(
    mocker: MockFixture, tmp_path: Path
):
    """An existing Dockerfile in --source is never read or modified."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()
    existing = tmp_path / "Dockerfile"
    existing.write_text("FROM existing\n")

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    assert existing.read_text() == "FROM existing\n"
    assert run_mock.call_count == 1


def test_gcp_deploy_requires_gcloud(mocker: MockFixture, tmp_path: Path):
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client",
        return_value=fake_client(),
    )
    mocker.patch(
        "reflex_cli.v2.gcp.shutil.which",
        side_effect=lambda name: None if name == "gcloud" else f"/usr/bin/{name}",
    )

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "gcloud" in result.output


def test_gcp_deploy_requires_docker(mocker: MockFixture, tmp_path: Path):
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client",
        return_value=fake_client(),
    )
    mocker.patch(
        "reflex_cli.v2.gcp.shutil.which",
        side_effect=lambda name: None if name == "docker" else f"/usr/bin/{name}",
    )

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "docker" in result.output.lower()


def test_gcp_deploy_requires_gcp_login(mocker: MockFixture, tmp_path: Path):
    _patch_environment(mocker, account="")

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "gcloud auth login" in result.output


def test_gcp_deploy_403_mentions_enterprise_tier(mocker: MockFixture, tmp_path: Path):
    """A 403 is explained as the plan it needs, not as the API's own wording."""
    _patch_environment(mocker)
    _mock_manifest_response(status_code=403, detail="denied")

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "Enterprise" in result.output


def test_gcp_deploy_reports_a_refused_manifest(mocker: MockFixture, tmp_path: Path):
    """A manifest the API will not hand over stops the deploy with its reason."""
    _patch_environment(mocker)
    _mock_manifest_response(status_code=500)

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "boom" in result.output


def test_gcp_deploy_default_version_is_timestamp(mocker: MockFixture, tmp_path: Path):
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    version = run_mock.call_args.kwargs["env_overrides"]["VERSION"]
    # YYYYMMDD-HHMMSS
    assert len(version) == 15
    assert version[8] == "-"
    assert version.replace("-", "").isdigit()


def test_gcp_deploy_no_interactive_skips_run_prompt(
    mocker: MockFixture, tmp_path: Path
):
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--no-interactive",
            "--token",
            "fake-token",
        ],
    )

    assert result.exit_code == 0, result.output
    # Source tree was not modified.
    assert not (tmp_path / "Dockerfile").exists()
    assert run_mock.call_count == 1


def test_gcp_deploy_env_is_restricted_to_allowlist(mocker: MockFixture, tmp_path: Path):
    """Verify the script env excludes host secrets and only includes allowlisted vars."""
    from reflex_cli.v2 import gcp as gcp_module

    _CLIENT.api.reset_mock(return_value=True, side_effect=True)
    mocker.patch(
        "reflex_cli.utils.hosting.get_authenticated_client", return_value=_CLIENT
    )
    mocker.patch(
        "reflex_cli.v2.gcp.shutil.which", side_effect=lambda n: f"/usr/bin/{n}"
    )
    mocker.patch(
        "reflex_cli.v2.gcp._get_active_gcp_account", return_value="u@example.com"
    )
    _mock_manifest_response()

    captured: dict[str, dict[str, str]] = {}

    def fake_run(*args, **kwargs):
        captured["env"] = kwargs["env"]
        return mock.MagicMock(returncode=0)

    mocker.patch("reflex_cli.v2.gcp.subprocess.run", side_effect=fake_run)
    mocker.patch.dict(
        os.environ,
        {
            "PATH": "/usr/bin",
            "HOME": "/home/test",
            "AWS_SECRET_ACCESS_KEY": "should-not-leak",
            "GITHUB_TOKEN": "also-secret",
            "DOCKER_HOST": "unix:///var/run/docker.sock",
            "MY_RANDOM_VAR": "should-not-leak",
        },
        clear=True,
    )

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
        input="y\n",
    )

    assert result.exit_code == 0, result.output
    env = captured["env"]
    # Allowlisted host vars are forwarded.
    assert env["PATH"] == "/usr/bin"
    assert env["HOME"] == "/home/test"
    assert env["DOCKER_HOST"] == "unix:///var/run/docker.sock"
    # Deploy overrides are present.
    assert env[gcp_module.ENV_GCP_PROJECT] == "p"
    # Host secrets are NOT forwarded.
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert "MY_RANDOM_VAR" not in env


def test_deploy_requires_gcp_target_flag(tmp_path: Path):
    """Without any target flag, the command errors with usage hint."""
    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 2
    assert "--gcp" in result.output


def test_build_cloudbuild_yaml_embeds_dockerfile_via_heredoc():
    r"""The cloudbuild.yaml writes the Dockerfile via a single-quoted heredoc.

    The single-quoted marker means bash treats `/\ in the Dockerfile body
    literally; `$` is doubled to `$$` so Cloud Build's substitution pass
    over `args` doesn't grab Dockerfile variables. YAML literal-block indent
    (6 spaces) gets stripped uniformly so the closing marker ends up at
    column 0.
    """
    from reflex_cli.v2 import gcp as gcp_module

    # Dockerfile with the kinds of `$`/`${...}` Cloud Build would otherwise
    # try to substitute, plus shell-meta chars that break naive quoting.
    dockerfile = (
        "FROM python:3.13-slim\n"
        'ENV PATH="${UV_PROJECT_ENVIRONMENT}/bin:$PATH"\n'
        "RUN echo $weird '\"chars\"' \\\nthings\n"
    )
    yaml = gcp_module._build_cloudbuild_yaml(dockerfile)

    # Heredoc opens and closes with the same single-quoted marker.
    assert "cat > Dockerfile <<'REFLEX_DOCKERFILE_EOF'" in yaml
    assert yaml.count("REFLEX_DOCKERFILE_EOF") == 2

    # Inside the heredoc body, every literal `$` from the Dockerfile is doubled
    # to escape Cloud Build's substitution pass. Slice out the heredoc body and
    # verify no bare `$` survives there.
    open_marker = "cat > Dockerfile <<'REFLEX_DOCKERFILE_EOF'\n"
    close_marker = "      REFLEX_DOCKERFILE_EOF\n"
    body_start = yaml.index(open_marker) + len(open_marker)
    body_end = yaml.index(close_marker)
    heredoc_body = yaml[body_start:body_end]
    # Every `$` in the heredoc body is part of a `$$` pair — i.e. no isolated `$`.
    assert "$" in heredoc_body  # sanity
    assert heredoc_body.replace("$$", "").count("$") == 0
    # Concrete escapes are present.
    assert '      ENV PATH="$${UV_PROJECT_ENVIRONMENT}/bin:$$PATH"' in heredoc_body
    assert "      RUN echo $$weird '\"chars\"' \\" in heredoc_body

    # Non-`$` Dockerfile lines pass through verbatim (with 6-space indent).
    assert "      FROM python:3.13-slim" in yaml
    assert "      things" in yaml

    # Build + push lines use the `_IMAGE` substitution (single `$`).
    assert 'docker build -t "$_IMAGE" .' in yaml
    assert 'docker push "$_IMAGE"' in yaml
    assert "images:\n  - $_IMAGE\n" in yaml


def test_build_cloudbuild_yaml_rejects_marker_collision():
    """If the Dockerfile happens to contain the heredoc marker as a whole line, error."""
    from reflex_cli.v2 import gcp as gcp_module

    dockerfile = "FROM scratch\nREFLEX_DOCKERFILE_EOF\nCMD true\n"
    with pytest.raises(ValueError, match="heredoc marker"):
        gcp_module._build_cloudbuild_yaml(dockerfile)


def test_rewrite_builds_submit_replaces_tag_form_with_config():
    """The rewrite consumes the full multi-line `gcloud builds submit ... .`."""
    from reflex_cli.v2 import gcp as gcp_module

    original = (
        "set -e\n"
        "gcloud builds submit \\\n"
        '    --tag "${IMAGE}" \\\n'
        '    --project "${GCP_PROJECT}" \\\n'
        "    .\n"
        'gcloud run deploy "${SERVICE_NAME}"\n'
    )

    rewritten = gcp_module._rewrite_builds_submit(original)

    assert "--tag" not in rewritten
    assert '--config="${REFLEX_CLOUDBUILD_YAML}"' in rewritten
    assert '--substitutions=_IMAGE="${IMAGE}"' in rewritten
    # Lines outside the rewritten block are preserved.
    assert rewritten.startswith("set -e\n")
    assert rewritten.endswith('gcloud run deploy "${SERVICE_NAME}"\n')


def test_rewrite_builds_submit_errors_if_pattern_missing():
    """Without a `gcloud builds submit` line, we fail loudly so the CLI surfaces it."""
    from reflex_cli.v2 import gcp as gcp_module

    with pytest.raises(ValueError, match="gcloud builds submit"):
        gcp_module._rewrite_builds_submit("echo nothing here\n")


def test_gcp_deploy_surfaces_rewrite_failure(mocker: MockFixture, tmp_path: Path):
    """If the manifest's script can't be rewritten, the command errors out clearly."""
    _patch_environment(mocker)
    _mock_manifest_response(
        body={
            "dockerfile": DOCKERFILE,
            "deploy_command": "#!/usr/bin/env bash\necho no build here\n",
        },
    )

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "gcloud builds submit" in result.output


def test_deploy_gcp_requires_gcp_project(mocker: MockFixture, tmp_path: Path):
    """With --gcp set but --gcp-project missing, errors before any auth/manifest call."""
    auth_mock = mocker.patch("reflex_cli.utils.hosting.get_authenticated_client")
    _CLIENT.api.reset_mock(return_value=True, side_effect=True)
    get_mock = _CLIENT.api.providers.cloud_run_manifest

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--source", str(tmp_path)],
    )

    assert result.exit_code == 2
    assert "--gcp-project" in result.output
    assert auth_mock.call_count == 0
    assert get_mock.call_count == 0


@pytest.fixture(autouse=True)
def _no_log_level_side_effects(mocker: MockFixture):
    mocker.patch("reflex_cli.utils.console.set_log_level")


def test_gcp_deploy_json_output(mocker: MockFixture, tmp_path: Path):
    """A standalone deploy reports where it deployed and whether it worked."""
    _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--region",
            "us-central1",
            "--service-name",
            "svc",
            "--version",
            "v1",
            "--source",
            str(tmp_path),
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "dry_run": False,
        "deployed": True,
        "exit_code": 0,
        "gcp_project": "p",
        "region": "us-central1",
        "service_name": "svc",
        "version": "v1",
    }


def test_gcp_deploy_json_output_on_dry_run(mocker: MockFixture, tmp_path: Path):
    """A dry run hands back what it would have staged, unrendered."""
    run_mock = _patch_environment(mocker)
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--dry-run",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert payload["dockerfile"] == DOCKERFILE
    assert "gcloud builds submit" in payload["deploy_script"]
    assert payload["deploy_env"]["GCP_PROJECT"] == "p"
    run_mock.assert_not_called()


def test_gcp_deploy_json_output_on_script_failure(mocker: MockFixture, tmp_path: Path):
    """A failing script still produces a document, alongside the non-zero exit."""
    run_mock = _patch_environment(mocker)
    run_mock.return_value = 7
    _mock_manifest_response()

    result = runner.invoke(
        hosting_cli,
        [
            "gcp-standalone",
            "--gcp",
            "--gcp-project",
            "p",
            "--source",
            str(tmp_path),
            "--json",
        ],
    )

    assert result.exit_code == 7
    payload = json.loads(result.stdout)
    assert payload["deployed"] is False
    assert payload["exit_code"] == 7


@pytest.mark.parametrize("field", ["dockerfile", "deploy_command"])
def test_gcp_deploy_rejects_an_empty_manifest_field(
    mocker: MockFixture, tmp_path: Path, field: str
):
    """A manifest missing either half cannot drive a deploy.

    Args:
        mocker: The pytest-mock fixture.
        tmp_path: The source directory to deploy from.
        field: The half of the manifest the API returned empty.
    """
    _patch_environment(mocker)
    _mock_manifest_response(body={**MANIFEST, field: "  "})

    result = runner.invoke(
        hosting_cli,
        ["gcp-standalone", "--gcp", "--gcp-project", "p", "--source", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert field in result.output
