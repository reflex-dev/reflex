"""Inferred types of the stub Reflex writes for a JavaScript module, part of the public contract.

``jsdoc.pyi`` is the stub of ``jsdoc.js`` in the reflex-frontend signature
fixtures, as Reflex renders it; ``test_stubs.py`` fails when they drift.
"""

# pyright: reportUnnecessaryTypeIgnoreComment=true, reportMissingModuleSource=false

from typing import TYPE_CHECKING, assert_type

from reflex_base.event import EventHandler, EventSpec

import reflex as rx

if TYPE_CHECKING:
    from tests.type_checking import jsdoc
    from tests.type_checking.jsdoc import __celebrate as Celebrate
else:
    jsdoc = rx.js.module("jsdoc.js")

celebrate = jsdoc.celebrate
anything = jsdoc.anything

# A typed call returns the event spec that the event trigger runs.
assert_type(celebrate(3, "results"), EventSpec)
assert_type(celebrate(3, "results", True), EventSpec)

# An event action keeps the export's own handler type, so the call stays typed.
assert_type(celebrate.debounce(300), Celebrate)
assert_type(celebrate.debounce(300).stop_propagation, Celebrate)
assert_type(celebrate.debounce(300)(3, "results"), EventSpec)

# An export TypeScript has no signature for is a plain event handler.
assert_type(anything.debounce(300), EventHandler)
assert_type(anything(1, "two", None), EventSpec)

# A wrong argument type is an error.
celebrate("lots", "results")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
celebrate.debounce(300)(3, 4)  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
