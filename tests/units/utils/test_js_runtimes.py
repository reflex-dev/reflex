"""Tests for reflex.utils.js_runtimes install gating."""

from pathlib import Path
from unittest import mock

import pytest
from reflex_base import constants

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


@pytest.mark.parametrize(
    ("node_supported", "bun", "expected"),
    [
        (True, True, "/usr/bin/node"),
        (True, False, "/usr/bin/node"),
        (False, True, str(BUN_PATH)),
    ],
)
def test_get_js_runtime_prefers_a_supported_node(
    monkeypatch, node_supported: bool, bun: bool, expected: str
):
    """Bun stands in when node is missing or too old.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        node_supported: Whether a supported node is installed.
        bun: Whether bun is discoverable.
        expected: The runtime that must be chosen.
    """
    _patch_manager_paths(monkeypatch, bun=bun, npm=False)
    monkeypatch.setattr(js_runtimes, "check_node_version", lambda: node_supported)
    monkeypatch.setattr(js_runtimes.path_ops, "get_node_path", lambda: "/usr/bin/node")

    assert js_runtimes.get_js_runtime() == expected


def test_get_js_runtime_reports_a_missing_runtime(monkeypatch, caplog):
    """Without node and bun the user is told what to install.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    _patch_manager_paths(monkeypatch, bun=False, npm=False)
    _patch_unsupported_node(monkeypatch)

    with pytest.raises(SystemExit) as exc_info:
        js_runtimes.get_js_runtime()

    assert exc_info.value.code == 1
    assert [record.getMessage() for record in caplog.records] == [
        (
            f"runtime_ssr=True needs Node.js {constants.Node.MIN_VERSION} or higher, or "
            "Bun, to render pages, and neither was found. Install Node.js, or run "
            "`reflex init` to install Bun."
        )
    ]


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
