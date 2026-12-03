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
        removed: The files under ``references/`` deleted because the skill
            no longer ships them.
        stale: Such files left in place, without ``--force``.
    """

    dest: Path
    added: tuple[str, ...]
    overwritten: tuple[str, ...]
    removed: tuple[str, ...]
    stale: tuple[str, ...]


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
    # Sorted by the posix path, which Windows does not compare case-sensitively.
    files = {
        path.relative_to(directory).as_posix(): path
        for path in directory.rglob("*")
        if path.is_file()
    }
    return {name: files[name].read_bytes() for name in sorted(files)}


def _holds_skill(dest: Path) -> bool:
    """Find whether a directory holds the rx-ui skill.

    Args:
        dest: The directory.

    Returns:
        Whether its ``SKILL.md`` names the skill ``rx-ui`` in its front matter.
    """
    skill = dest / "SKILL.md"
    if not skill.is_file():
        return False
    front, _, _ = (
        skill.read_text(encoding="utf-8").removeprefix("---\n").partition("\n---\n")
    )
    return "name: rx-ui" in front.splitlines()


def _check_dest(dest: Path) -> None:
    """Make sure the skill can be written to a directory without harming it.

    Args:
        dest: The directory of the skill.

    Raises:
        InstallError: If it is a file, or holds files and no rx-ui skill.
    """
    if dest.exists() and not dest.is_dir():
        msg = f"{dest} is a file. Give --dest the directory of the skill."
        raise InstallError(msg)
    if dest.is_dir() and any(dest.iterdir()) and not _holds_skill(dest):
        msg = (
            f"{dest} holds other files and no rx-ui skill. Give --dest a "
            "directory of its own, such as "
            f"{DEFAULT_SKILL_DEST.as_posix()}."
        )
        raise InstallError(msg)


def install_skill(dest: Path, force: bool = False) -> Installed:
    """Copy the rx-ui skill into a directory.

    The directory must not exist, be empty, or hold the rx-ui skill already. A
    file already there with the same content is left alone. Without
    ``force``, a file that differs stops the install before anything is
    written, and a file under ``references/`` the skill no longer ships is
    reported; with it, the first are overwritten and the second removed.
    Nothing else in the directory is touched.

    Args:
        dest: The directory of the skill, such as ``.claude/skills/rx-ui``.
        force: Replace the files that differ and remove the stale ones.

    Returns:
        What changed, and what is stale.

    Raises:
        InstallError: If the directory is not the skill's, or a file differs
            from the skill's without ``force``.
    """
    _check_dest(dest)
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
    stale = tuple(
        path
        for path in present
        if path.startswith("references/") and path not in shipped
    )
    for path in (*added, *differ):
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shipped[path])
    if force:
        for path in stale:
            (dest / path).unlink()
    return Installed(
        dest=dest,
        added=added,
        overwritten=differ,
        removed=stale if force else (),
        stale=() if force else stale,
    )


def _report(installed: Installed, shown: str) -> str:
    """Say what installing the skill changed.

    Args:
        installed: What changed.
        shown: The directory of the skill, as the report names it.

    Returns:
        The report, one line per file changed.
    """
    if installed.added or installed.overwritten or installed.removed:
        lines = [f"Installed the rx-ui skill in {shown}:"]
    else:
        lines = [f"The rx-ui skill in {shown} is up to date: nothing changed."]
    lines += [f"  added {path}" for path in installed.added]
    lines += [f"  overwrote {path}" for path in installed.overwritten]
    lines += [f"  removed {path}" for path in installed.removed]
    lines += [
        f"  stale {path}: the skill no longer ships it, --force removes it"
        for path in installed.stale
    ]
    return "\n".join(lines) + "\n"


def resolve_dest(dest: Path | None, cwd: Path) -> Path:
    """Find the directory to install the skill in.

    Args:
        dest: The directory given with ``--dest``, if any. A relative one is
            under the project, the directory with ``rxconfig.py``.
        cwd: The directory the command runs in.

    Returns:
        The directory.

    Raises:
        InstallError: If a relative directory is outside the project, or
            there is no project to put it under.
    """
    if dest is not None and dest.is_absolute():
        return dest
    root = project_root(cwd).resolve()
    resolved = (root / (DEFAULT_SKILL_DEST if dest is None else dest)).resolve()
    if not resolved.is_relative_to(root):
        msg = (
            f"{dest} is outside the project ({root}). Give an absolute --dest "
            "to install the skill there."
        )
        raise InstallError(msg)
    return resolved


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
        help=(
            "overwrite the files that differ and remove those under references/ "
            "the skill no longer ships"
        ),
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
        dest = resolve_dest(options.dest, cwd)
        installed = install_skill(dest, options.force)
    except InstallError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    shown = dest.relative_to(cwd).as_posix() if dest.is_relative_to(cwd) else str(dest)
    sys.stdout.write(_report(installed, shown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
