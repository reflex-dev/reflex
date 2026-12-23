"""Namespace for experimental features."""

import logging
from types import SimpleNamespace
from typing import Any

from reflex_base.components.memo import memo as _memo
from reflex_base.vars.hybrid_property import hybrid_property as hybrid_property
from reflex_components_code.shiki_code_block import code_block as code_block

from reflex.compiler.dependencies import compile_dependencies
from reflex.compiler.page_cache import mark_volatile
from reflex.utils.misc import run_in_thread

from . import hooks as hooks
from .client_state import ClientStateVar as ClientStateVar
from .client_state import client_state as _legacy_client_state

logger = logging.getLogger(__name__)


class ExperimentalNamespace(SimpleNamespace):
    """Namespace for experimental features."""

    def __getattribute__(self, item: str):
        """Get attribute from the namespace.

        Args:
            item: attribute name.

        Returns:
            The attribute.
        """
        logger.warning(
            "`rx._x` contains experimental features and might be removed at any time in the future.",
            extra={"dedupe": True},
        )
        return super().__getattribute__(item)

    @property
    def run_in_thread(self):
        """Temporary property returning the run_in_thread helper function.

        Remove this property when run_in_thread is fully promoted.

        Returns:
            The run_in_thread helper function.
        """
        self.register_component_warning("run_in_thread")
        return run_in_thread

    @property
    def memo(self) -> Any:
        """Deprecated alias for :func:`rx.memo`.

        Returns:
            The promoted memo decorator from ``reflex_base.components.memo``.
        """
        self.register_component_warning("memo")
        return _memo

    @staticmethod
    def register_component_warning(component_name: str):
        """Add component to emitted warnings and throw a warning if it
        doesn't exist.

        Args:
            component_name: name of the component.
        """
        logger.warning(
            f"`rx._x.{component_name}` was promoted to `rx.{component_name}`.",
            extra={"dedupe": True},
        )


_x = ExperimentalNamespace(
    compile_dependencies=compile_dependencies,
    mark_volatile=mark_volatile,
    client_state=_legacy_client_state,
    hooks=hooks,
    code_block=code_block,
    hybrid_property=hybrid_property,
)
