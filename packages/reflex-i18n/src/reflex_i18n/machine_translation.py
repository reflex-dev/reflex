"""Machine translation behind a pluggable provider.

An app configures one provider as ``I18nPlugin(machine_translation=...)``, and
``reflex i18n translate`` drafts the catalogs' missing translations with it.
"""

from __future__ import annotations

import dataclasses
import re
from collections import Counter
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

# The runtime's {name} placeholders and gettext's %(name)s ones.
_PLACEHOLDER_RE = re.compile(r"\{\w+\}|%\(\w+\)[a-z]")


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


def keeps_placeholders(text: str, translation: str) -> bool:
    """Whether a translation has exactly the placeholders of its text.

    A machine translation may translate or drop a ``{name}``, which the runtime
    would then not interpolate.

    Args:
        text: The source text.
        translation: Its translation.

    Returns:
        True if both hold the same placeholders, as often each.
    """
    return Counter(_PLACEHOLDER_RE.findall(text)) == Counter(
        _PLACEHOLDER_RE.findall(translation)
    )


__all__ = [
    "MachineTranslationError",
    "MachineTranslationProvider",
    "PrefixTranslationProvider",
    "keeps_placeholders",
]
