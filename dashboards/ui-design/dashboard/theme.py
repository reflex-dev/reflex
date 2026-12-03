"""The Ledger identity, as rx.ui design tokens and shared styles."""

from reflex_components_ui.style import StyleProps, unchecked


def ld(light: str, dark: str) -> str:
    """Pair a light and a dark value into one color that follows the color mode.

    Args:
        light: The color in light mode.
        dark: The color in dark mode.

    Returns:
        A light-dark() CSS color.
    """
    return f"light-dark({light}, {dark})"


ACCENT = "#D9480F"
PAPER = ld("#F5F1E8", "#14161A")
PANEL = ld("#FBF9F3", "#181A1F")
LINE = ld("#D9D2C3", "#2A2D33")
INK = ld("#1B1B1B", "#ECE8DF")
MUTED = ld("#6B6457", "#9C988E")

# The twelve steps of the neutral scale: warm paper in light mode, ink in dark.
_GRAY = [
    ("#F5F1E8", "#14161A"),
    ("#F0EBE1", "#181A1F"),
    ("#EAE4D8", "#1E2126"),
    ("#E3DCCE", "#23262C"),
    ("#DED6C7", "#272A30"),
    ("#D9D2C3", "#2A2D33"),
    ("#C9C0AE", "#464A53"),
    ("#B0A692", "#4A4E56"),
    ("#8D8574", "#6A6E77"),
    ("#80786A", "#787C85"),
    ("#6B6457", "#9C988E"),
    ("#1B1B1B", "#ECE8DF"),
]

# Signal orange, with step 9 at the brand value in both modes.
_ACCENT = [
    ("#FEFAF6", "#1B1411"),
    ("#FCF1E9", "#231813"),
    ("#FAE2D4", "#3A1C10"),
    ("#F6D0BC", "#4B210E"),
    ("#F1BCA2", "#5B2812"),
    ("#E9A385", "#6C311A"),
    ("#DF8562", "#874023"),
    ("#D5663B", "#AD512B"),
    (ACCENT, ACCENT),
    ("#C23E0B", "#E65A21"),
    ("#B03A0C", "#FF8D5E"),
    ("#4A1D0A", "#FFD9C6"),
]


def _scale(name: str, steps: list[tuple[str, str]]) -> dict[str, str]:
    """Name every step of a scale, solid and alpha, as custom properties.

    The alpha steps take the solid colors: every surface is opaque paper or ink,
    so a translucent step and its solid twin look the same.

    Args:
        name: The scale, such as "gray".
        steps: The twelve (light, dark) colors.

    Returns:
        The custom properties.
    """
    props = {}
    for index, (light, dark) in enumerate(steps, start=1):
        props[f"--{name}-{index}"] = ld(light, dark)
        props[f"--{name}-a{index}"] = ld(light, dark)
    return props


TOKENS = unchecked({
    **_scale("gray", _GRAY),
    **_scale("accent", _ACCENT),
    **_scale("focus", _ACCENT),
    "--accent-contrast": "#FFFFFF",
    "--accent-surface": ld("#FCF1E9", "#231813"),
    "--accent-indicator": ACCENT,
    "--accent-track": ACCENT,
    "--color-background": PAPER,
    "--color-panel-solid": PANEL,
    "--color-panel-translucent": PANEL,
    "--color-surface": PANEL,
    "--color-overlay": ld("rgba(27,27,27,0.35)", "rgba(0,0,0,0.6)"),
    **{f"--radius-{step}": "2px" for step in range(1, 7)},
    "--radius-thumb": "2px",
    # "none" would invalidate the shadows the components compose with a ring.
    **{f"--shadow-{step}": "0 0 0 0 transparent" for step in range(1, 7)},
    "--default-font-family": "'Inter', system-ui, sans-serif",
    "--heading-font-family": "'Fraunces', Georgia, serif",
    "--line": LINE,
    "--ink": INK,
    "--muted": MUTED,
})

FONTS = (
    "https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400..700"
    "&family=Inter:wght@400..700&display=swap"
)

# Small uppercase labels: form labels, table headers, sidebar sections.
EYEBROW: StyleProps = {
    "font_size": "11px",
    "font_weight": "600",
    "letter_spacing": "0.08em",
    "text_transform": "uppercase",
    "color": "var(--muted)",
}

HAIRLINE = "1px solid var(--line)"

# Flat surfaces: a hairline border in place of the ring or shadow of each popup.
FLAT: StyleProps = {"box_shadow": "none", "border": HAIRLINE, "border_radius": "2px"}

SLOTS: dict[str, StyleProps] = {
    "card": {**FLAT, "background_color": "var(--color-panel-solid)"},
    "dialog-content": FLAT,
    "alert-dialog-content": FLAT,
    "menu-content": FLAT,
    "select-content": FLAT,
    "drawer-content": {"box_shadow": "none", "border_right": HAIRLINE},
    "toast": FLAT,
    "segmented-control": {
        "background_image": "none",
        "background_color": "var(--color-panel-solid)",
        "box_shadow": "none",
        "border": HAIRLINE,
    },
    "segmented-control-indicator": {
        "_before": {
            "background_color": "var(--accent-9)",
            "box_shadow": "none",
            "inset": "0",
        }
    },
    "segmented-control-item": {
        "color": {
            "default": "var(--gray-11)",
            ":has(> :checked)": "var(--accent-contrast)",
        }
    },
}

STATUS_COLORS = {
    "Paid": (ld("#2F6B3F", "#86C596"), ld("#A9CCB1", "#2F5A3A")),
    "Pending": (ld("#8A5A00", "#E2B357"), ld("#E2C98C", "#5C4515")),
    "Refunded": (ld("#4A5563", "#A7B0BD"), ld("#BAC2CD", "#3A414C")),
    "Failed": (ld("#A3271F", "#F08A80"), ld("#E6AAA3", "#5E2620")),
}

KPI_VALUE: StyleProps = {
    "font_family": "var(--heading-font-family)",
    "font_size": "30px",
    "font_weight": "500",
    "line_height": "1.1",
    "font_variant_numeric": "tabular-nums",
    "letter_spacing": "-0.01em",
    "color": "var(--ink)",
}
