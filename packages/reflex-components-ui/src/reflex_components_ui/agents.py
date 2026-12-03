"""Set up a Reflex project for a coding agent that builds with rx.ui.

``python -m reflex_components_ui.agents install-skill`` copies the rx-ui
skill into ``.claude/skills/rx-ui`` of the project (the directory with
``rxconfig.py``), or into the directory ``--dest`` names.
``python -m reflex_components_ui.agents docs`` prints where the agent docs of
the installed version are.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from collections.abc import Sequence
from pathlib import Path

# The skill, as the package ships it.
SKILL_DIR = Path(__file__).parent / "skills" / "rx-ui"

# Where the skill goes in a project when no directory is given.
DEFAULT_SKILL_DEST = Path(".claude") / "skills" / "rx-ui"

# Where the agent docs are, in the package.
DOCS_DIR = Path(__file__).parent / "docs"


class InstallError(Exception):
    """The skill could not be installed where it was asked for."""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Installed:
    """What installing the skill changed.

    Attributes:
        dest: The directory of the skill.
        added: The files written where there were none.
        overwritten: The files replaced because they differed.
        removed: The files deleted because the skill does not ship them.
    """

    dest: Path
    added: tuple[str, ...]
    overwritten: tuple[str, ...]
    removed: tuple[str, ...]


def project_root(start: Path) -> Path:
    """Find the Reflex project a directory is in.

    Args:
        start: The directory to look from, such as the current one.

    Returns:
        The nearest directory, ``start`` or above it, that holds
        ``rxconfig.py``.

    Raises:
        InstallError: If there is none.
    """
    for directory in (start, *start.parents):
        if (directory / "rxconfig.py").is_file():
            return directory
    msg = (
        f"No rxconfig.py in {start} or above it. Run this in a Reflex "
        "project, or give the directory of the skill with --dest."
    )
    raise InstallError(msg)


def _files(directory: Path) -> dict[str, bytes]:
    """Read every file under a directory.

    Args:
        directory: The directory.

    Returns:
        The content of each file, by its path under the directory.
    """
    if not directory.is_dir():
        return {}
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def install_skill(dest: Path, force: bool = False) -> Installed:
    """Copy the rx-ui skill into a directory.

    A file already there with the same content is left alone. Without
    ``force``, a file that differs stops the install before anything is
    written; with it, such files are overwritten and files the skill does not
    ship are removed.

    Args:
        dest: The directory of the skill, such as ``.claude/skills/rx-ui``.
        force: Replace the files that differ and remove the others.

    Returns:
        What changed.

    Raises:
        InstallError: If a file differs from the skill's, without ``force``.
    """
    shipped = _files(SKILL_DIR)
    present = _files(dest)
    differ = tuple(
        path
        for path, content in shipped.items()
        if present.get(path, content) != content
    )
    if differ and not force:
        msg = (
            f"{dest} has a different rx-ui skill ({', '.join(differ)}). "
            "Pass --force to replace it."
        )
        raise InstallError(msg)
    added = tuple(path for path in shipped if path not in present)
    removed = tuple(path for path in present if path not in shipped) if force else ()
    for path in (*added, *differ):
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shipped[path])
    for path in removed:
        (dest / path).unlink()
    return Installed(dest=dest, added=added, overwritten=differ, removed=removed)


def _report(installed: Installed, shown: str) -> str:
    """Say what installing the skill changed.

    Args:
        installed: What changed.
        shown: The directory of the skill, as the report names it.

    Returns:
        The report, one line per file changed.
    """
    if not (installed.added or installed.overwritten or installed.removed):
        return f"The rx-ui skill in {shown} is up to date: nothing changed.\n"
    lines = [f"Installed the rx-ui skill in {shown}:"]
    lines += [f"  added {path}" for path in installed.added]
    lines += [f"  overwrote {path}" for path in installed.overwritten]
    lines += [f"  removed {path}" for path in installed.removed]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run a command from the command line.

    Args:
        argv: The arguments, those of the process when left out.

    Returns:
        The exit status: 1 when the skill cannot be installed, else 0.
    """
    parser = argparse.ArgumentParser(
        prog="python -m reflex_components_ui.agents",
        description="Set up a Reflex project for a coding agent that builds with rx.ui.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser(
        "install-skill",
        help="copy the rx-ui skill into the project, for an agent to follow",
    )
    install.add_argument(
        "--dest",
        type=Path,
        help=(
            "the directory of the skill, a relative one under the project "
            f"(default: {DEFAULT_SKILL_DEST.as_posix()})"
        ),
    )
    install.add_argument(
        "--force",
        action="store_true",
        help="overwrite the files that differ and remove the skill's old files",
    )
    commands.add_parser(
        "docs", help="print the directory of the agent docs: llms.txt is the index"
    )
    options = parser.parse_args(argv)
    if options.command == "docs":
        sys.stdout.write(f"{DOCS_DIR}\n")
        return 0
    cwd = Path.cwd()
    try:
        dest = options.dest
        if dest is None or not dest.is_absolute():
            dest = project_root(cwd) / (DEFAULT_SKILL_DEST if dest is None else dest)
        installed = install_skill(dest, options.force)
    except InstallError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    shown = dest.relative_to(cwd).as_posix() if dest.is_relative_to(cwd) else str(dest)
    sys.stdout.write(_report(installed, shown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
