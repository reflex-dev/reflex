"""Plugins for the core components."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import TYPE_CHECKING

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.plugins.base import Plugin, get_plugin
from starlette.staticfiles import StaticFiles

from reflex_components_core.core._upload import UploadedFilesHeadersMiddleware, upload
from reflex_components_core.core.upload import Upload, get_upload_dir

if TYPE_CHECKING:
    from reflex_base.plugins.base import PostCompileContext, PostEvaluateContext
    from typing_extensions import Unpack


def _upload_is_used_marker() -> Path:
    """The marker recording that the last evaluation of every page used uploads.

    Returns:
        The marker's path in the backend directory.
    """
    return (
        environment.REFLEX_WEB_WORKDIR.get()
        / constants.Dirs.BACKEND
        / constants.Dirs.UPLOAD_IS_USED
    )


def upload_plugin_disabled() -> bool:
    """Whether the config lists ``UploadPlugin`` in ``disable_plugins``.

    Returns:
        True when the app never serves the upload endpoint.
    """
    return UploadPlugin in get_config().disable_plugins


@dataclasses.dataclass(kw_only=True, frozen=True)
class UploadPlugin(Plugin):
    """Serves the file upload endpoint, ``/_upload``.

    The endpoint receives the files ``rx.upload_files`` sends and serves the
    files saved in ``rx.get_upload_dir()``. Listed in ``plugins``, the plugin
    always serves it, for an app that sends ``rx.upload_files`` from a component
    of its own. An app that lists it in neither ``plugins`` nor
    ``disable_plugins`` gets an implicit one, which serves the endpoint when the
    app uses ``rx.upload``, ``rx.get_upload_dir`` or ``rx.get_upload_url``.
    Listed in ``disable_plugins``, nothing serves the endpoint, and ``rx.upload``
    and ``rx.get_upload_url`` raise a ``ConfigError``.
    """

    _explicit: bool = dataclasses.field(default=True, repr=False)

    @classmethod
    def create_implicit(cls) -> UploadPlugin | None:
        """The plugin for an app that neither configures nor disables one.

        Returns:
            An implicit plugin, or None when the config lists the plugin in
            ``plugins`` or ``disable_plugins``.
        """
        if upload_plugin_disabled() or get_plugin(cls) is not None:
            return None
        return cls(_explicit=False)

    def post_evaluate(self, **context: Unpack[PostEvaluateContext]) -> None:
        """Record whether the app uses uploads, for a backend that skips stateless pages.

        A later start that evaluates only the pages defining state cannot see an
        ``rx.upload`` on the others, so ``post_compile`` then goes by this
        marker, which an evaluation that no longer finds uploads removes.

        Args:
            context: The context for the plugin.
        """
        marker = _upload_is_used_marker()
        if Upload.is_used:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
        else:
            marker.unlink(missing_ok=True)

    def post_compile(self, **context: Unpack[PostCompileContext]) -> None:
        """Add the upload route, and the mount serving uploaded files, to the backend.

        Args:
            context: The context for the plugin.
        """
        app = context["app"]
        if app._api is None or upload_plugin_disabled():
            return
        if not (self._explicit or Upload.is_used or _upload_is_used_marker().exists()):
            return
        upload_path = get_config().prepend_backend_path(str(constants.Endpoint.UPLOAD))
        app._api.add_route(upload_path, upload(app), methods=["POST"])
        app._api.mount(
            upload_path,
            UploadedFilesHeadersMiddleware(StaticFiles(directory=get_upload_dir())),
            name="uploaded_files",
        )
