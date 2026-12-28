"""Tests for the integration asset URL helpers."""

from pathlib import Path

import integrations_docs
import pytest
from reflex_base.environment import EnvironmentVariables
from reflex_site_shared import integrations

import reflex as rx


def test_integrations_images_link_into_the_configured_assets_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The integration images link into the assets directory the app ships.

    Args:
        tmp_path: The app root the test runs in.
        monkeypatch: Fixture for configuring the app.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(EnvironmentVariables.REFLEX_BACKEND_ONLY.name, raising=False)
    config = rx.Config(app_name="site", assets_dir=Path("site/assets"))
    monkeypatch.setattr(integrations, "get_config", lambda: config)

    url = integrations._integrations_images_url("logos")

    assert url == "/external/integrations_docs/logos/"
    link = tmp_path / "site/assets/external/integrations_docs/logos"
    assert link.is_symlink()
    assert (
        link.resolve()
        == (Path(integrations_docs.__file__).parent / "images/logos").resolve()
    )
    assert not (tmp_path / "assets").exists()
