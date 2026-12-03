"""Set up a project for a coding agent that builds with rx.ui.

``python -m reflex_components_ui.agents install-skill`` copies the rx.ui skill
into ``.claude/skills/rx-ui`` (or the directory ``--dest`` names), and
``python -m reflex_components_ui.agents docs`` prints where the agent docs of
the installed version are. ``generate`` renders those docs again, from a
checkout of the Reflex repository.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

# The skill, as the package ships it.
SKILL_DIR = Path(__file__).parent / "skills" / "rx-ui"

# Where the skill goes in a project when no directory is given.
DEFAULT_SKILL_DEST = Path(".claude") / "skills" / "rx-ui"


def install_skill(dest: Path, force: bool = False) -> list[Path]:
    """Copy the rx.ui skill into a directory.

    Args:
        dest: The directory of the skill, such as ``.claude/skills/rx-ui``.
        force: Replace the files of a skill already there.

    Returns:
        The files written, relative to ``dest``.

    Raises:
        FileExistsError: If a file of the skill is already there, without
            ``force``.
    """
    files = sorted(path.relative_to(SKILL_DIR) for path in SKILL_DIR.rglob("*.md"))
    existing = [path for path in files if (dest / path).exists()]
    if existing and not force:
        msg = (
            f"{dest} already has the rx.ui skill ({existing[0].as_posix()}). "
            "Pass --force to replace it."
        )
        raise FileExistsError(msg)
    for path in files:
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SKILL_DIR / path, target)
    return files


def main(argv: Sequence[str] | None = None) -> int:
    """Run a command from the command line.

    Args:
        argv: The arguments, those of the process when left out.

    Returns:
        The exit status: 1 when the skill is already installed without
        --force, or when ``generate --check`` finds stale docs, else 0.
    """
    parser = argparse.ArgumentParser(
        prog="python -m reflex_components_ui.agents",
        description="Set up a project for a coding agent that builds with rx.ui.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser(
        "install-skill",
        help="copy the rx.ui skill into the project, for an agent to follow",
    )
    install.add_argument(
        "--dest",
        type=Path,
        default=DEFAULT_SKILL_DEST,
        help=f"the directory of the skill (default: {DEFAULT_SKILL_DEST.as_posix()})",
    )
    install.add_argument(
        "--force", action="store_true", help="replace a skill already there"
    )
    commands.add_parser(
        "docs", help="print the directory of the agent docs: llms.txt is the index"
    )
    generate = commands.add_parser(
        "generate",
        help="render the agent docs from the components (in a Reflex checkout)",
    )
    generate.add_argument(
        "--library",
        type=Path,
        default=Path("docs") / "library",
        help="the docs/library directory the examples come from",
    )
    generate.add_argument(
        "--check",
        action="store_true",
        help="write nothing, and fail when the docs are stale",
    )
    options = parser.parse_args(argv)
    if options.command == "install-skill":
        try:
            files = install_skill(options.dest, options.force)
        except FileExistsError as error:
            sys.stderr.write(f"{error}\n")
            return 1
        sys.stdout.write(
            f"Installed the rx.ui skill in {options.dest.as_posix()}: "
            f"{len(files)} file{'s' * (len(files) != 1)}.\n"
        )
        return 0
    from reflex_components_ui import agent_docs

    if options.command == "docs":
        sys.stdout.write(f"{agent_docs.DOCS_DIR}\n")
        return 0
    files = agent_docs.render(options.library)
    if options.check:
        stale = agent_docs.stale(files)
        if stale:
            sys.stderr.write(
                "The rx.ui agent docs are stale:\n"
                + "".join(f"  {path}\n" for path in stale)
                + "Run `uv run python -m reflex_components_ui.agents generate`.\n"
            )
            return 1
        return 0
    agent_docs.write(files)
    sys.stdout.write(
        f"Wrote {len(files)} file{'s' * (len(files) != 1)} in {agent_docs.DOCS_DIR}.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
