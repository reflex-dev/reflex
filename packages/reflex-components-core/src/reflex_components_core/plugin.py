"""Plugins for the core components."""

from __future__ import annotations

import dataclasses

from reflex_base.plugins.base import Plugin


@dataclasses.dataclass(kw_only=True, frozen=True)
class UploadPlugin(Plugin):
    """Decides whether the backend serves the file upload endpoint, ``/_upload``.

    Without this plugin, the backend serves the endpoint when the app uses
    ``rx.upload``, ``rx.get_upload_dir`` or ``rx.get_upload_url``. Listed in
    ``plugins``, it serves the endpoint whether or not the app does, for an app
    that sends ``rx.upload_files`` from a component of its own. Listed in
    ``disable_plugins``, it never serves the endpoint, and compiling an app that
    uses uploads raises a ``ConfigError``.
    """
