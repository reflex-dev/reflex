"""Write or check the agent docs of rx.ui, which ship in reflex-components-ui.

The docs, ``llms.txt`` and a page per component under
``packages/reflex-components-ui/src/reflex_components_ui/docs``, are rendered
from the components and from the rx.ui pages of ``docs/library``, whose demos
are their examples.

Run ``uv run python scripts/ui_agent_docs.py`` after changing a component or
an rx.ui page, or pass ``--check`` to fail when the docs are stale.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from reflex_components_ui import _agent_docs

LIBRARY_DIR = Path(__file__).resolve().parent.parent / "docs" / "library"


def main(argv: Sequence[str] | None = None) -> int:
    """Write the agent docs, or check them.

    Args:
        argv: The arguments, those of the process when left out.

    Returns:
        The exit status: 1 with --check when the docs are stale, else 0.
    """
    parser = argparse.ArgumentParser(
        description="Write or check the agent docs of rx.ui."
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing, and fail when stale"
    )
    options = parser.parse_args(argv)
    files = _agent_docs.render(LIBRARY_DIR)
    if options.check:
        stale = _agent_docs.stale(files)
        if stale:
            sys.stderr.write(
                "The rx.ui agent docs are stale:\n"
                + "".join(f"  {path}\n" for path in stale)
                + "Run `uv run python scripts/ui_agent_docs.py`.\n"
            )
            return 1
        return 0
    _agent_docs.write(files)
    sys.stdout.write(
        f"Wrote {len(files)} file{'s' * (len(files) != 1)} in {_agent_docs.DOCS_DIR}.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
