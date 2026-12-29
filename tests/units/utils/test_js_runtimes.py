"""Tests for reflex.utils.js_runtimes."""

import json
import shlex
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from reflex.utils import js_runtimes

BUN_PATH = Path("/usr/bin/bun")
NPM_PATH = Path("/usr/bin/npm")


@pytest.fixture
def install_mocks(monkeypatch):
    """Replace every side effect of install_frontend_packages with recorders.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        A dict of recorder lists keyed by side-effect name.
    """
    calls: dict[str, list] = {
        "sync_to_web": [],
        "install": [],
        "drop": [],
        "sync_to_root": [],
    }
    monkeypatch.setattr(js_runtimes.frontend_skeleton, "repair_web_package_json", dict)
    monkeypatch.setattr(
        js_runtimes,
        "_sync_root_lockfiles_for_frontend_install",
        lambda: calls["sync_to_web"].append(1),
    )
    monkeypatch.setattr(
        js_runtimes,
        "_install_frontend_packages",
        lambda *args: calls["install"].append(args),
    )
    monkeypatch.setattr(
        js_runtimes,
        "_drop_lockfile_of_other_package_manager",
        lambda manager: calls["drop"].append(manager),
    )
    monkeypatch.setattr(
        js_runtimes.frontend_skeleton,
        "sync_web_lockfiles_to_root",
        lambda: calls["sync_to_root"].append(1),
    )
    return calls


def _fake_config() -> mock.Mock:
    """Build a minimal config for install_frontend_packages.

    Returns:
        A mock config with no plugins and frozen lockfile installs.
    """
    return mock.Mock(plugins=[], frozen_lockfile=True)


def _patch_manager_paths(monkeypatch, bun: bool, npm: bool) -> None:
    """Point package-manager discovery at fake executables.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        bun: Whether bun is discoverable.
        npm: Whether npm is discoverable.
    """
    monkeypatch.setattr(
        js_runtimes.path_ops,
        "get_bun_path",
        lambda: BUN_PATH if bun else None,
    )
    monkeypatch.setattr(
        js_runtimes.path_ops,
        "get_npm_path",
        lambda: NPM_PATH if npm else None,
    )


def _patch_unsupported_node(monkeypatch) -> None:
    """Make the node version check fail with no detected version.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(js_runtimes, "check_node_version", lambda: False)
    monkeypatch.setattr(js_runtimes, "get_node_version", lambda: None)


def test_install_never_starts_with_unsupported_node(monkeypatch, install_mocks, caplog):
    """A failed node-version preflight must leave no lockfile side effects.

    Regression test for #6976: an npm install that the run later rejects
    persisted npm lockfile state into reflex.lock/, silently switching the
    project to npm and breaking later bun runs.
    """
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: True)
    _patch_manager_paths(monkeypatch, bun=True, npm=True)
    _patch_unsupported_node(monkeypatch)

    with pytest.raises(SystemExit):
        js_runtimes.install_frontend_packages({"react"}, _fake_config())

    assert (
        f"Reflex requires node version {js_runtimes.constants.Node.MIN_VERSION} "
        "or higher to run, but the detected version is None"
    ) in caplog.text

    assert install_mocks["sync_to_web"] == [], "lockfiles were synced to .web"
    assert install_mocks["install"] == [], "npm install ran despite the gate"
    assert install_mocks["sync_to_root"] == [], "lockfiles were persisted"


def test_install_gates_npm_selected_as_fallback(monkeypatch, install_mocks):
    """The fallback to npm is gated the same way as explicit npm.

    The gate must key on the manager that will actually run, not on the
    npm preference flag: with bun missing, selection falls back to npm
    while prefer_npm_over_bun() stays False.
    """
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: False)
    _patch_manager_paths(monkeypatch, bun=False, npm=True)
    _patch_unsupported_node(monkeypatch)

    with pytest.raises(SystemExit):
        js_runtimes.install_frontend_packages({"react"}, _fake_config())

    assert install_mocks["sync_to_web"] == [], "lockfiles were synced to .web"
    assert install_mocks["install"] == [], "npm install ran despite the gate"
    assert install_mocks["sync_to_root"] == [], "lockfiles were persisted"


def test_install_proceeds_with_supported_node(monkeypatch, install_mocks):
    """The gate does not block npm installs when the node version is supported."""
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: True)
    _patch_manager_paths(monkeypatch, bun=True, npm=True)
    monkeypatch.setattr(js_runtimes, "check_node_version", lambda: True)

    js_runtimes.install_frontend_packages({"react"}, _fake_config())

    assert install_mocks["install"] != [], "install did not run"
    assert install_mocks["sync_to_root"] != [], "lockfiles were not persisted"


def test_install_ignores_node_version_under_bun(monkeypatch, install_mocks):
    """The bun path never gated on node version and still does not."""
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: False)
    _patch_manager_paths(monkeypatch, bun=True, npm=True)
    _patch_unsupported_node(monkeypatch)

    js_runtimes.install_frontend_packages({"react"}, _fake_config())

    assert install_mocks["install"] != [], "bun install was blocked"
    assert install_mocks["drop"] == [str(BUN_PATH)]


def test_validate_gates_npm_selected_as_fallback(monkeypatch):
    """Run-time validation rejects old node when npm is the selected manager."""
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: False)
    _patch_manager_paths(monkeypatch, bun=False, npm=True)
    _patch_unsupported_node(monkeypatch)

    with pytest.raises(SystemExit):
        js_runtimes.validate_frontend_dependencies(init=False)


def test_validate_init_defers_gate_until_bun_setup(monkeypatch):
    """Fresh init must not gate before install_bun can provide a manager.

    On a machine without bun, package-manager discovery selects npm, but
    init is exactly the phase that installs bun - exiting here would block
    the setup that makes the supported path available. The later install
    gate still stops an unsupported npm install before side effects.
    """
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: False)
    _patch_manager_paths(monkeypatch, bun=False, npm=True)
    _patch_unsupported_node(monkeypatch)

    js_runtimes.validate_frontend_dependencies()


def test_validate_init_gates_explicit_npm(monkeypatch):
    """Init still rejects old node up front when npm is explicitly preferred.

    install_bun skips bun setup under an npm preference, so deferring the
    gate would let init finish on an unsupported node.
    """
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: True)
    _patch_manager_paths(monkeypatch, bun=True, npm=True)
    _patch_unsupported_node(monkeypatch)

    with pytest.raises(SystemExit):
        js_runtimes.validate_frontend_dependencies()


def test_validate_does_not_gate_bun(monkeypatch):
    """Run-time validation stays node-agnostic while bun is selected."""
    monkeypatch.setattr(js_runtimes, "prefer_npm_over_bun", lambda: False)
    _patch_manager_paths(monkeypatch, bun=True, npm=True)
    _patch_unsupported_node(monkeypatch)

    js_runtimes.validate_frontend_dependencies(init=False)


@pytest.mark.usefixtures("windows_text_io")
def test_existing_web_package_sections_reads_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The declared packages are read as UTF-8 whatever the locale encoding.

    Args:
        tmp_path: Temporary .web directory.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setattr(js_runtimes.frontend_skeleton, "get_web_dir", lambda: tmp_path)
    (tmp_path / "package.json").write_bytes(
        '{"description": "\u0101", "dependencies": {"a": "1"}, '
        '"devDependencies": {"b": "1"}}'.encode()
    )
    assert js_runtimes._existing_web_package_sections() == ({"a"}, {"b"})


@pytest.mark.parametrize("content", [b"{invalid", b"\xff{}"])
def test_existing_web_package_sections_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes
):
    """An unreadable package.json (invalid JSON or not UTF-8) declares nothing.

    Args:
        tmp_path: Temporary .web directory.
        monkeypatch: Pytest monkeypatch fixture.
        content: Unreadable file content.
    """
    monkeypatch.setattr(js_runtimes.frontend_skeleton, "get_web_dir", lambda: tmp_path)
    (tmp_path / "package.json").write_bytes(content)
    assert js_runtimes._existing_web_package_sections() == (set(), set())


SECRET_KEYS = {
    "REFLEX_SECRET_KEY": "a" * 64,
    "__REFLEX_GENERATED_SECRET_KEY": "b" * 64,
}


@pytest.fixture
def secret_keys_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set both session keys, and variables an install needs, in this process.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """
    for name, value in SECRET_KEYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("NPM_TOKEN", "registry-token")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")


def _without_secret_keys(inherited: dict[str, str]) -> dict[str, str]:
    """Drop the session keys from the environment a child inherited.

    Args:
        inherited: The environment of a child that inherited everything.

    Returns:
        The environment without the keys.
    """
    assert {name: inherited[name] for name in SECRET_KEYS} == SECRET_KEYS
    return {name: value for name, value in inherited.items() if name not in SECRET_KEYS}


@pytest.mark.usefixtures("secret_keys_env")
@pytest.mark.parametrize("ssl_no_verify", [False, True])
def test_package_manager_does_not_receive_backend_secret_keys(
    ssl_no_verify: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Every package manager command gets all variables except the session keys.

    Python stands in for the package manager: ``python add ...`` runs the
    script ``add`` in the web directory, which records its environment.

    Args:
        ssl_no_verify: Whether TLS verification is disabled for the install.
        tmp_path: Temporary .web directory.
        monkeypatch: Pytest monkeypatch fixture.
    """
    calls = tmp_path / "calls.jsonl"
    for command in ("remove", "install", "add"):
        (tmp_path / command).write_text(
            "import json, os, sys\n"
            f"with open({str(calls)!r}, 'a') as calls:\n"
            "    calls.write(json.dumps([sys.argv[0], dict(os.environ)]) + '\\n')\n"
        )
    (tmp_path / "package.json").write_text('{"dependencies": {"unused": "1.0.0"}}')
    (tmp_path / "bun.lock").touch()
    monkeypatch.setenv("SSL_NO_VERIFY", str(ssl_no_verify))
    monkeypatch.setattr(js_runtimes, "get_web_dir", lambda: tmp_path)
    monkeypatch.setattr(js_runtimes.frontend_skeleton, "get_web_dir", lambda: tmp_path)
    monkeypatch.setattr(
        js_runtimes.path_ops, "get_node_bin_path", lambda: tmp_path / "node"
    )
    js_runtimes.processes.new_process(
        [sys.executable, "add"],
        run=True,
        cwd=tmp_path,
        shell=js_runtimes.constants.IS_WINDOWS,
    ).check_returncode()
    expected = _without_secret_keys(json.loads(calls.read_text())[1])
    if ssl_no_verify:
        expected["NODE_TLS_REJECT_UNAUTHORIZED"] = "0"
    calls.unlink()

    js_runtimes._run_frontend_install(
        packages={"dependency@1.0.0"},
        development_dependencies={"dev-dependency@1.0.0"},
        frozen_lockfile=True,
        install_package_managers=[sys.executable],
    )

    assert [json.loads(line) for line in calls.read_text().splitlines()] == [
        ["remove", expected],
        ["install", expected],
        ["add", expected],
        ["add", expected],
    ]


@pytest.mark.usefixtures("secret_keys_env")
@pytest.mark.skipif(
    js_runtimes.constants.IS_WINDOWS, reason="Windows installs bun with PowerShell"
)
def test_bun_install_script_does_not_receive_backend_secret_keys(
    dump_env_command: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The bun install script gets all variables except the session keys.

    Args:
        dump_env_command: Command that records its environment.
        tmp_path: Directory the command writes to.
        monkeypatch: Pytest monkeypatch fixture.
    """
    child_env = tmp_path / "child-env.json"
    install_script = shlex.join(dump_env_command)
    monkeypatch.setattr(js_runtimes, "npm_escape_hatch", lambda: False)
    monkeypatch.setattr(js_runtimes.path_ops, "get_bun_path", lambda: None)
    monkeypatch.setattr(js_runtimes.path_ops, "which", lambda name: tmp_path / name)
    monkeypatch.setattr(
        js_runtimes.net, "get", lambda url: mock.Mock(text=install_script)
    )
    (tmp_path / "install.sh").write_text(install_script)
    subprocess.run(["bash", str(tmp_path / "install.sh")], check=True)
    expected = _without_secret_keys(json.loads(child_env.read_text()))
    child_env.unlink()

    js_runtimes.install_bun()

    assert json.loads(child_env.read_text()) == {
        **expected,
        "BUN_INSTALL": str(js_runtimes.constants.Bun.ROOT_PATH),
        "BUN_VERSION": js_runtimes.constants.Bun.VERSION,
    }


@pytest.mark.usefixtures("secret_keys_env")
def test_bun_powershell_installer_does_not_receive_backend_secret_keys(
    dump_env_command: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The PowerShell bun installer gets all variables except the session keys.

    A script on PATH stands in for ``powershell``.

    Args:
        dump_env_command: Command that records its environment.
        tmp_path: Directory the command writes to.
        monkeypatch: Pytest monkeypatch fixture.
    """
    child_env = tmp_path / "child-env.json"
    if js_runtimes.constants.IS_WINDOWS:
        (tmp_path / "powershell.cmd").write_text(
            f"@{subprocess.list2cmdline(dump_env_command)}\n"
        )
    else:
        powershell = tmp_path / "powershell"
        powershell.write_text(f"#!/bin/sh\n{shlex.join(dump_env_command)}\n")
        powershell.chmod(0o755)
    monkeypatch.setattr(js_runtimes, "npm_escape_hatch", lambda: False)
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", True)
    monkeypatch.setattr(js_runtimes.path_ops, "get_bun_path", lambda: None)
    # The directory of ``powershell``, as node's directory comes first in PATH.
    monkeypatch.setattr(js_runtimes.path_ops, "get_node_bin_path", lambda: tmp_path)
    js_runtimes.processes.new_process(
        ["powershell", "-c", "install"], shell=True, run=True
    ).check_returncode()
    expected = _without_secret_keys(json.loads(child_env.read_text()))
    child_env.unlink()

    js_runtimes.install_bun()

    assert json.loads(child_env.read_text()) == {
        **expected,
        "BUN_INSTALL": str(js_runtimes.constants.Bun.ROOT_PATH),
        "BUN_VERSION": js_runtimes.constants.Bun.VERSION,
    }
