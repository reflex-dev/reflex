"""This module provides utility functions to initialize the frontend skeleton."""

import json
import logging
import re
import uuid
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from reflex_base import constants
from reflex_base.config import Config, get_config
from reflex_base.environment import environment
from reflex_base.plugins.base import Plugin, VitePluginEntry
from reflex_base.plugins.embed import get_embed_plugin
from reflex_base.utils.exceptions import InvalidVitePluginError

from reflex.compiler import templates
from reflex.utils import net, path_ops
from reflex.utils.path_ops import write_file
from reflex.utils.prerequisites import (
    WEB_TEMPLATE_HASH_KEY,
    get_project_hash,
    get_web_dir,
    get_web_template_hash,
)
from reflex.utils.registry import get_npm_registry

logger = logging.getLogger(__name__)


def initialize_gitignore(
    gitignore_file: Path = constants.GitIgnore.FILE,
    files_to_ignore: set[str] | list[str] = constants.GitIgnore.DEFAULTS,
):
    """Initialize the template .gitignore file.

    Args:
        gitignore_file: The .gitignore file to create.
        files_to_ignore: The files to add to the .gitignore file.
    """
    # Combine with the current ignored files.
    current_ignore: list[str] = []
    if gitignore_file.exists():
        current_ignore = [ln.strip() for ln in gitignore_file.read_text().splitlines()]

    if set(files_to_ignore).issubset(current_ignore):
        logger.debug(f"{gitignore_file} already up to date.")
        return
    files_to_ignore = [ln for ln in files_to_ignore if ln not in current_ignore]
    files_to_ignore += current_ignore

    # Write files to the .gitignore file.
    gitignore_file.touch(exist_ok=True)
    logger.debug(f"Creating {gitignore_file}")
    gitignore_file.write_text("\n".join(files_to_ignore) + "\n")


AgentsMdAction = Literal["managed", "bridge"]


def _plan_agents_md(
    agents_file: Path, claude_file: Path
) -> list[tuple[Path, AgentsMdAction]]:
    """Decide which files receive the managed section or the CLAUDE.md bridge.

    Claude Code reads CLAUDE.md rather than AGENTS.md, so: if CLAUDE.md is
    missing, AGENTS.md is managed and a bridge importing it is planned; if
    CLAUDE.md is the same file as AGENTS.md (symlink) or already imports it,
    only AGENTS.md is managed; otherwise CLAUDE.md is managed directly, along
    with AGENTS.md if it already exists.

    Args:
        agents_file: The AGENTS.md file in the app root.
        claude_file: The CLAUDE.md file in the app root.

    Returns:
        (file, action) pairs to apply in order.
    """
    if not claude_file.exists():
        plan: list[tuple[Path, AgentsMdAction]] = [(agents_file, "managed")]
        # A broken symlink gets no bridge; writing it would create the target.
        if not claude_file.is_symlink():
            plan.append((claude_file, "bridge"))
        return plan
    if (
        agents_file.exists() and claude_file.samefile(agents_file)
    ) or constants.AgentsMd.CLAUDE_IMPORT in claude_file.read_text():
        return [(agents_file, "managed")]
    if agents_file.exists():
        return [(agents_file, "managed"), (claude_file, "managed")]
    return [(claude_file, "managed")]


def _apply_agents_md_action(
    file: Path, action: AgentsMdAction, managed_agents_md_text: str
):
    """Apply a planned AGENTS.md action to a file.

    For "managed", the marker-wrapped section replaces the existing valid
    begin..end span; if the file has no valid pair (markers missing, unpaired,
    or out of order), stray markers are dropped and the section is prepended,
    preserving user content. For "bridge", the one-line import is written.

    Args:
        file: The file to write.
        action: The action to apply.
        managed_agents_md_text: The marker-wrapped canonical content.
    """
    begin, end = constants.AgentsMd.BEGIN_MARKER, constants.AgentsMd.END_MARKER
    if action == "bridge":
        content = f"{constants.AgentsMd.CLAUDE_IMPORT}\n"
    elif not file.exists():
        content = managed_agents_md_text + "\n"
    else:
        existing = file.read_text()
        begin_idx = existing.find(begin)
        end_idx = existing.find(end, begin_idx + len(begin)) if begin_idx != -1 else -1
        if end_idx != -1:
            content = (
                existing[:begin_idx]
                + managed_agents_md_text
                + existing[end_idx + len(end) :]
            )
        else:
            # No valid begin..end pair: drop stray markers and prepend the section.
            remainder = existing.replace(begin, "").replace(end, "").strip("\n")
            content = managed_agents_md_text + (
                f"\n\n{remainder}\n" if remainder else "\n"
            )
    logger.debug(f"Creating {file}")
    file.write_text(content)


def initialize_agents_md(
    agents_file: Path = constants.AgentsMd.FILE,
    claude_file: Path = constants.AgentsMd.CLAUDE_FILE,
    url: str = constants.AgentsMd.CANONICAL_URL,
):
    """Write or refresh the Reflex-managed section of AGENTS.md and CLAUDE.md.

    Fetches the canonical content, then applies the plan from
    _plan_agents_md() to each file. A failed fetch is a warning, not an
    error, so init still succeeds offline.

    Args:
        agents_file: The AGENTS.md file to create or refresh in the app root.
        claude_file: The CLAUDE.md file bridging AGENTS.md for Claude Code.
        url: The canonical AGENTS.md to download.
    """
    plan = _plan_agents_md(agents_file, claude_file)

    import httpx2

    logger.debug(f"Fetching {url}")
    try:
        response = net.get(url, timeout=5)
        response.raise_for_status()
    except httpx2.HTTPError as e:
        logger.warning(f"Failed to fetch AGENTS.md from {url} due to {e}. Skipping.")
        return

    managed_agents_md_text = (
        f"{constants.AgentsMd.BEGIN_MARKER}\n"
        f"{response.text.strip()}\n"
        f"{constants.AgentsMd.END_MARKER}"
    )
    for file, action in plan:
        _apply_agents_md_action(file, action, managed_agents_md_text)


def _read_dependency_file(file_path: Path) -> tuple[str | None, str | None]:
    """Read a dependency file with a forgiving encoding strategy.

    Args:
        file_path: The file to read.

    Returns:
        A tuple of file content and the encoding used to read it.
    """
    try:
        return file_path.read_text(), None
    except UnicodeDecodeError:
        pass
    except Exception as e:
        logger.error(f"Failed to read {file_path} due to {e}.")
        raise SystemExit(1) from None

    try:
        return file_path.read_text(encoding="utf-8"), "utf-8"
    except UnicodeDecodeError:
        return None, None
    except Exception as e:
        logger.error(f"Failed to read {file_path} due to {e}.")
        raise SystemExit(1) from None


def _has_reflex_requirement_line(requirements_text: str) -> bool:
    """Check whether requirements.txt already contains reflex.

    Returns:
        Whether reflex is already present in the requirements text.
    """
    return any(
        _is_reflex_dependency_spec(line) for line in requirements_text.splitlines()
    )


def _is_reflex_dependency_spec(requirement: str) -> bool:
    """Check whether a dependency specification refers to the reflex package.

    Args:
        requirement: The dependency specification to check.

    Returns:
        Whether the specification refers to the reflex package.
    """
    requirement = requirement.strip()
    if not requirement.lower().startswith("reflex"):
        return False

    suffix = requirement[len("reflex") :]
    if suffix.startswith("["):
        extras_end = suffix.find("]")
        if extras_end == -1:
            return False
        suffix = suffix[extras_end + 1 :]

    return not suffix or suffix.lstrip().startswith((
        "==",
        "!=",
        ">=",
        "<=",
        "~=",
        ">",
        "<",
        ";",
        "@",
    ))


def initialize_requirements_txt(
    requirements_file_path: Path = Path(constants.RequirementsTxt.FILE),
    pyproject_file_path: Path = Path(constants.PyprojectToml.FILE),
) -> bool:
    """Initialize the requirements.txt file.

    If a project already uses pyproject.toml, leave dependency management to the
    package manager. Otherwise ensure requirements.txt pins the current Reflex
    version for legacy workflows.

    Returns:
        True if the user has to update the requirements.txt file.
    """
    if not requirements_file_path.exists() and pyproject_file_path.exists():
        return False

    requirements_file_path.touch(exist_ok=True)

    content, encoding = _read_dependency_file(requirements_file_path)
    if content is None:
        return True

    if _has_reflex_requirement_line(content):
        logger.debug(f"{requirements_file_path} already has reflex as dependency.")
        return False

    logger.debug(
        f"Appending {constants.RequirementsTxt.DEFAULTS_STUB} to {requirements_file_path}"
    )
    with requirements_file_path.open("a", encoding=encoding) as f:
        f.write(
            "\n" + constants.RequirementsTxt.DEFAULTS_STUB + constants.Reflex.VERSION
        )

    return False


#: Lockfiles persisted under ``reflex.lock/`` and mirrored into ``.web``.
#: Both bun and npm flows are covered so projects can be (re)built with
#: either package manager without losing pinned versions.
LOCKFILE_NAMES: tuple[str, ...] = (
    constants.Bun.LOCKFILE_PATH,
    constants.Node.LOCKFILE_PATH,
)
NO_PRUNE_LOCKFILE_NAMES: tuple[str, ...] = (constants.PackageJson.PATH,)


def get_root_lockfile_path(filename: str) -> Path:
    """Get a persisted lockfile path under the app root's reflex.lock dir.

    Args:
        filename: The lockfile basename (e.g. ``bun.lock``, ``package-lock.json``).

    Returns:
        The lockfile path inside ``<cwd>/reflex.lock/``.
    """
    return Path.cwd() / constants.Bun.ROOT_LOCKFILE_DIR / filename


def get_web_lockfile_path(filename: str) -> Path:
    """Get the mirrored lockfile path inside ``.web``.

    Args:
        filename: The lockfile basename.

    Returns:
        The lockfile path inside the ``.web`` directory.
    """
    return get_web_dir() / filename


def _copy_if_exists(src: Path, dest: Path, prune: bool = True) -> bool:
    """Copy ``src`` to ``dest`` (creating ``dest`` parents as needed).

    Args:
        src: The source file. If absent, ``dest`` is removed when present.
        dest: The destination file.
        prune: Remove destination file that does not exist in source.

    Returns:
        True if ``dest``'s effective contents changed (created from absence,
        overwritten with different bytes, or removed because ``src`` is gone).
    """
    if not src.exists():
        if dest.exists() and prune:
            logger.debug(f"Removing stale {dest}")
            path_ops.rm(dest)
            return True
        return False

    if dest.exists() and dest.read_bytes() == src.read_bytes():
        return False

    changed = dest.exists()
    path_ops.mkdir(dest.parent)
    logger.debug(f"Copying {src} to {dest}")
    path_ops.cp(src, dest)
    return changed


def sync_root_lockfile_to_web(filename: str, prune: bool = True) -> bool:
    """Mirror a single persisted lockfile into ``.web``.

    Args:
        filename: The lockfile basename.
        prune: Remove destination file that does not exist in source.

    Returns:
        True if ``.web``'s copy was meaningfully changed (overwritten with
        different bytes or removed because the root copy is gone). Initial
        creation does not count as a meaningful change since no install
        cache could exist yet.
    """
    return _copy_if_exists(
        get_root_lockfile_path(filename), get_web_lockfile_path(filename), prune=prune
    )


def sync_root_package_json_to_web() -> bool:
    """Render the persisted root package.json into ``.web``.

    ``package.json`` is not a plain lockfile: Reflex owns required fields such
    as the dev/build scripts, while the persisted root copy carries dependency
    pins and user-added metadata. Re-render it instead of byte-copying so a
    damaged root copy cannot remove required framework entries from ``.web``.

    Returns:
        True if an existing ``.web/package.json`` was meaningfully changed.
        Formatting and object key order do not count as changes.
        Initial creation does not count as a meaningful change since no install
        cache could exist yet.
    """
    root_package_json_path = get_root_lockfile_path(constants.PackageJson.PATH)
    if not root_package_json_path.exists():
        return sync_root_lockfile_to_web(constants.PackageJson.PATH, prune=False)

    output_path = get_web_lockfile_path(constants.PackageJson.PATH)
    rendered = _compile_package_json()
    if _read_package_json_object(output_path) == json.loads(rendered):
        return False

    changed = output_path.exists()
    path_ops.mkdir(output_path.parent)
    _write_package_json(output_path, rendered)
    return changed


def sync_root_lockfiles_to_web() -> bool:
    """Mirror every persisted lockfile into ``.web``.

    Returns:
        True if any ``.web`` lockfile was meaningfully changed.
    """
    # Materialize results so every lockfile is synced
    changed = [sync_root_lockfile_to_web(name) for name in LOCKFILE_NAMES] + [
        sync_root_package_json_to_web()
    ]
    return any(changed)


def sync_web_lockfile_to_root(filename: str):
    """Persist a single ``.web`` lockfile back to the app root.

    Args:
        filename: The lockfile basename.
    """
    web = get_web_lockfile_path(filename)
    if not web.exists():
        return
    root = get_root_lockfile_path(filename)
    path_ops.mkdir(root.parent)
    logger.debug(f"Copying {web} to {root}")
    path_ops.cp(web, root)


def sync_web_lockfiles_to_root():
    """Persist every ``.web`` lockfile back to the app root.

    Does nothing when ``REFLEX_PERSIST_LOCKFILES`` is disabled.
    """
    if not environment.REFLEX_PERSIST_LOCKFILES.get():
        return
    for name in LOCKFILE_NAMES + NO_PRUNE_LOCKFILE_NAMES:
        sync_web_lockfile_to_root(name)


def _write_package_json(package_json_path: Path, content: str):
    """Write package.json as UTF-8 with LF newlines, the way bun writes it.

    Args:
        package_json_path: The package.json file to write.
        content: The rendered package.json content.
    """
    package_json_path.write_text(content, encoding="utf-8", newline="\n")


def _read_package_json_object(package_json_path: Path) -> dict:
    """Read a package.json file as a JSON object.

    Args:
        package_json_path: The package.json file to read.

    Returns:
        The parsed JSON object, or an empty dict if the file is missing,
        cannot be parsed, or is not a JSON object.
    """
    if not package_json_path.exists():
        return {}
    try:
        parsed = json.loads(package_json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        logger.warning(
            f"Failed to read {package_json_path}: {e}; treating it as empty."
        )
        return {}
    if not isinstance(parsed, dict):
        logger.warning(
            f"Expected {package_json_path} to contain a JSON object, "
            f"got {type(parsed).__name__}; treating it as empty."
        )
        return {}
    return parsed


def _read_persisted_package_json() -> dict:
    """Read the persisted package.json from the app root.

    Returns:
        The parsed JSON object, or an empty dict if the file is missing,
        cannot be parsed, or is not a JSON object.
    """
    return _read_package_json_object(get_root_lockfile_path(constants.PackageJson.PATH))


def initialize_web_directory():
    """Initialize the web directory on reflex init."""
    logger.info("Initializing the web directory.")

    web_dir = get_web_dir()
    # Keep JSON writers out of their same-directory staging window while the
    # frontend tree is removed and recreated.
    with (
        path_ops.file_lock(web_dir / constants.Reflex.JSON),
        path_ops.file_lock(web_dir / constants.Dirs.ENV_JSON),
    ):
        # Reuse the hash if one is already created, so we don't over-write it when running reflex init
        project_hash = get_project_hash()

        logger.debug(f"Copying {constants.Templates.Dirs.WEB_TEMPLATE} to {web_dir}")
        path_ops.copy_tree(constants.Templates.Dirs.WEB_TEMPLATE, str(web_dir))

    logger.debug("Restoring lockfiles.")
    sync_root_lockfiles_to_web()

    logger.debug("Initializing the web directory.")
    initialize_package_json()
    sync_web_lockfiles_to_root()

    logger.debug("Initializing the bun config file.")
    initialize_bun_config()

    logger.debug("Initializing the .npmrc file.")
    initialize_npmrc()

    logger.debug("Initializing the public directory.")
    path_ops.mkdir(get_web_dir() / constants.Dirs.PUBLIC)

    logger.debug("Initializing the react-router.config.js file.")
    update_react_router_config()

    logger.debug("Initializing the vite.config.js file.")
    initialize_vite_config()

    logger.debug("Initializing the reflex.json file.")
    # Initialize the reflex json file.
    init_reflex_json(project_hash=project_hash)


def update_entry_client():
    """Write ``.web/app/entry.client.js`` from the framework-mode template.

    Skipped when any registered plugin reports ``provides_entry_client()`` —
    that plugin emits its own variant via a save task and overwriting it
    here would just be redone on the same compile.
    """
    if any(p.provides_entry_client() for p in get_config().plugins):
        return
    write_file(
        get_web_dir() / constants.Embed.ENTRY_PATH,
        (
            constants.Templates.Dirs.WEB_TEMPLATE / constants.Embed.ENTRY_PATH
        ).read_text(),
    )


def update_react_router_config(prerender_routes: bool = False):
    """Update react-router.config.js config from Reflex config.

    Args:
        prerender_routes: Whether to enable prerendering of routes.
    """
    write_file(
        get_web_dir() / constants.ReactRouter.CONFIG_FILE,
        _update_react_router_config(get_config(), prerender_routes=prerender_routes),
    )


def _update_react_router_config(config: Config, prerender_routes: bool = False):
    react_router_config = {
        "basename": config.prepend_frontend_path("/"),
        "future": {
            "unstable_optimizeDeps": True,
        },
        "ssr": False,
    }

    if prerender_routes:
        react_router_config["prerender"] = True
        react_router_config["build"] = constants.Dirs.BUILD_DIR

    return f"export default {json.dumps(react_router_config)};"


def _compile_package_json(*, source: dict | None = None):
    """Build package.json content for .web.

    Recovers ``dependencies`` and ``devDependencies`` from the persisted
    ``reflex.lock/package.json`` (when present) so resolved version pins
    survive a fresh ``reflex init``. User-added ``scripts`` are preserved;
    only the framework-owned ``dev`` and ``export`` entries are refreshed
    from constants. Any other persisted fields (e.g. ``packageManager``,
    ``engines``) are passed through unchanged.

    Everything a lockfile resolves against is reproduced verbatim, so the
    rendered file still pairs with the persisted lockfile: the framework
    entries in ``constants.PackageJson.DEPENDENCIES`` / ``DEV_DEPENDENCIES``
    are added later at install time via ``bun add`` (picking up strict pins),
    and ``overrides`` are carried over as persisted, with
    ``constants.PackageJson.OVERRIDES`` merged in by
    :func:`update_package_json_overrides` after the frozen install.

    Args:
        source: Local manifest to repair when no persisted manifest is available.

    Returns:
        Rendered package.json content as string.
    """
    persisted = source.copy() if source is not None else _read_persisted_package_json()
    extra_scripts = persisted.pop("scripts", None)
    scripts = {
        **(extra_scripts if isinstance(extra_scripts, dict) else {}),
        "dev": constants.PackageJson.Commands.DEV,
        "export": constants.PackageJson.Commands.EXPORT,
    }
    return templates.package_json_template(
        scripts=scripts,
        dependencies=persisted.pop("dependencies", None) or {},
        dev_dependencies=persisted.pop("devDependencies", None) or {},
        overrides=persisted.pop("overrides", None) or {},
        **persisted,
    )


def repair_web_package_json() -> dict:
    """Restore framework commands and discard malformed local dependency sections.

    Returns:
        The local manifest with the current framework commands.
    """
    path = get_web_lockfile_path(constants.PackageJson.PATH)
    manifest = _read_package_json_object(path)
    damaged = False
    for section in ("dependencies", "devDependencies"):
        if section in manifest and not isinstance(manifest[section], dict):
            del manifest[section]
            damaged = True
    scripts = manifest.get("scripts")
    if (
        damaged
        or not isinstance(scripts, dict)
        or scripts.get("dev") != constants.PackageJson.Commands.DEV
        or scripts.get("export") != constants.PackageJson.Commands.EXPORT
    ):
        rendered = _compile_package_json(source=manifest)
        _write_package_json(path, rendered)
        return json.loads(rendered)
    return manifest


def update_package_json_overrides() -> bool:
    """Merge the framework-owned overrides into ``.web/package.json``.

    ``overrides`` participate in dependency resolution, so injecting them
    while restoring the persisted ``package.json`` would desync it from the
    persisted lockfile and make ``--frozen-lockfile`` fail outright on any
    Reflex upgrade that introduces a new override. Applying them here instead
    keeps the restored pair intact for the frozen install; the caller
    refreshes the lockfile afterwards.

    User-added and previously resolved overrides are kept, with the
    framework-owned entries taking precedence on conflict.

    Returns:
        Whether ``.web/package.json`` was changed.
    """
    package_json_path = get_web_lockfile_path(constants.PackageJson.PATH)
    package_json = _read_package_json_object(package_json_path)
    if not package_json:
        # Nothing usable to merge into. initialize_package_json() renders a
        # full file upstream, so this only happens for a hand-damaged .web.
        return False

    overrides = package_json.get("overrides") or {}
    if not isinstance(overrides, dict):
        # A hand-edited value; leave it for the package manager to report.
        logger.warning(
            f"Expected overrides in {package_json_path} to be a JSON object, "
            f"got {type(overrides).__name__}; not applying framework overrides "
            f"{sorted(constants.PackageJson.OVERRIDES)}."
        )
        return False
    if all(
        overrides.get(name) == version
        for name, version in constants.PackageJson.OVERRIDES.items()
    ):
        return False

    package_json["overrides"] = {**overrides, **constants.PackageJson.OVERRIDES}
    logger.debug(f"Applying framework overrides to {package_json_path}")
    # Match bun's layout so its later rewrites leave the file unchanged.
    _write_package_json(
        package_json_path, json.dumps(package_json, indent=2, ensure_ascii=False) + "\n"
    )
    return True


def initialize_package_json():
    """Render and write in .web the package.json file."""
    output_path = get_web_dir() / constants.PackageJson.PATH
    _write_package_json(output_path, _compile_package_json())


# A static import statement; ``import(...)`` and ``import.meta`` are expressions.
_VITE_IMPORT_STATEMENT = re.compile(r"""\s*import[\s"'{*]""")


def _vite_plugin_entry_problem(entry: object) -> str | None:
    """Find what is wrong with an entry a plugin returned from ``get_vite_plugins``.

    Args:
        entry: The entry to check.

    Returns:
        The problem, or ``None`` when the entry can be rendered.
    """
    if not isinstance(entry, VitePluginEntry):
        return f"is a {type(entry).__name__}, not a VitePluginEntry"
    call = entry.call
    if not isinstance(call, str) or not (call := call.strip()):
        return f"has call={entry.call!r}, which is not a JavaScript expression"
    if call[-1] in ";,":
        return (
            f"has call={entry.call!r}, which must be an expression without a "
            f"trailing {call[-1]!r}"
        )
    if isinstance(entry.imports, str):
        return (
            f"has imports={entry.imports!r}, which must be a sequence of import "
            "statements, not a single string"
        )
    if not isinstance(entry.imports, Iterable):
        return (
            f"has imports={entry.imports!r}, which must be a sequence of import "
            "statements"
        )
    for statement in entry.imports:
        if not isinstance(statement, str) or not _VITE_IMPORT_STATEMENT.match(
            statement
        ):
            return f"has {statement!r} in imports, which is not an import statement"
    return None


def _get_vite_plugins(plugins: Sequence[Plugin]) -> list[VitePluginEntry]:
    """Collect the Vite plugins that the configured Reflex plugins contribute.

    Args:
        plugins: The configured plugins, in ``rxconfig.py`` order.

    Returns:
        The entries in plugin order, then in the order each plugin returned them.

    Raises:
        InvalidVitePluginError: When a plugin returns a malformed entry.
    """
    entries: list[VitePluginEntry] = []
    for plugin in plugins:
        for index, entry in enumerate(plugin.get_vite_plugins()):
            if problem := _vite_plugin_entry_problem(entry):
                msg = (
                    f"{type(plugin).__name__}.get_vite_plugins() returned an "
                    f"invalid entry: entry {index} {problem}."
                )
                raise InvalidVitePluginError(msg)
            entries.append(entry)
    return entries


def _compile_vite_config(config: Config):
    base = config.prepend_frontend_path("/")
    embed_plugin = get_embed_plugin()
    if embed_plugin and embed_plugin.embed_origin:
        # Cross-origin hosts must resolve assets against the bundle's server
        # rather than their own document.baseURI.
        base = embed_plugin.embed_origin.rstrip("/") + base
    return templates.vite_config_template(
        base=base,
        hmr=environment.VITE_HMR.get(),
        force_full_reload=environment.VITE_FORCE_FULL_RELOAD.get()
        or environment.REFLEX_DEV_PROD_REACT.get(),
        experimental_hmr=environment.VITE_EXPERIMENTAL_HMR.get(),
        prod_react=environment.REFLEX_DEV_PROD_REACT.get(),
        warmup_routes=environment.REFLEX_VITE_WARMUP_ROUTES.get(),
        react_compiler=config.react_compiler,
        css_minifier=config.frontend_css_minifier,
        sourcemap=environment.VITE_SOURCEMAP.get(),
        minify=environment.VITE_MINIFY.get(),
        allowed_hosts=config.vite_allowed_hosts,
        vite_plugins=_get_vite_plugins(config.plugins),
        react_vendor_chunk=environment.REFLEX_COMPILE_CACHE.get(),
    )


def initialize_vite_config():
    """Render and write in .web the vite.config.js file using Reflex config."""
    write_file(
        get_web_dir() / constants.ReactRouter.VITE_CONFIG_FILE,
        _compile_vite_config(get_config()),
    )


def _compile_postcss_config() -> str:
    """Get the default postcss.config.js, before any plugin modifies it.

    Returns:
        The content of the template file.
    """
    return (
        constants.Templates.Dirs.WEB_TEMPLATE / constants.Dirs.POSTCSS_JS
    ).read_text(encoding="utf-8")


def initialize_bun_config():
    """Initialize the bun config file."""
    bun_config_path = get_web_dir() / constants.Bun.CONFIG_PATH

    if (custom_bunfig := Path(constants.Bun.CONFIG_PATH)).exists():
        bunfig_content = custom_bunfig.read_text()
        logger.info(f"Copying custom bunfig.toml inside {get_web_dir()} folder")
    else:
        best_registry = get_npm_registry()
        bunfig_content = constants.Bun.DEFAULT_CONFIG.format(registry=best_registry)

    bun_config_path.write_text(bunfig_content)


def initialize_npmrc():
    """Initialize the .npmrc file."""
    npmrc_path = get_web_dir() / constants.Node.CONFIG_PATH

    if (custom_npmrc := Path(constants.Node.CONFIG_PATH)).exists():
        npmrc_content = custom_npmrc.read_text()
        logger.info(f"Copying custom .npmrc inside {get_web_dir()} folder")
    else:
        best_registry = get_npm_registry()
        npmrc_content = constants.Node.DEFAULT_CONFIG.format(registry=best_registry)

    npmrc_path.write_text(npmrc_content)


def init_reflex_json(project_hash: int | None):
    """Write the hash of the Reflex project to a REFLEX_JSON.

    Reuse the hash if one is already created, therefore do not
    overwrite it every time we run the reflex init command
    .

    Args:
        project_hash: The app hash.
    """
    if project_hash is not None:
        logger.debug(f"Project hash is already set to {project_hash}.")
    else:
        # Generate a uuid4 and persist its 128-bit integer form. Telemetry
        # re-encodes it as the canonical UUID string before sending.
        project_hash = uuid.uuid4().int
        logger.debug(f"Setting project hash to {project_hash}.")

    # Write the hash and version to the reflex json file.
    reflex_json = {
        "version": constants.Reflex.VERSION,
        WEB_TEMPLATE_HASH_KEY: get_web_template_hash(),
        "project_hash": project_hash,
    }
    path_ops.update_json_file(get_web_dir() / constants.Reflex.JSON, reflex_json)
