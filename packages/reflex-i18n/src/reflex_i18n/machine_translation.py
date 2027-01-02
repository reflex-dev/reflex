"""Machine translation behind a pluggable provider.

An app configures one provider as ``I18nPlugin(machine_translation=...)``, and
``reflex i18n translate`` drafts the catalogs' missing translations with it.
"""

from __future__ import annotations

import dataclasses
import re
import string
from collections import Counter
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

# gettext's %(name)s fields, with their flags, width and precision.
_PERCENT_FIELD_RE = re.compile(
    r"%%|%\([^)]*\)[#0 +-]*(?:\*|\d+)?(?:\.(?:\*|\d+))?[diouxXeEfFgGcrsa]"
)
# The {name} fields the client runtime interpolates.
_BARE_FIELD_RE = re.compile(r"\{\w+\}")


class MachineTranslationError(Exception):
    """A provider failed or refused, e.g. a network error or an exhausted quota."""


@runtime_checkable
class MachineTranslationProvider(Protocol):
    """Translates texts from one language into another, e.g. through an external API."""

    async def translate(
        self, texts: Sequence[str], *, source: str, target: str
    ) -> list[str]:
        """Translate texts from one language into another.

        Args:
            texts: The texts to translate.
            source: The language tag the texts are written in, e.g. ``en``.
            target: The language tag to translate them into, e.g. ``pt-BR``.

        Returns:
            One translation per text, in the same order.

        Raises:
            MachineTranslationError: When the provider fails.
        """
        ...


@dataclasses.dataclass(frozen=True, slots=True)
class PrefixTranslationProvider:
    """A stand-in that prefixes the target language, ``[de] Apple``, for tests and demos."""

    async def translate(
        self, texts: Sequence[str], *, source: str, target: str
    ) -> list[str]:
        """Prefix each text with the target language.

        Args:
            texts: The texts to "translate".
            source: The language tag the texts are written in.
            target: The language tag to prefix.

        Returns:
            The prefixed texts.
        """
        return [f"[{target}] {text}" for text in texts]


def _placeholders(text: str) -> Counter[str]:
    """The placeholders of a text, each with its conversion and format spec.

    Args:
        text: A source text or a translation.

    Returns:
        How often each placeholder occurs.
    """
    fields = Counter(
        field for field in _PERCENT_FIELD_RE.findall(text) if field != "%%"
    )
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError:
        # Not a str.format template, but the client runtime still
        # interpolates its {name} fields.
        fields.update(_BARE_FIELD_RE.findall(text))
        return fields
    for _, name, spec, conversion in parsed:
        if name is not None:
            fields[f"{name}!{conversion or ''}:{spec}"] += 1
    return fields


def keeps_placeholders(text: str, translation: str) -> bool:
    """Whether a translation has exactly the placeholders of its text.

    A machine translation may translate, drop or reformat a ``{name}``, which
    would then not be interpolated, or not as the text formats it.

    Args:
        text: The source text.
        translation: Its translation.

    Returns:
        True if both hold the same placeholders, as often each.
    """
    return _placeholders(text) == _placeholders(translation)


__all__ = [
    "MachineTranslationError",
    "MachineTranslationProvider",
    "PrefixTranslationProvider",
    "keeps_placeholders",
]
