"""Building the app and initializing all prerequisites."""

from __future__ import annotations

import logging
import os
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from reflex_base import constants
from reflex_base.config import get_config

from reflex.utils import (
    build_cache,
    console,
    js_runtimes,
    path_ops,
    prerequisites,
    processes,
)
from reflex.utils.exec import frontend_env, is_in_app_harness

logger = logging.getLogger(__name__)


def set_env_json():
    """Write the upload url to a REFLEX_JSON."""
    config = get_config()
    env: dict[str, object] = {
        **{endpoint.name: endpoint.get_url() for endpoint in constants.Endpoint},
        "TRANSPORT": config.transport,
        "TEST_MODE": is_in_app_harness(),
        # The socket subprotocol; reflex.json is not bundled, as it holds the
        # project hash and the last run time, which change every build.
        "REFLEX_VERSION": constants.Reflex.VERSION,
    }
    for plugin in config.plugins:
        contribution = plugin.update_env_json()
        if contribution:
            env.update(contribution)
    path_ops.update_json_file(
        str(prerequisites.get_web_dir() / constants.Dirs.ENV_JSON),
        env,
    )


def _zip_compress_type(component_name: constants.ComponentName, file: Path) -> int:
    """Select compression suitable for one archive entry.

    Args:
        component_name: The archive being created.
        file: The source file being archived.

    Returns:
        The ZIP compression type for the file.
    """
    if component_name == constants.ComponentName.FRONTEND and file.suffix in {
        ".gz",
        ".br",
        ".zst",
    }:
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def _is_excluded_archive_path(
    path: Path, excluded_file_ids: set[tuple[int, int]]
) -> bool:
    """Check whether an archive path has an excluded file identity.

    Skips the stat call when nothing is excluded.

    Args:
        path: The path being considered for the archive.
        excluded_file_ids: Device and inode pairs that must be excluded.

    Returns:
        Whether the path refers to an excluded file or directory.
    """
    if not excluded_file_ids:
        return False
    stat = path.stat()
    return (stat.st_dev, stat.st_ino) in excluded_file_ids


def _symlink_in_relative_path(path: Path, root: Path) -> Path | None:
    """Find the first symlink among ``path`` and its parents below ``root``.

    Args:
        path: Matched path under ``root``.
        root: Archive root directory.

    Returns:
        The first symlinked path segment below ``root``, or None if there is none.
    """
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            return current
    return None


def _glob_archive_paths(
    root: Path, globs: list[str], excluded_file_ids: set[tuple[int, int]]
) -> tuple[list[Path], set[Path]]:
    """Match globs under the archive root, leaving out anything reached through a symlink.

    Args:
        root: The archive root directory.
        globs: The globs to match from ``root``.
        excluded_file_ids: Device and inode pairs that must be excluded.

    Returns:
        The matched paths to archive, and the symlinks that were skipped.
    """
    paths: list[Path] = []
    symlinks: set[Path] = set()
    for glob in globs:
        for path in root.glob(glob):
            if symlink := _symlink_in_relative_path(path, root):
                symlinks.add(symlink)
            elif not _is_excluded_archive_path(path, excluded_file_ids):
                paths.append(path)
    return paths, symlinks


def _split_symlinks(paths: Iterable[Path]) -> tuple[list[Path], list[Path]]:
    """Split paths into regular entries and symlinks.

    Args:
        paths: The paths to split.

    Returns:
        The paths that are not symlinks, and the paths that are.
    """
    regular_paths: list[Path] = []
    symlinks: list[Path] = []
    for path in paths:
        (symlinks if path.is_symlink() else regular_paths).append(path)
    return regular_paths, symlinks


def _warn_lost_symlinks(symlinks: set[Path], root: Path) -> None:
    """Warn about skipped symlinks whose files are left out of the archive.

    A link to a target inside ``root`` loses nothing: the target is archived
    under its own path. Links in assets/external are skipped silently: Reflex
    makes them for shared assets, and the frontend build copies their files.

    Args:
        symlinks: The skipped symlinks.
        root: The archive root directory.
    """
    external_assets = (
        root / constants.Dirs.APP_ASSETS / constants.Dirs.EXTERNAL_APP_ASSETS
    )
    for link in symlinks:
        if link.is_relative_to(external_assets):
            continue
        name = link.relative_to(root).as_posix()
        if not link.exists():
            logger.warning(f"Skipping broken symlink {name}.")
        elif not (target := link.resolve()).is_relative_to(root):
            logger.warning(
                f"Skipping symlink {name}, which points outside the app to {target}. "
                "Copy the files into the app to include them."
            )


def _zip(
    *,
    component_name: constants.ComponentName,
    target: Path,
    root_directory: Path,
    exclude_venv_directories: bool,
    include_db_file: bool = False,
    directory_names_to_exclude: set[str] | None = None,
    files_to_exclude: set[Path] | None = None,
    globs_to_include: list[str] | None = None,
) -> None:
    """Zip utility function.

    Args:
        component_name: The name of the component: backend or frontend.
        target: The target zip file.
        root_directory: The root directory to zip.
        exclude_venv_directories: Whether to exclude venv directories.
        include_db_file: Whether to include local sqlite db files.
        directory_names_to_exclude: The directory names to exclude.
        files_to_exclude: The files to exclude.
        globs_to_include: Apply these globs from the root_directory and always include them in the zip.

    """
    target = Path(target)
    root_directory = Path(root_directory).resolve()
    directory_names_to_exclude = directory_names_to_exclude or set()
    files_to_exclude = files_to_exclude or set()
    excluded_file_ids = set()
    for excluded_file in files_to_exclude:
        if excluded_file.exists():
            stat = excluded_file.stat()
            excluded_file_ids.add((stat.st_dev, stat.st_ino))

    files_to_zip: list[Path] = []
    # Symlinks are never archived, so nothing outside the app is pulled in.
    skipped_symlinks: set[Path] = set()
    # Traverse the root directory in a top-down manner. In this traversal order,
    # we can modify the dirs list in-place to remove directories we don't want to include.
    for directory_path, subdirectories_names, subfiles_names in os.walk(
        root_directory, topdown=True
    ):
        directory_path = Path(directory_path)
        # Modify the dirs in-place so excluded and hidden directories are skipped in next traversal.
        # os.walk lists a symlinked directory here but never descends into it.
        subdirectories_names[:] = [
            subdirectory_name
            for subdirectory_name in subdirectories_names
            if subdirectory_name not in directory_names_to_exclude
            and not _is_excluded_archive_path(
                directory_path / subdirectory_name, excluded_file_ids
            )
            and not subdirectory_name.startswith(".")
            and (
                not exclude_venv_directories
                or not _looks_like_venv_directory(directory_path / subdirectory_name)
            )
        ]
        skipped_symlinks.update(
            subdirectory_path
            for subdirectory_name in subdirectories_names
            if (subdirectory_path := directory_path / subdirectory_name).is_symlink()
        )
        # Hidden files and db files are excluded.
        subfile_paths, subfile_symlinks = _split_symlinks(
            directory_path / subfile_name
            for subfile_name in subfiles_names
            if not subfile_name.startswith(".")
            and (include_db_file or not subfile_name.endswith(".db"))
        )
        skipped_symlinks.update(subfile_symlinks)
        files_to_zip += [
            subfile_path
            for subfile_path in subfile_paths
            if not _is_excluded_archive_path(subfile_path, excluded_file_ids)
        ]
    glob_files, glob_symlinks = _glob_archive_paths(
        root_directory, globs_to_include or [], excluded_file_ids
    )
    files_to_zip += glob_files
    skipped_symlinks |= glob_symlinks
    _warn_lost_symlinks(skipped_symlinks, root_directory)
    # Create a progress bar for zipping the component.
    progress = console.progress()
    task = progress.add_task(
        f"Zipping {component_name.value}:", total=len(files_to_zip)
    )

    with progress, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zipf:
        for file in files_to_zip:
            logger.debug(f"{target}: {file}", extra={"progress": progress})
            progress.advance(task)
            zipf.write(
                file,
                file.relative_to(root_directory),
                compress_type=_zip_compress_type(component_name, file),
            )


def zip_app(
    frontend: bool = True,
    backend: bool = True,
    zip_dest_dir: str | Path | None = None,
    include_db_file: bool = False,
    backend_excluded_dirs: tuple[Path, ...] = (),
):
    """Zip up the app.

    Args:
        frontend: Whether to zip up the frontend app.
        backend: Whether to zip up the backend app.
        zip_dest_dir: The directory to export the zip file to.
        include_db_file: Whether to include the database file.
        backend_excluded_dirs: A tuple of files or directories to exclude from the backend zip.  Defaults to ().
    """
    zip_dest_dir = Path(zip_dest_dir or Path.cwd())
    zip_dest_dir.mkdir(parents=True, exist_ok=True)
    # The backend zip archives the app directory, which may hold zip_dest_dir.
    files_to_exclude = {
        (directory / component_name.zip()).resolve()
        for directory in (Path.cwd(), zip_dest_dir)
        for component_name in constants.ComponentName
    }

    if frontend:
        _zip(
            component_name=constants.ComponentName.FRONTEND,
            target=zip_dest_dir / constants.ComponentName.FRONTEND.zip(),
            root_directory=prerequisites.get_web_dir() / constants.Dirs.STATIC,
            files_to_exclude=files_to_exclude,
            exclude_venv_directories=False,
        )

    if backend:
        _zip(
            component_name=constants.ComponentName.BACKEND,
            target=zip_dest_dir / constants.ComponentName.BACKEND.zip(),
            root_directory=Path.cwd(),
            directory_names_to_exclude={"__pycache__"},
            files_to_exclude=files_to_exclude | set(backend_excluded_dirs),
            exclude_venv_directories=True,
            include_db_file=include_db_file,
            globs_to_include=[
                str(Path(constants.Dirs.WEB) / constants.Dirs.BACKEND / "*")
            ],
        )


def _duplicate_index_html_to_parent_directory(directory: Path):
    """Duplicate index.html in the child directories to the given directory.

    This makes accessing /route and /route/ work in production.

    Args:
        directory: The directory to duplicate index.html to.
    """
    for child in directory.iterdir():
        if child.is_dir():
            # If the child directory has an index.html, copy it to the parent directory.
            index_html = child / "index.html"
            if index_html.exists():
                target = directory / (child.name + ".html")
                if not target.exists():
                    logger.debug(f"Copying {index_html} to {target}")
                    path_ops.cp(index_html, target)
                else:
                    logger.debug(f"Skipping {index_html}, already exists at {target}")
            # Recursively call this function for the child directory.
            _duplicate_index_html_to_parent_directory(child)


def _compress_static_output(directory: Path, formats: tuple[str, ...]) -> None:
    """Run the shared frontend compressor against the final static output tree.

    Args:
        directory: The static output directory.
        formats: The configured frontend compression formats.

    Raises:
        SystemExit: If no JavaScript runtime is available or compression fails.
    """
    if not formats:
        return

    web_dir = prerequisites.get_web_dir().resolve()
    runtime = path_ops.get_node_path() or path_ops.get_bun_path()
    if runtime is None:
        logger.error("Node.js or Bun is required to compress the exported frontend.")
        raise SystemExit(1)

    result = processes.new_process(
        [
            runtime,
            web_dir / "compress-static.js",
            directory.resolve(),
            *formats,
        ],
        cwd=web_dir,
        shell=constants.IS_WINDOWS,
        run=True,
    )
    if result.returncode != 0:
        logger.error(
            "Failed to compress the exported frontend. Please run with --loglevel debug for more information."
        )
        raise SystemExit(1)


def _merge_static_output(source: Path, destination: Path) -> None:
    """Move assets into a route tree without overwriting prerendered pages.

    Args:
        source: An asset file or directory emitted outside the frontend prefix.
        destination: Its location in the final static output.
    """
    if source.is_dir() and destination.is_dir():
        for child in source.iterdir():
            _merge_static_output(child, destination / child.name)
        source.rmdir()
    elif destination.exists():
        # In particular, the root SPA shell must not replace the rendered index.
        path_ops.rm(source)
    else:
        source.rename(destination)


def build():
    """Build the app for deployment.

    Raises:
        SystemExit: If the build process fails.
    """
    wdir = prerequisites.get_web_dir()
    command = [
        *js_runtimes.get_js_package_executor(raise_on_none=True)[0],
        "run",
        "export",
    ]
    with build_cache.frontend_build_cache(wdir, command) as cache:
        if cache is None or not cache.restore():
            _build_frontend(wdir, command)
            if cache is not None:
                cache.capture()
        _postprocess_frontend(wdir)
        if cache is not None:
            cache.commit()


def _build_frontend(wdir: Path, command: list[str]) -> None:
    """Run a fresh production JavaScript build.

    Args:
        wdir: Frontend working directory.
        command: Package manager export command.

    Raises:
        SystemExit: The frontend build failed.
    """
    # Clean the static directory if it exists.
    path_ops.rm(str(wdir / constants.Dirs.BUILD_DIR))

    checkpoints = [
        "building client environment for production...",
        "modules transformed",
        "building ssr environment for production...",
        "built in",
    ]

    # Start the subprocess with the progress bar.
    process = processes.new_process(
        command,
        cwd=wdir,
        shell=constants.IS_WINDOWS,
        env=frontend_env(os.environ),
    )
    processes.show_progress("Creating Production Build", process, checkpoints)
    process.wait()
    if process.returncode != 0:
        logger.error(
            "Failed to build the frontend. Please run with --loglevel debug for more information.",
        )
        raise SystemExit(1)


def _postprocess_frontend(wdir: Path) -> None:
    """Apply build hooks and serving transformations to pristine frontend output.

    Args:
        wdir: Frontend working directory.
    """
    config = get_config()
    static_dir = wdir / constants.Dirs.STATIC

    _duplicate_index_html_to_parent_directory(static_dir)

    for plugin in config.plugins:
        plugin.post_build(static_dir=static_dir)

    spa_fallback = static_dir / constants.ReactRouter.SPA_FALLBACK
    if not spa_fallback.exists():
        spa_fallback = static_dir / "index.html"

    if spa_fallback.exists():
        path_ops.cp(spa_fallback, static_dir / "404.html")

    if frontend_path := config.frontend_path.strip("/"):
        # Create a subdirectory that matches the configured frontend_path.
        frontend_path = PurePosixPath(frontend_path)
        first_part = frontend_path.parts[0]
        prefix_dir = static_dir / frontend_path
        # Prerendering emits this directory; with prerendering off nothing does.
        path_ops.mkdir(prefix_dir)
        for child in list(static_dir.iterdir()):
            if child.is_dir() and child.name == first_part:
                continue
            _merge_static_output(child, prefix_dir / child.name)

    _compress_static_output(
        static_dir,
        tuple(config.frontend_compression_formats),
    )


def setup_frontend(
    root: Path,
):
    """Set up the frontend to run the app.

    Args:
        root: The root path of the project.
    """
    # Set the environment variables in client (env.json).
    set_env_json()

    # update the last reflex run time.
    prerequisites.set_last_reflex_run_time()


def setup_frontend_prod(
    root: Path,
):
    """Set up the frontend for prod mode.

    Args:
        root: The root path of the project.
    """
    setup_frontend(root)
    build()


def _looks_like_venv_directory(directory_to_check: str | Path) -> bool:
    directory_to_check = Path(directory_to_check)
    return (directory_to_check / "pyvenv.cfg").exists()
