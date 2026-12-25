"""Tests for the file selection of the workspace's hatch build configs."""

import importlib.util
import json
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import tomlkit
from hatchling.builders.plugin.interface import BuilderInterface
from hatchling.builders.sdist import SdistBuilder
from hatchling.builders.wheel import WheelBuilder
from hatchling.metadata.core import ProjectMetadata
from reflex_base.utils.exceptions import EnvironmentVarValueError

REPO_ROOT = Path(__file__).parents[2]

# The build hook that regenerates the stubs. The sdist ships it so that the
# wheel can be built from the sdist; the wheel itself has no use for it.
BUILD_HOOK = "scripts/hatch_build.py"

# The build hook the component packages share.
STUB_PACKAGE_HOOK = "packages/hatch-reflex-pyi/src/hatch_reflex_pyi/plugin.py"

# Everything the reflex distributions are meant to ship: the package and its
# generated stubs.
SELECTED = [
    "reflex/app.py",
    "reflex/__init__.pyi",
    "reflex/components/__init__.pyi",
]

# Sibling workspace packages bundle their own stubs and templates, so none of
# their files belong in the reflex distributions. Neither do the pyi_generator
# golden files, which are only test fixtures.
NOT_SELECTED = [
    "packages/reflex-components-core/src/reflex_components_core/el/element.py",
    "packages/reflex-components-core/src/reflex_components_core/el/element.pyi",
    "packages/reflex-components-lucide/src/reflex_components_lucide/icon.pyi",
    "packages/reflex-frontend/src/utils/state.js",
    "tests/units/reflex_base/utils/pyi_generator/golden/var_types.pyi",
    "docs/app/docs.py",
]

BUILDERS = pytest.mark.parametrize(
    "builder_class", [SdistBuilder, WheelBuilder], ids=["sdist", "wheel"]
)


@pytest.fixture
def builder(builder_class: type[BuilderInterface]) -> BuilderInterface:
    return builder_class(str(REPO_ROOT))


def stub_packages() -> list[Path]:
    """Find the workspace packages that generate stubs at build time.

    Discovery keys off the build hook rather than off the artifact patterns, so
    that dropping a package's patterns fails its assertions below instead of
    quietly dropping it from the parametrization.

    Returns:
        The directory of every package that runs the stub generator.
    """
    packages = []
    for path in sorted((REPO_ROOT / "packages").glob("*/pyproject.toml")):
        build_config = SdistBuilder(str(path.parent)).config.build_config
        if "reflex-pyi" in build_config.get("hooks", {}):
            packages.append(path.parent)
    return packages


@BUILDERS
@pytest.mark.parametrize("relative_path", SELECTED)
def test_build_selects_reflex_files(builder: BuilderInterface, relative_path: str):
    assert builder.config.include_path(relative_path)


@BUILDERS
@pytest.mark.parametrize("relative_path", NOT_SELECTED)
def test_build_skips_files_outside_reflex(
    builder: BuilderInterface, relative_path: str
):
    assert not builder.config.include_path(relative_path)


@BUILDERS
def test_build_walks_only_the_reflex_tree(
    builder: BuilderInterface, builder_class: type[BuilderInterface]
):
    allowed = {BUILD_HOOK} if builder_class is SdistBuilder else set()
    selected = {
        Path(included.relative_path).as_posix()
        for included in builder.recurse_included_files()
    }
    outside = sorted(
        path
        for path in selected
        if not path.startswith("reflex/") and path not in allowed
    )
    assert outside == []


def test_sdist_ships_the_build_hook():
    assert SdistBuilder(str(REPO_ROOT)).config.include_path(BUILD_HOOK)


def test_wheel_omits_the_build_hook():
    assert not WheelBuilder(str(REPO_ROOT)).config.include_path(BUILD_HOOK)


@BUILDERS
@pytest.mark.parametrize("package", stub_packages(), ids=lambda path: path.name)
def test_package_ships_only_its_own_stubs(
    builder_class: type[BuilderInterface], package: Path
):
    config = builder_class(str(package)).config
    assert config.include_path("src/module/component.pyi")
    # Anything a package keeps beside `src` — fixtures, docs, a vendored
    # checkout — is not part of what it distributes.
    assert not config.include_path("tests/golden.pyi")


@pytest.mark.parametrize("package", stub_packages(), ids=lambda path: path.name)
def test_package_ships_py_typed(package: Path):
    """Type checkers ignore a package's stubs unless it ships a py.typed marker.

    Args:
        package: The workspace package directory.
    """
    markers = sorted((package / "src").glob("*/py.typed"))
    assert markers
    config = WheelBuilder(str(package)).config
    for marker in markers:
        assert config.include_path(marker.relative_to(package).as_posix())


def build_hook(root: Path, directory: Path, target: str = "wheel"):
    """Load the stub-generating build hook and instantiate it against a root.

    Args:
        root: The project root the hook runs against.
        directory: The build output directory.
        target: The distribution target.

    Returns:
        The hook's module and an instance bound to `root`.
    """
    directory.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("hatch_build", REPO_ROOT / BUILD_HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hook = module.CustomBuilder(
        str(root),
        {},
        WheelBuilder(str(root)).config,
        ProjectMetadata(
            str(root), None, {"project": {"name": "reflex", "version": "0.0.0"}}
        ),
        str(directory),
        target,
    )
    return module, hook


@pytest.mark.parametrize("marker_exists", [False, True])
@pytest.mark.parametrize("workspace", [False, True])
def test_sdist_omits_workspace_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    marker_exists: bool,
    workspace: bool,
):
    """Source archives must build without the checkout's workspace members.

    Args:
        tmp_path: The temporary project directory.
        monkeypatch: The pytest monkeypatch fixture.
        marker_exists: Whether stub generation already ran.
        workspace: Whether the source contains workspace settings.
    """
    config = tomlkit.parse((REPO_ROOT / "pyproject.toml").read_text())
    config["project"]["version"] = "0.0.0"
    config["project"]["dynamic"].remove("version")
    del config["tool"]["hatch"]["version"]
    if not workspace:
        del config["tool"]["uv"]["sources"]
        del config["tool"]["uv"]["workspace"]
    pyproject = tmp_path / "pyproject.toml"
    original = tomlkit.dumps(config)
    pyproject.write_text(original)
    (tmp_path / "README.md").write_text("Reflex")
    (tmp_path / "reflex").mkdir()
    (tmp_path / "reflex" / "__init__.pyi").write_text("# generated")

    directory = tmp_path / "dist"
    module, hook = build_hook(tmp_path, directory, "sdist")
    monkeypatch.setattr(
        module, "subprocess", SimpleNamespace(run=lambda *a, **kw: None)
    )
    if marker_exists:
        hook.marker().touch()
    builder = SdistBuilder(str(tmp_path))
    monkeypatch.setattr(builder, "get_build_hooks", lambda _: {"custom": hook})

    artifact = next(builder.build(directory=str(directory)))

    with tarfile.open(artifact) as archive:
        names = archive.getnames()
        assert names.count("reflex-0.0.0/pyproject.toml") == 1
        assert "reflex-0.0.0/reflex/__init__.pyi" in names
        archived = archive.extractfile("reflex-0.0.0/pyproject.toml")
        assert archived is not None
        packaged = tomlkit.parse(archived.read().decode())

    assert pyproject.read_text() == original
    assert packaged["project"] == config["project"]
    assert packaged["build-system"] == config["build-system"]
    assert packaged["tool"]["hatch"] == config["tool"]["hatch"]
    assert "sources" not in packaged["tool"]["uv"]
    assert "workspace" not in packaged["tool"]["uv"]
    assert (
        packaged["tool"]["uv"]["required-version"]
        == config["tool"]["uv"]["required-version"]
    )


EXPECTED_STUBS = ["reflex/__init__.pyi", "reflex/experimental/memo.pyi"]


@pytest.mark.parametrize(
    ("build_version", "present", "regenerates"),
    [
        # An editable install builds against the checkout, so it must not
        # rewrite stubs that are already there from whatever the installing
        # environment resolved to.
        ("editable", EXPECTED_STUBS, False),
        # A fresh clone has no stubs — they are gitignored — so the editable
        # install that `uv sync` performs is what creates them.
        ("editable", [], True),
        # A generator run that fails partway leaves a partial set that must not
        # suppress the next one.
        ("editable", EXPECTED_STUBS[:1], True),
        ("standard", EXPECTED_STUBS, True),
    ],
    ids=["complete", "fresh-checkout", "partial", "standard"],
)
def test_build_hook_regenerates_stubs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_version: str,
    present: list[str],
    regenerates: bool,
):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "pyi_hashes.json").write_text(
        json.dumps(dict.fromkeys([*EXPECTED_STUBS, "packages/other/mod.pyi"], ""))
    )
    written = [tmp_path / name for name in present]
    for stub in written:
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("# generated")

    runs = []
    module, hook = build_hook(tmp_path, tmp_path / "dist")
    monkeypatch.setattr(
        module, "subprocess", SimpleNamespace(run=lambda *a, **kw: runs.append(a))
    )

    hook.initialize(build_version, {})

    assert bool(runs) is regenerates
    # The generator is stubbed out, so a run that proceeded leaves the stubs it
    # would have rewritten unlinked; one that was skipped leaves them as found.
    if regenerates:
        assert not any(stub.exists() for stub in written)
    else:
        assert all(stub.exists() for stub in written)


@pytest.mark.parametrize(
    "manifest",
    ["", '{"reflex/__init__.pyi"', "[]", "null", "5"],
    ids=["empty", "truncated", "list", "null", "number"],
)
def test_build_hook_regenerates_on_an_unreadable_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: str
):
    """A manifest left half-written by an interrupted run must not fail the build."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "pyi_hashes.json").write_text(manifest)
    for name in EXPECTED_STUBS:
        stub = tmp_path / name
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("# generated")

    runs = []
    module, hook = build_hook(tmp_path, tmp_path / "dist")
    monkeypatch.setattr(
        module, "subprocess", SimpleNamespace(run=lambda *a, **kw: runs.append(a))
    )

    hook.initialize("editable", {})

    assert runs


def test_build_hook_ignores_marker_for_incomplete_editable_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A marker left by an earlier build must not stand in for a missing stub."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "pyi_hashes.json").write_text(
        json.dumps(dict.fromkeys(EXPECTED_STUBS, ""))
    )
    stub = tmp_path / EXPECTED_STUBS[0]
    stub.parent.mkdir(parents=True, exist_ok=True)
    stub.write_text("# generated")

    runs = []
    module, hook = build_hook(tmp_path, tmp_path / "dist")
    monkeypatch.setattr(
        module, "subprocess", SimpleNamespace(run=lambda *a, **kw: runs.append(a))
    )
    hook.marker().touch()

    hook.initialize("editable", {})

    assert runs


def stub_package_hook(root: Path, directory: Path):
    """Load the component packages' build hook and instantiate it against a root.

    Args:
        root: The project root the hook runs against.
        directory: The build output directory.

    Returns:
        The hook instance bound to `root`.
    """
    spec = importlib.util.spec_from_file_location(
        "hatch_reflex_pyi_plugin", REPO_ROOT / STUB_PACKAGE_HOOK
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fake-pkg"\nversion = "0.0.0"\n'
    )
    builder = WheelBuilder(str(root))
    return module.ReflexPyiBuildHook(
        str(root), {}, builder.config, builder.metadata, str(directory), "wheel"
    )


@pytest.mark.parametrize("hook_path", [BUILD_HOOK, STUB_PACKAGE_HOOK])
@pytest.mark.parametrize("setting", [None, "", "after_opt_out"])
def test_build_fails_when_a_module_cannot_be_imported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hook_path: str, setting: str | None
):
    """A stub that cannot be generated must not be silently left out of the build."""
    monkeypatch.delenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS", raising=False)
    directory = tmp_path / "dist"
    directory.mkdir()
    if hook_path == BUILD_HOOK:
        (tmp_path / "scripts").mkdir()
        package = tmp_path / "reflex" / "experimental"
        hook = build_hook(tmp_path, directory)[1]
        marker = hook.marker()
    else:
        package = tmp_path / "src" / "fake_pkg"
        hook = stub_package_hook(tmp_path, directory)
        marker = hook._marker()
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    if hook_path == BUILD_HOOK:
        (package.parent / "__init__.py").touch()
    # Two modules, since a single one is never handed to the worker pool.
    (package / "working.py").write_text("VALUE = 1\n")
    (package / "broken.py").write_text(
        "from pathlib import Path\n"
        "Path(__file__).with_suffix('.attempted').touch()\n"
        "import missing_build_dependency\n"
    )
    monkeypatch.chdir(tmp_path)

    attempted = package / "broken.attempted"
    if setting == "after_opt_out":
        monkeypatch.setenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS", "0")
        hook.initialize("standard", {})
        attempted.unlink()
        monkeypatch.delenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS")
    elif setting == "":
        monkeypatch.setenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS", "")

    with pytest.raises(subprocess.CalledProcessError):
        hook.initialize("standard", {})

    assert attempted.exists()
    assert not marker.exists()


@pytest.mark.parametrize("hook_path", [BUILD_HOOK, STUB_PACKAGE_HOOK])
@pytest.mark.parametrize(
    ("setting", "runs_twice"),
    [
        ("1", False),
        ("true", False),
        ("yes", False),
        ("Y", False),
        ("0", True),
        ("no", True),
    ],
)
def test_only_strict_builds_reuse_stubs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hook_path: str,
    setting: str,
    runs_twice: bool,
):
    """Every spelling of a strict build certifies its stubs, and no lenient one does."""
    monkeypatch.setenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS", setting)
    directory = tmp_path / "dist"
    directory.mkdir()
    if hook_path == BUILD_HOOK:
        (tmp_path / "scripts").mkdir()
        hook = build_hook(tmp_path, directory)[1]
    else:
        (tmp_path / "src" / "fake_pkg").mkdir(parents=True)
        hook = stub_package_hook(tmp_path, directory)
    runs = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: runs.append(a))

    hook.initialize("standard", {})
    hook.initialize("standard", {})

    assert len(runs) == (2 if runs_twice else 1)


@pytest.mark.parametrize("hook_path", [BUILD_HOOK, STUB_PACKAGE_HOOK])
def test_build_rejects_an_invalid_strict_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hook_path: str
):
    """A mistyped setting fails the build before any stub is deleted."""
    monkeypatch.setenv("PYI_GENERATOR_RAISE_FAILED_IMPORTS", "maybe")
    directory = tmp_path / "dist"
    directory.mkdir()
    if hook_path == BUILD_HOOK:
        (tmp_path / "scripts").mkdir()
        stub = tmp_path / "reflex" / "app.pyi"
        hook = build_hook(tmp_path, directory)[1]
    else:
        stub = tmp_path / "src" / "fake_pkg" / "app.pyi"
        hook = stub_package_hook(tmp_path, directory)
    stub.parent.mkdir(parents=True)
    stub.touch()

    with pytest.raises(EnvironmentVarValueError):
        hook.initialize("standard", {})

    assert stub.exists()


REFLEX_BASE = REPO_ROOT / "packages" / "reflex-base"
WEB_TEMPLATE = "reflex_base/.templates/web"


@pytest.fixture
def reflex_base_checkout(tmp_path: Path) -> Path:
    """Lay out reflex-base beside a frontend package, as in the repository.

    The project is the real one — its build config and its hook — with a fixed
    version, since a temporary directory has no tags to derive one from.

    Args:
        tmp_path: The temporary directory.

    Returns:
        The reflex-base project root.
    """
    root = tmp_path / "packages" / "reflex-base"
    (root / "src" / "reflex_base").mkdir(parents=True)
    (root / "src" / "reflex_base" / "__init__.py").touch()
    (root / "README.md").write_text("reflex-base")
    shutil.copy(REFLEX_BASE / "hatch_build.py", root)
    config = tomlkit.parse((REFLEX_BASE / "pyproject.toml").read_text())
    config["project"]["version"] = "0.0.0"
    config["project"]["dynamic"].remove("version")
    del config["tool"]["hatch"]["version"]
    (root / "pyproject.toml").write_text(tomlkit.dumps(config))

    frontend = tmp_path / "packages" / "reflex-frontend"
    (frontend / "src" / "utils").mkdir(parents=True)
    (frontend / "src" / "utils" / "state.js").write_text("// state")
    (frontend / "src" / ".gitignore").write_text("/node_modules")
    (frontend / "tests").mkdir()
    (frontend / "tests" / "state.test.js").write_text("// test")
    (frontend / "package.json").write_text("{}")
    return root


def build_wheel(root: Path, directory: Path, version: str = "standard") -> set[str]:
    """Build a wheel and list what it holds.

    Args:
        root: The project root.
        directory: The build output directory.
        version: The kind of wheel: `standard` or `editable`.

    Returns:
        The path of every file in the wheel.
    """
    builder = WheelBuilder(str(root))
    artifact = next(builder.build(directory=str(directory), versions=[version]))
    with zipfile.ZipFile(artifact) as archive:
        return set(archive.namelist())


def test_reflex_base_wheel_embeds_the_frontend(
    reflex_base_checkout: Path, tmp_path: Path
):
    """A wheel built in the repository carries the frontend's `src`, and only that."""
    names = build_wheel(reflex_base_checkout, tmp_path / "dist")
    # The whole wheel: the frontend's tests and manifest, and the build hook,
    # are not in it.
    assert names == {
        "reflex_base/__init__.py",
        f"{WEB_TEMPLATE}/.gitignore",
        f"{WEB_TEMPLATE}/utils/state.js",
        "reflex_base-0.0.0.dist-info/METADATA",
        "reflex_base-0.0.0.dist-info/RECORD",
        "reflex_base-0.0.0.dist-info/WHEEL",
    }


def test_reflex_base_wheel_builds_from_its_sdist(
    reflex_base_checkout: Path, tmp_path: Path
):
    """The sdist carries the frontend, so its wheel needs no repository."""
    builder = SdistBuilder(str(reflex_base_checkout))
    artifact = next(builder.build(directory=str(tmp_path / "dist")))
    with tarfile.open(artifact) as archive:
        names = set(archive.getnames())
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert names == {
        "reflex_base-0.0.0/PKG-INFO",
        "reflex_base-0.0.0/README.md",
        "reflex_base-0.0.0/hatch_build.py",
        "reflex_base-0.0.0/pyproject.toml",
        "reflex_base-0.0.0/src/reflex_base/__init__.py",
        f"reflex_base-0.0.0/src/{WEB_TEMPLATE}/.gitignore",
        f"reflex_base-0.0.0/src/{WEB_TEMPLATE}/utils/state.js",
    }

    unpacked = tmp_path / "unpacked" / "reflex_base-0.0.0"
    assert build_wheel(unpacked, tmp_path / "from-sdist") == build_wheel(
        reflex_base_checkout, tmp_path / "from-checkout"
    )


def test_reflex_base_editable_install_embeds_nothing(reflex_base_checkout: Path):
    """An editable install reads the frontend package in place."""
    spec = importlib.util.spec_from_file_location(
        "reflex_base_hatch_build", reflex_base_checkout / "hatch_build.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = WheelBuilder(str(reflex_base_checkout))
    hook = module.FrontendBuildHook(
        str(reflex_base_checkout), {}, builder.config, builder.metadata, "", "wheel"
    )

    editable = {"force_include": {}}
    hook.initialize("editable", editable)
    assert editable["force_include"] == {}

    standard = {"force_include": {}}
    hook.initialize("standard", standard)
    assert list(standard["force_include"].values()) == [WEB_TEMPLATE]


def test_reflex_base_refuses_to_build_without_a_frontend(
    reflex_base_checkout: Path, tmp_path: Path
):
    """A wheel with no web template could not initialize an app."""
    frontend = reflex_base_checkout.parent / "reflex-frontend"
    shutil.rmtree(frontend)
    with pytest.raises(FileNotFoundError) as raised:
        build_wheel(reflex_base_checkout, tmp_path / "dist")
    assert str(raised.value) == (
        f"No frontend to embed: neither {frontend / 'src'} nor an sdist's copy exists."
    )


def test_frontend_package_is_where_the_build_hook_looks():
    """The hook and the checkout fallback both assume this location."""
    frontend = REFLEX_BASE.parent / "reflex-frontend"
    assert (frontend / "src" / "utils" / "state.js").is_file()
    assert (frontend / "package.json").is_file()


REFLEX_COMPONENTS_UI = REPO_ROOT / "packages" / "reflex-components-ui"
UI_JS_SRC = "reflex_components_ui/js/src"


@pytest.fixture
def reflex_components_ui_checkout(tmp_path: Path) -> Path:
    """Lay out reflex-components-ui around its javascript package.

    The project is the real one — its build config and its hook — with a fixed
    version, since a temporary directory has no tags to derive one from, and
    without the stub generator, which other tests cover.

    Args:
        tmp_path: The temporary directory.

    Returns:
        The reflex-components-ui project root.
    """
    root = tmp_path / "packages" / "reflex-components-ui"
    (root / "src" / "reflex_components_ui").mkdir(parents=True)
    (root / "src" / "reflex_components_ui" / "__init__.py").touch()
    (root / "README.md").write_text("reflex-components-ui")
    shutil.copy(REFLEX_COMPONENTS_UI / "hatch_build.py", root)
    config = tomlkit.parse((REFLEX_COMPONENTS_UI / "pyproject.toml").read_text())
    config["project"]["version"] = "0.0.0"
    config["project"]["dynamic"].remove("version")
    del config["tool"]["hatch"]["version"]
    del config["tool"]["hatch"]["build"]["hooks"]["reflex-pyi"]
    (root / "pyproject.toml").write_text(tomlkit.dumps(config))

    js = root / "js"
    (js / "src" / "tokens").mkdir(parents=True)
    (js / "src" / "tokens" / "space.stylex.js").write_text("// space")
    (js / "src" / "base.css").write_text("/* base */")
    (js / "tests").mkdir()
    (js / "tests" / "lint.test.js").write_text("// test")
    (js / "node_modules" / "eslint").mkdir(parents=True)
    (js / "node_modules" / "eslint" / "index.js").write_text("// eslint")
    (js / "package.json").write_text("{}")
    return root


def test_reflex_components_ui_wheel_embeds_the_javascript(
    reflex_components_ui_checkout: Path, tmp_path: Path
):
    """A wheel carries the javascript package's `src`, and only that of it."""
    names = build_wheel(reflex_components_ui_checkout, tmp_path / "dist")
    # The whole wheel: the javascript package's tests, manifest and installed
    # dependencies, and the build hook, are not in it.
    assert names == {
        "reflex_components_ui/__init__.py",
        f"{UI_JS_SRC}/base.css",
        f"{UI_JS_SRC}/tokens/space.stylex.js",
        "reflex_components_ui-0.0.0.dist-info/METADATA",
        "reflex_components_ui-0.0.0.dist-info/RECORD",
        "reflex_components_ui-0.0.0.dist-info/WHEEL",
    }


def test_reflex_components_ui_wheel_builds_from_its_sdist(
    reflex_components_ui_checkout: Path, tmp_path: Path
):
    """The sdist carries `js/src` where the repository has it, and no tooling."""
    builder = SdistBuilder(str(reflex_components_ui_checkout))
    artifact = next(builder.build(directory=str(tmp_path / "dist")))
    with tarfile.open(artifact) as archive:
        names = set(archive.getnames())
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert names == {
        "reflex_components_ui-0.0.0/PKG-INFO",
        "reflex_components_ui-0.0.0/README.md",
        "reflex_components_ui-0.0.0/hatch_build.py",
        "reflex_components_ui-0.0.0/pyproject.toml",
        "reflex_components_ui-0.0.0/src/reflex_components_ui/__init__.py",
        "reflex_components_ui-0.0.0/js/src/base.css",
        "reflex_components_ui-0.0.0/js/src/tokens/space.stylex.js",
    }

    unpacked = tmp_path / "unpacked" / "reflex_components_ui-0.0.0"
    assert build_wheel(unpacked, tmp_path / "from-sdist") == build_wheel(
        reflex_components_ui_checkout, tmp_path / "from-checkout"
    )


def test_reflex_components_ui_embeds_only_in_a_standard_wheel(
    reflex_components_ui_checkout: Path,
):
    """An editable install reads `js/src` in place, and an sdist ships it as it is."""
    root = reflex_components_ui_checkout
    spec = importlib.util.spec_from_file_location(
        "reflex_components_ui_hatch_build", root / "hatch_build.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = WheelBuilder(str(root))

    def force_include(target: str, version: str) -> dict[str, str]:
        hook = module.JavascriptBuildHook(
            str(root), {}, builder.config, builder.metadata, "", target
        )
        build_data = {"force_include": {}}
        hook.initialize(version, build_data)
        return build_data["force_include"]

    assert force_include("wheel", "editable") == {}
    assert force_include("sdist", "standard") == {}
    assert force_include("wheel", "standard") == {str(root / "js" / "src"): UI_JS_SRC}


def test_reflex_components_ui_refuses_to_build_without_javascript(
    reflex_components_ui_checkout: Path, tmp_path: Path
):
    """A wheel with no javascript could not compile a component."""
    js_src = reflex_components_ui_checkout / "js" / "src"
    shutil.rmtree(js_src)
    with pytest.raises(FileNotFoundError) as raised:
        build_wheel(reflex_components_ui_checkout, tmp_path / "dist")
    assert str(raised.value) == f"No javascript to embed: {js_src} does not exist."


def test_javascript_package_is_where_the_build_hook_looks():
    """The hook and the checkout fallback both assume this location."""
    js = REFLEX_COMPONENTS_UI / "js"
    assert (js / "src" / "README.md").is_file()
    assert (js / "package.json").is_file()


@pytest.mark.parametrize(
    "package",
    [path for path in stub_packages() if path.name != "reflex-components-core"],
    ids=lambda path: path.name,
)
@BUILDERS
def test_stub_build_uses_runtime_requirements(
    builder_class: type[BuilderInterface], package: Path
):
    """Stub generation resolves every runtime dependency at its declared floor."""
    builder = builder_class(str(package))
    assert set(builder.metadata.core.dependencies) <= set(builder.config.dependencies)


@BUILDERS
def test_core_stub_build_uses_runtime_requirements(
    builder_class: type[BuilderInterface],
):
    """Stub generation imports core modules against their declared version floors."""
    core = builder_class(str(REPO_ROOT / "packages" / "reflex-components-core"))
    assert set(core.config.dependencies) == {"ruff", *core.metadata.core.dependencies}
