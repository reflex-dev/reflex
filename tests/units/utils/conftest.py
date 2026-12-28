"""Fixtures for the utils tests."""

import sys
from pathlib import Path

import pytest


@pytest.fixture
def dump_env_command(tmp_path: Path) -> list[str]:
    """Provide a command that records the environment its process receives.

    Args:
        tmp_path: Temporary directory for the script and its output.

    Returns:
        A command that writes its environment to ``child-env.json`` in ``tmp_path``.
    """
    script = tmp_path / "dump_env.py"
    script.write_text(
        "import json, os\n"
        "from pathlib import Path\n"
        'Path(__file__).with_name("child-env.json").write_text('
        "json.dumps(dict(os.environ)))\n"
    )
    return [sys.executable, str(script)]
