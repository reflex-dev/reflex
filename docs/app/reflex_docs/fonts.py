"""Preload the web fonts, so text has its final shape at the first paint."""

import reflex as rx
from reflex.utils.imports import ImportVar
from reflex.vars import VarData

# The Latin files that docs-theme.css loads, which every page needs above the fold.
_FONTS = {
    "interLatin": "inter/files/inter-latin-opsz-normal.woff2",
    "geistMonoLatin": "geist-mono/files/geist-mono-latin-wght-normal.woff2",
}


def font_preloads() -> list[rx.Component]:
    """Preload each font from the hashed address that the bundler gives it.

    Returns:
        The preload links for the document head.
    """
    return [
        rx.el.link(
            rel="preload",
            type="font/woff2",
            cross_origin="anonymous",
            custom_attrs={"as": "font"},
            href=rx.Var(
                name,
                _var_data=VarData(
                    imports={
                        f"@fontsource-variable/{file}?url": ImportVar(
                            tag=name, is_default=True, install=False
                        )
                    }
                ),
            ),
        )
        for name, file in _FONTS.items()
    ]
