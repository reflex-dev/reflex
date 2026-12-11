"""The name a module binds an export of another module to, as a test expects it."""

import hashlib


def bound(specifier: str, tag: str) -> str:
    """Name an export as the module importing it binds it.

    Args:
        specifier: What the exporting module is imported by, without the
            version a page installs.
        tag: The name it is exported under.

    Returns:
        The name, followed by the first 8 hex digits of the specifier's SHA-256.
    """
    return f"{tag}_{hashlib.sha256(specifier.encode()).hexdigest()[:8]}"
