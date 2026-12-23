"""Execute behavioral regressions against the actual frontend runtime."""

import shutil
import signal
import subprocess
from pathlib import Path

import pytest
from reflex_base.constants import Templates


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
@pytest.mark.parametrize(
    "script",
    [
        "client_event_queue.mjs",
        "client_session.mjs",
        "client_state_updates.mjs",
        "client_upload.mjs",
        "client_upload_session.mjs",
        "state_string_helpers.mjs",
    ],
)
def test_client_runtime(script: str) -> None:
    """Verify queue processing, incoming state and upload updates, and string helpers.

    Args:
        script: Runtime regression script to execute.
    """
    tests = Path(__file__).parent
    source = Templates.Dirs.WEB_TEMPLATE / "utils" / "state.js"
    result = subprocess.run(
        [
            "node",
            "--experimental-vm-modules",
            str(tests / script),
            str(source),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    # A crashed node prints nothing, so name the signal that killed it.
    crash = (
        f"node died with {signal.Signals(-result.returncode).name}\n"
        if result.returncode < 0
        else ""
    )
    assert result.returncode == 0, crash + result.stdout + result.stderr
