"""A root of UI SDK that hands its look to its parts, below it at any depth.

Radix Themes hands the props of a root, such as its ``size``, to its parts
through a context. Here the root finds its parts while compiling and gives
them the props they read as private variants of their style tables, such as
``_size``: nothing is looked up in the browser.
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from typing import Any, ClassVar

from reflex_base.vars.base import Var

from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import SDKPart


class HandedPart(SDKPart):
    """A part whose style table reads what its root hands it, as ``_<prop>``."""

    @classmethod
    @functools.cache
    def _private_variants(cls) -> frozenset[str]:
        """Find the private variants the style table reads, its parts' included.

        Returns:
            The names, which start with an underscore.
        """
        _, variants = cls._style_props()  # pyright: ignore[reportAttributeAccessIssue]
        return frozenset(name for name in variants if name.startswith("_"))

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as one outside its root.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the root hands the part, by the name of the prop of the root,
        # and the private variants of its table, left out until it does.
        self._handed: dict[str, Any] = {}
        for name in self._private_variants():
            setattr(self, name, None)
        super()._post_init(*args, **kwargs)

    def _receive(self, handed: dict[str, Any]) -> None:
        """Take the look of the root, and merge the styles that read it.

        Args:
            handed: Each prop of the root, by its name, that it was given.
        """
        read = self._private_variants()
        self._handed = {
            name: value for name, value in handed.items() if f"_{name}" in read
        }
        if not self._handed:
            # Nothing the table reads: the styles merged at creation stand.
            return
        for name, value in self._handed.items():
            setattr(self, f"_{name}", value)
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the part, those its root hands it included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        for value in self._handed.values():
            if isinstance(value, Var):
                yield value


class HandingRoot(SDKPart):
    """A root that hands the props in ``_hands`` to the parts below it."""

    # The props of the root its parts read, as `_<prop>`.
    _hands: ClassVar[tuple[str, ...]] = ("size", "variant")

    def _post_init(self, *args, **kwargs):
        """Initialize the root, and hand its look to its parts.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        handed = {
            name: value
            for name in self._hands
            if (value := getattr(self, name, None)) is not None
        }
        for part in descendants(self, HandedPart, type(self)):
            part._receive(handed)
