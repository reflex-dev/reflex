"""The rx.ui components in a real app, in dev and prod.

One app is shared by every test of the components: add a page or an element to
``UIComponentsApp`` rather than a new app. It is built twice, on its own and
beside Radix Themes: the stylesheet of Radix Themes is unlayered and defines
every color scale on the root element, so only the app without it shows what
the rx.ui stylesheet does alone.
"""

import functools
import hashlib
import json
import re
import shutil
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, Route, expect
from reflex_components_ui import _radix_tokens
from reflex_components_ui.constants import JS_SRC

from reflex.testing import AppHarness, AppHarnessProd, chdir
from reflex.utils import build

# What the box sets on its own, then the `style` and `class_name` of each box
# of the index page: its padding shows which stylesheet won.
BOX_STYLES = {
    # The box against the browser's defaults.
    "plain": {"display": "block", "box-sizing": "border-box", "padding": "0px"},
    # A `style` beats the resets of Reflex and Tailwind, which zero the padding.
    "styled": {"display": "block", "box-sizing": "border-box", "padding": "4px"},
    # A Tailwind utility beats the `style` of the box.
    "utility": {"display": "block", "box-sizing": "border-box", "padding": "32px"},
    # An unlayered stylesheet beats both.
    "unlayered": {"display": "block", "box-sizing": "border-box", "padding": "2px"},
}

# A style of the literal page as it is compiled, and what the caching test
# changes it to.
LITERAL_STYLE = '"paddingTop": "6px"'
CHANGED_STYLE = '"paddingTop": "7px"'

# The image of the broken avatar on the actions page, which no app serves.
MISSING_IMAGE = "/missing.png"

# The elements of the styled page below the first breakpoint, before any event.
STYLED = {
    # A width bound to state.
    "var": {"width": "100px"},
    "hover": {"color": "rgb(0, 0, 0)"},
    "responsive": {"margin-top": "2px"},
    # A variant bound to state: the base, and what its value changes.
    "tone": {
        "color": "rgb(0, 0, 255)",
        "background-color": "rgb(0, 128, 0)",
        "padding": "1px",
    },
    # The same variant with a value known at compile time.
    "loud": {
        "color": "rgb(255, 255, 255)",
        "background-color": "rgb(255, 0, 0)",
        "padding": "1px",
    },
}

# What differs from STYLED at and above the first breakpoint.
STYLED_WIDE = {**STYLED, "responsive": {"margin-top": "6px"}}

# What differs from STYLED once the state has changed.
STYLED_CHANGED = {
    **STYLED,
    "var": {"width": "200px"},
    "tone": {
        "color": "rgb(255, 255, 255)",
        "background-color": "rgb(255, 0, 0)",
        "padding": "1px",
    },
}

# The declarations of the styled page: one for each distinct style, with the
# constant that holds its class names. The hundred rows share the last.
STYLED_PAGE_DECLARATIONS = [
    (
        'const sx_e5e3dab07a = stylex.create({ s: {"boxSizing": "border-box", '
        '"display": "block", "color": {"default": "rgb(0, 0, 0)", ":hover": '
        '"rgb(255, 0, 0)"}} });'
    ),
    "const sx_e5e3dab07a_c = stylex.props(sx_e5e3dab07a.s).className;",
    (
        'const sx_4c7f040d01 = stylex.create({ s: {"boxSizing": "border-box", '
        '"display": "block", "marginTop": {"default": "2px", "@media screen and '
        '(min-width: 30em)": "6px"}} });'
    ),
    "const sx_4c7f040d01_c = stylex.props(sx_4c7f040d01.s).className;",
    (
        'const sx_9cbecd042a = stylex.create({ s: {"color": "rgb(255, 255, 255)", '
        '"paddingTop": "1px", "paddingRight": "1px", "paddingBottom": "1px", '
        '"paddingLeft": "1px", "backgroundColor": "rgb(255, 0, 0)"} });'
    ),
    "const sx_9cbecd042a_c = stylex.props(sx_9cbecd042a.s).className;",
    (
        'const sx_e9f4c4c063 = stylex.create({ s: {"boxSizing": "border-box", '
        '"display": "block", "paddingTop": "3px", "paddingRight": "3px", '
        '"paddingBottom": "3px", "paddingLeft": "3px", "opacity": {":hover": 0.5}} });'
    ),
    "const sx_e9f4c4c063_c = stylex.props(sx_e9f4c4c063.s).className;",
]

# The one declaration of a flex container rendered as its child, a paragraph
# bound to state: the styles of both, in the module the compiler moves the
# pair into.
WAVE_MEMO_DECLARATIONS = [
    (
        'const sx_d987dc85ff = stylex.create({ s: {"boxSizing": "border-box", '
        '"display": "flex", "justifyContent": "flex-start", "flexDirection": '
        '"column", "marginTop": "0", "marginRight": "0", "marginBottom": "0", '
        '"marginLeft": "0", "lineHeight": "var(--line-height, var(--default-line-'
        'height))", "letterSpacing": "var(--letter-spacing, inherit)", "fontSize": '
        '"var(--font-size-5)", "--line-height": "var(--line-height-5)", "--letter-'
        'spacing": "var(--letter-spacing-5)"} });'
    ),
    "const sx_d987dc85ff_c = stylex.props(sx_d987dc85ff.s).className;",
]

# What the color mode button and switch of the panel page declare in the
# module of the components the compile memoizes.
PANEL_MEMO_DECLARATIONS = [
    (
        'const sx_ae10f35bc3 = stylex.create({ s: {"marginTop": "0", "marginR'
        'ight": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "6'
        'px", "paddingRight": "6px", "paddingBottom": "6px", "paddingLeft": "'
        '6px", "borderTopWidth": "0", "borderRightWidth": "0", "borderBottomW'
        'idth": "0", "borderLeftWidth": "0", "borderTopStyle": "none", "borde'
        'rRightStyle": "none", "borderBottomStyle": "none", "borderLeftStyle"'
        ': "none", "backgroundColor": "transparent", "backgroundImage": "none'
        '", "appearance": "none", "boxSizing": "border-box", "fontSize": "inh'
        'erit", "lineHeight": "inherit", "letterSpacing": "inherit", "fontWei'
        'ght": "normal", "textTransform": "inherit", "textIndent": "initial",'
        ' "textShadow": "inherit", "wordSpacing": "inherit", "cursor": {"defa'
        'ult": "inherit", ":where(button)": "var(--cursor-button)", ":any-lin'
        'k": "var(--cursor-link)", "[data-disabled]": "var(--cursor-disabled)'
        '", ":hover": "pointer"}, "outlineStyle": {"default": "none", "@media'
        " (pointer: coarse)\": {\":active:not(:is([data-state='open'], [data-op"
        'en]), [data-disabled], :focus-visible)": "solid"}, ":focus-visible:n'
        'ot([data-disabled])": "solid"}, "WebkitTapHighlightColor": "transpar'
        'ent", "display": "inline-flex", "alignItems": "center", "justifyCont'
        'ent": "center", "flexShrink": 0, "userSelect": "none", "verticalAlig'
        'n": "top", "fontFamily": "var(--default-font-family)", "fontStyle": '
        '"normal", "textAlign": "center", "--spinner-opacity": {"[data-disabl'
        'ed]": "1"}, "--base-button-classic-active-padding-top": "2px", "--ba'
        'se-button-height": "var(--space-6)", "borderRadius": "max(var(--radi'
        'us-2), var(--radius-full))", "color": "inherit", "filter": {":active'
        ":not(:is([data-state='open'], [data-open]))\": \"var(--rx-if-light, br"
        'ightness(0.92) saturate(1.1)) var(--rx-if-dark, brightness(1.08))", '
        '"[data-disabled]": "none"}, "outlineWidth": {"@media (pointer: coars'
        "e)\": {\":active:not(:is([data-state='open'], [data-open]), [data-disa"
        'bled], :focus-visible)": "0.5em"}, ":focus-visible:not([data-disable'
        'd])": "2px"}, "outlineColor": {"@media (pointer: coarse)": {":active'
        ":not(:is([data-state='open'], [data-open]), [data-disabled], :focus-"
        'visible)": "var(--accent-a4)"}, ":focus-visible:not([data-disabled])'
        '": "var(--focus-8)"}, "outlineOffset": {"@media (pointer: coarse)": '
        "{\":active:not(:is([data-state='open'], [data-open]), [data-disabled]"
        ', :focus-visible)": "0"}, ":focus-visible:not([data-disabled])": "2p'
        'x"}, "height": "var(--base-button-height)", "width": "var(--base-but'
        'ton-height)", "position": "fixed", "bottom": "2rem", "left": "2rem",'
        ' "zIndex": "20"} });'
    ),
    "const sx_ae10f35bc3_c = stylex.props(sx_ae10f35bc3.s).className;",
    'const sx_fd86994bd3 = stylex.create({ s: {"appearance": "none", "marginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "0", "paddingRight": "0", "paddingBottom": "0", "paddingLeft": "0", "borderTopWidth": "0", "borderRightWidth": "0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyle": "none", "borderRightStyle": "none", "borderBottomStyle": "none", "borderLeftStyle": "none", "backgroundColor": {"default": "transparent", "::before": {"default": "var(--gray-a3)", ":active:not(:disabled)": "var(--gray-a4)"}, "::after": {"default": "white", ":disabled": "var(--gray-2)"}}, "backgroundImage": {"default": "none", "::before": {"default": "linear-gradient(to right, var(--accent-track) 40%, transparent 60%)", ":disabled": "none"}}, "boxSizing": "border-box", "color": "inherit", "fontSize": "inherit", "lineHeight": "inherit", "letterSpacing": "inherit", "fontWeight": "normal", "fontStyle": "normal", "textIndent": "initial", "outlineStyle": {"default": "none", "::before": {":focus-visible": "solid"}}, "outlineWidth": {"default": "medium", "::before": {":focus-visible": "2px"}}, "outlineColor": {"default": "currentcolor", "::before": {":focus-visible": "var(--focus-8)"}}, "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}}, "WebkitTapHighlightColor": "transparent", "position": {"default": "relative", "::after": "absolute"}, "display": {"default": "inline-flex", "::before": "block"}, "alignItems": "center", "verticalAlign": "top", "flexShrink": 0, "height": {"default": "var(--line-height, var(--switch-height))", "::before": "var(--switch-height)", "::after": "var(--switch-thumb-size)"}, "--switch-width": "calc(var(--switch-height) * 1.75)", "--switch-thumb-inset": "1px", "--switch-thumb-size": "calc(var(--switch-height) - var(--switch-thumb-inset) * 2)", "--switch-thumb-translate-x": "calc(var(--switch-width) - var(--switch-height))", "cursor": {":disabled": "var(--cursor-disabled)", "::before": {"default": "var(--cursor-switch)", ":disabled": "var(--cursor-disabled)"}}, "mixBlendMode": {":disabled": "var(--rx-if-light, multiply) var(--rx-if-dark, screen)"}, "content": {"::before": "\'\'", "::after": "\'\'"}, "width": {"::before": "var(--switch-width)", "::after": "var(--switch-thumb-size)"}, "borderRadius": {"::before": "var(--switch-border-radius)", "::after": "calc(var(--switch-border-radius) - var(--switch-thumb-inset))"}, "transitionProperty": {"::before": "background-position, background-color, box-shadow, filter", "::after": {"default": "transform, box-shadow", ":disabled": "none"}}, "transitionTimingFunction": {"::before": "linear, ease-in-out, ease-in-out, ease-in-out", "::after": "cubic-bezier(0.45, 0.05, 0.55, 0.95), ease-in-out"}, "transitionDuration": {"::before": {"default": "120ms, 140ms, 140ms, 140ms", ":checked": "160ms, 140ms, 140ms, 140ms", ":active": "30ms"}, "::after": "140ms"}, "backgroundRepeat": {"::before": "no-repeat"}, "backgroundSize": {"::before": "calc(var(--switch-width) * 2 + var(--switch-height)) 100%"}, "backgroundPositionX": {"::before": {"default": "100%", ":checked": "0%"}}, "backgroundPositionY": {"::before": "50%"}, "left": {"::after": "var(--switch-thumb-inset)"}, "transform": {"::after": {":checked": "translateX(var(--switch-thumb-translate-x))"}}, "--switch-height": "calc(var(--space-5) * 5 / 6)", "--switch-border-radius": "max(var(--radius-2), var(--radius-thumb))", "boxShadow": {"::before": {"default": "inset 0 0 0 1px var(--gray-a5)", ":disabled": "inset 0 0 0 1px var(--gray-a3)"}, "::after": {"default": "0 0 1px 1px var(--black-a2), 0 1px 1px var(--black-a1), 0 2px 4px -1px var(--black-a1)", ":checked:not(:disabled)": "0 1px 3px var(--black-a2), 0 2px 4px -1px var(--black-a1), 0 0 0 1px var(--black-a1), 0 0 0 1px var(--accent-a4), -1px 0 1px var(--black-a2)", ":disabled": "0 0 0 1px var(--gray-a2), 0 1px 3px var(--black-a1)"}}, "filter": {"::before": {"default": "none", ":checked:active:not(:disabled)": "var(--rx-if-light, brightness(0.92) saturate(1.1)) var(--rx-if-dark, brightness(1.08))"}}} });',
    "const sx_fd86994bd3_c = stylex.props(sx_fd86994bd3.s).className;",
]

# What the components of the inputs page that the compile memoizes declare
# in its module.
INPUTS_MEMO_DECLARATIONS = [
    (
        'const sx_773c4a78ae = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "flex", "flexDirection": "column", "rowGap": "var(--space-3)'
        '", "columnGap": "var(--space-3)", "width": "calc(var(--space-9) * 4)",'
        ' "maxWidth": "100%", "fontFamily": "var(--default-font-family)"} });'
    ),
    "const sx_773c4a78ae_c = stylex.props(sx_773c4a78ae.s).className;",
    (
        'const sx_832840c55a = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "flex", "flexDirection": "column", "gap": "var(--rx-file-inp'
        'ut-gap)", "fontFamily": "var(--default-font-family)", "fontWeight": "v'
        'ar(--font-weight-regular)", "fontStyle": "normal", "textAlign": "start'
        '", "color": "var(--gray-12)", "fontSize": "var(--rx-file-input-font-si'
        'ze)", "lineHeight": "var(--rx-file-input-line-height)", "letterSpacing'
        '": "var(--rx-file-input-letter-spacing)", "--rx-file-input-font-size":'
        ' "var(--font-size-2)", "--rx-file-input-line-height": "var(--line-heig'
        'ht-2)", "--rx-file-input-letter-spacing": "var(--letter-spacing-2)", "'
        '--rx-file-input-gap": "var(--space-3)", "--rx-file-input-padding": "va'
        'r(--space-5)", "--rx-file-input-radius": "max(var(--radius-4), var(--r'
        'adius-full))", "--rx-file-input-item-height": "var(--space-7)"} });'
    ),
    "const sx_832840c55a_c = stylex.props(sx_832840c55a.s).className;",
    (
        'const sx_5b011b49f0 = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "inline-flex", "alignItems": "center", "rowGap": "2px", "col'
        'umnGap": "2px", "verticalAlign": "baseline", "height": "var(--rx-token'
        '-input-token-height)", "paddingLeft": "var(--rx-token-input-token-padd'
        'ing)", "paddingRight": "var(--rx-token-input-token-padding)", "borderR'
        'adius": "var(--rx-token-input-token-radius)", "fontSize": "var(--rx-to'
        'ken-input-token-font-size)", "lineHeight": "1", "fontWeight": "var(--f'
        'ont-weight-medium)", "whiteSpace": "nowrap", "color": {"default": "var'
        '(--accent-a11)", "[data-disabled]": "var(--gray-a11)"}, "backgroundCol'
        'or": {"default": "var(--accent-a3)", "[data-selected]": "var(--accent-'
        'a5)", "[data-disabled]": "var(--gray-a3)"}, "boxShadow": {"[data-selec'
        'ted]": "inset 0 0 0 1px var(--accent-a8)", "[data-unresolved]": "inset'
        ' 0 0 0 1px var(--gray-a8)"}, "outlineStyle": {"[data-unresolved]": "da'
        'shed"}, "outlineWidth": {"[data-unresolved]": "1px"}, "outlineColor": '
        '{"[data-unresolved]": "var(--accent-a8)"}, "outlineOffset": {"[data-un'
        'resolved]": "-1px"}, "opacity": {"[data-pending]": 0.6}} });'
    ),
    "const sx_5b011b49f0_c = stylex.props(sx_5b011b49f0.s).className;",
    (
        'const sx_b10531ab65 = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": {"default": "inline-flex", ":is([data-disabled], [data-reado'
        'nly])": "none"}, "alignItems": "center", "justifyContent": "center", "'
        'marginRight": "-2px", "borderRadius": "var(--rx-token-input-token-radi'
        'us)", "cursor": "default", "opacity": {"default": 0.7, ":hover": 1}, "'
        'backgroundColor": {":hover": "var(--accent-a4)"}} });'
    ),
    "const sx_b10531ab65_c = stylex.props(sx_b10531ab65.s).className;",
    (
        'const sx_ba0675bf6c = stylex.create({ s: {"width": "1em", "height": "1'
        'em", "flexShrink": 0} });'
    ),
    "const sx_ba0675bf6c_c = stylex.props(sx_ba0675bf6c.s).className;",
    (
        'const sx_036aa990a7 = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "grid", "gridTemplateColumns": "1fr auto", "alignItems": "ba'
        'seline", "columnGap": "var(--space-3)", "rowGap": "var(--space-1)", "f'
        'lexGrow": 1, "fontFamily": "var(--default-font-family)", "--rx-meter-h'
        'eight": "calc(var(--space-2) * 0.75)", "--rx-meter-font-size": "var(--'
        'font-size-1)", "--rx-meter-line-height": "var(--line-height-1)", "--rx'
        '-meter-letter-spacing": "var(--letter-spacing-1)", "--rx-meter-track-c'
        'olor": "var(--gray-a3)", "--rx-meter-track-image": "none", "--rx-meter'
        '-track-shadow": "inset 0 0 0 1px var(--gray-a4)", "--rx-meter-fill-col'
        'or": "var(--accent-track)", "--rx-meter-fill-image": "none", "width": '
        '"300px"} });'
    ),
    "const sx_036aa990a7_c = stylex.props(sx_036aa990a7.s).className;",
    (
        'const sx_d394c1eee5 = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "inline-flex", "alignItems": "center", "verticalAlign": "top'
        '", "--rx-rating-accent": "var(--accent-9)", "--rx-rating-size": "calc('
        'var(--space-4) * 1.25)"} });'
    ),
    "const sx_d394c1eee5_c = stylex.props(sx_d394c1eee5.s).className;",
    (
        'const sx_447ca6cb86 = stylex.create({ s: {"marginTop": "0", "marginRig'
        'ht": "0", "marginBottom": "0", "marginLeft": "0", "borderTopWidth": "0'
        '", "borderRightWidth": "0", "borderBottomWidth": "0", "borderLeftWidth'
        '": "0", "borderTopStyle": "none", "borderRightStyle": "none", "borderB'
        'ottomStyle": "none", "borderLeftStyle": "none", "appearance": "none", '
        '"boxSizing": "border-box", "display": "inline-flex", "alignItems": "ce'
        'nter", "justifyContent": "center", "flexShrink": 0, "userSelect": "non'
        'e", "verticalAlign": "top", "fontFamily": "var(--default-font-family)"'
        ', "fontStyle": "normal", "fontWeight": "var(--font-weight-medium)", "t'
        'extAlign": "center", "height": "var(--toggle-height)", "minWidth": "va'
        'r(--toggle-height)", "backgroundImage": "none", "outlineStyle": {"defa'
        'ult": "none", ":focus-visible": "solid"}, "WebkitTapHighlightColor": "'
        'transparent", "cursor": {"default": "var(--cursor-button)", "[data-dis'
        'abled]": "var(--cursor-disabled)"}, "--toggle-height": "var(--space-6)'
        '", "borderRadius": "max(var(--radius-2), var(--radius-full))", "paddin'
        'gLeft": "var(--space-3)", "paddingRight": "var(--space-3)", "rowGap": '
        '"var(--space-2)", "columnGap": "var(--space-2)", "fontSize": "var(--fo'
        'nt-size-2)", "lineHeight": "var(--line-height-2)", "letterSpacing": "v'
        'ar(--letter-spacing-2)", "color": {"default": "var(--gray-a11)", "@med'
        'ia (hover: hover)": {":hover:not([data-pressed], [data-disabled])": "v'
        'ar(--gray-a12)"}, "[data-pressed]": "var(--accent-a11)", "[data-disabl'
        'ed]": "var(--gray-a8)"}, "backgroundColor": {"default": "var(--gray-a3'
        ')", "@media (hover: hover)": {":hover:not([data-pressed], [data-disabl'
        'ed])": "var(--gray-a4)"}, "[data-pressed]": "var(--accent-a4)", "[data'
        '-disabled]": "var(--gray-a3)"}, "outlineWidth": {":focus-visible": "2p'
        'x"}, "outlineColor": {":focus-visible": "var(--focus-8)"}, "outlineOff'
        'set": {":focus-visible": "-1px"}} });'
    ),
    "const sx_447ca6cb86_c = stylex.props(sx_447ca6cb86.s).className;",
    (
        'const sx_d830557f8e = stylex.create({ s: {"boxSizing": "border-box", "'
        'display": "inline-flex", "alignItems": "center", "rowGap": "var(--spac'
        'e-1)", "columnGap": "var(--space-1)", "flexDirection": "row"} });'
    ),
    "const sx_d830557f8e_c = stylex.props(sx_d830557f8e.s).className;",
    (
        'const sx_065d273e24 = stylex.create({ s: {"boxSizing": "border-box", "'
        'position": "relative", "display": "flex", "alignItems": "center", "row'
        'Gap": "var(--space-2)", "columnGap": "var(--space-2)", "width": "fit-c'
        'ontent", "cursor": {"default": "text", "[data-disabled]": "var(--curso'
        'r-disabled)"}} });'
    ),
    "const sx_065d273e24_c = stylex.props(sx_065d273e24.s).className;",
    (
        'const sx_e203309830 = stylex.create({ s: {"display": "flex", "flexDire'
        'ction": "column", "boxSizing": "border-box", "fontFamily": "var(--defa'
        'ult-font-family)", "fontWeight": "var(--font-weight-regular)", "fontSt'
        'yle": "normal", "textAlign": "start", "overflowX": "hidden", "overflow'
        'Y": "hidden", "padding": "var(--text-area-border-width)", "outlineWidt'
        'h": {":focus-within": "2px"}, "outlineStyle": {":focus-within": "solid'
        '"}, "outlineOffset": {":focus-within": "-1px"}, "minHeight": "var(--sp'
        'ace-9)", "borderTopLeftRadius": "var(--radius-2)", "borderTopRightRadi'
        'us": "var(--radius-2)", "borderBottomRightRadius": "var(--radius-2)", '
        '"borderBottomLeftRadius": "var(--radius-2)", "--text-area-border-width'
        '": "1px", "backgroundClip": "content-box", "backgroundColor": "var(--c'
        'olor-surface)", "backgroundImage": {":has(> :is(input, textarea):autof'
        'ill:not(:is(:disabled, :read-only)))": "linear-gradient(var(--focus-a2'
        '), var(--focus-a2))", ":has(> :is(input, textarea):is(:disabled, :read'
        '-only))": "linear-gradient(var(--gray-a2), var(--gray-a2))"}, "boxShad'
        'ow": {"default": "inset 0 0 0 var(--text-area-border-width) var(--gray'
        '-a7)", ":has(> :is(input, textarea):autofill:not(:is(:disabled, :read-'
        'only)))": "inset 0 0 0 1px var(--focus-a5), inset 0 0 0 1px var(--gray'
        '-a5)", ":has(> :is(input, textarea):is(:disabled, :read-only))": "inse'
        't 0 0 0 var(--text-area-border-width) var(--gray-a6)", ":has(> :is(inp'
        "ut, textarea)[aria-invalid='true']:not(:is(:disabled, :read-only)))\": "
        '"inset 0 0 0 1px var(--red-a8)"}, "color": "var(--gray-12)", "outlineC'
        'olor": {":focus-within:not(:has(> :is(input, textarea):is(:disabled, :'
        'read-only)))": "var(--focus-8)", ":focus-within:has(> :is(input, texta'
        'rea):is(:disabled, :read-only))": "var(--gray-8)", ":focus-within:has('
        "> :is(input, textarea)[aria-invalid='true']:not(:is(:disabled, :read-o"
        'nly)))": "var(--red-8)"}} });'
    ),
    "const sx_e203309830_c = stylex.props(sx_e203309830.s).className;",
    (
        'const sx_8eecb42f44 = stylex.create({ s: {"appearance": "none", "margi'
        'nTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0"'
        ', "borderTopWidth": {"default": "0", "::-webkit-scrollbar-track": "var'
        '(--space-1)", "::-webkit-scrollbar-thumb": "var(--space-1)"}, "borderR'
        'ightWidth": {"default": "0", "::-webkit-scrollbar-track": "var(--space'
        '-1)", "::-webkit-scrollbar-thumb": "var(--space-1)"}, "borderBottomWid'
        'th": {"default": "0", "::-webkit-scrollbar-track": "var(--space-1)", "'
        '::-webkit-scrollbar-thumb": "var(--space-1)"}, "borderLeftWidth": {"de'
        'fault": "0", "::-webkit-scrollbar-track": "var(--space-1)", "::-webkit'
        '-scrollbar-thumb": "var(--space-1)"}, "borderTopStyle": {"default": "n'
        'one", "::-webkit-scrollbar-track": "solid", "::-webkit-scrollbar-thumb'
        '": "solid"}, "borderRightStyle": {"default": "none", "::-webkit-scroll'
        'bar-track": "solid", "::-webkit-scrollbar-thumb": "solid"}, "borderBot'
        'tomStyle": {"default": "none", "::-webkit-scrollbar-track": "solid", "'
        '::-webkit-scrollbar-thumb": "solid"}, "borderLeftStyle": {"default": "'
        'none", "::-webkit-scrollbar-track": "solid", "::-webkit-scrollbar-thum'
        'b": "solid"}, "backgroundColor": {"default": "transparent", "::-webkit'
        '-scrollbar-track": "var(--gray-a3)", "::-webkit-scrollbar-thumb": "var'
        '(--gray-a8)", "::selection": {":is(:disabled, :read-only)": "var(--gra'
        'y-a5)"}}, "backgroundImage": "none", "boxSizing": "border-box", "color'
        '": {"default": "inherit", ":is(:disabled, :read-only)": "var(--gray-a1'
        '1)", "::placeholder": "var(--gray-a10)"}, "fontFamily": "inherit", "fo'
        'ntSize": "var(--font-size-2)", "fontWeight": "normal", "fontStyle": "n'
        'ormal", "lineHeight": "var(--line-height-2)", "letterSpacing": "var(--'
        'letter-spacing-2)", "textTransform": "inherit", "wordSpacing": "inheri'
        't", "outlineStyle": "none", "outlineWidth": "medium", "outlineColor": '
        '"currentcolor", "outlineOffset": "0", "whiteSpace": "pre-wrap", "Webki'
        'tTapHighlightColor": "transparent", "borderTopLeftRadius": {"default":'
        ' "inherit", "::-webkit-scrollbar-track": "var(--space-3)", "::-webkit-'
        'scrollbar-thumb": "var(--space-3)"}, "borderTopRightRadius": {"default'
        '": "inherit", "::-webkit-scrollbar-track": "var(--space-3)", "::-webki'
        't-scrollbar-thumb": "var(--space-3)"}, "borderBottomRightRadius": {"de'
        'fault": "inherit", "::-webkit-scrollbar-track": "var(--space-3)", "::-'
        'webkit-scrollbar-thumb": "var(--space-3)"}, "borderBottomLeftRadius": '
        '{"default": "inherit", "::-webkit-scrollbar-track": "var(--space-3)", '
        '"::-webkit-scrollbar-thumb": "var(--space-3)"}, "resize": "none", "dis'
        'play": "block", "width": {"default": "100%", "::-webkit-scrollbar": "v'
        'ar(--space-3)"}, "flexGrow": 1, "textAlign": "start", "textIndent": "i'
        'nitial", "padding": "var(--text-area-padding-y) var(--text-area-paddin'
        'g-x)", "cursor": {"default": "auto", ":is(:disabled, :read-only):not(:'
        'placeholder-shown)": "text", ":is(:disabled, :read-only):placeholder-s'
        'hown": "var(--cursor-disabled)"}, "WebkitTextFillColor": {":is(:disabl'
        'ed, :read-only)": "var(--gray-a11)", ":autofill": "var(--gray-12)"}, "'
        'backgroundClip": {":autofill": "text", "::-webkit-scrollbar-track": "c'
        'ontent-box", "::-webkit-scrollbar-thumb": "content-box"}, "height": {"'
        '::-webkit-scrollbar": "var(--space-3)"}, "borderTopColor": {"::-webkit'
        '-scrollbar-track": "transparent", "::-webkit-scrollbar-thumb": "transp'
        'arent"}, "borderRightColor": {"::-webkit-scrollbar-track": "transparen'
        't", "::-webkit-scrollbar-thumb": "transparent"}, "borderBottomColor": '
        '{"::-webkit-scrollbar-track": "transparent", "::-webkit-scrollbar-thum'
        'b": "transparent"}, "borderLeftColor": {"::-webkit-scrollbar-track": "'
        'transparent", "::-webkit-scrollbar-thumb": "transparent"}, "--text-are'
        'a-padding-y": "calc(var(--space-1) * 1.5 - var(--text-area-border-widt'
        'h))", "--text-area-padding-x": "calc(var(--space-2) - var(--text-area-'
        'border-width))", "userSelect": {"::placeholder": "none"}, "opacity": {'
        '"::placeholder": {"default": 1, ":is(:disabled, :read-only)": 0.5}}} }'
        ");"
    ),
    "const sx_8eecb42f44_c = stylex.props(sx_8eecb42f44.s).className;",
]

# What the collections page declares in the module of the components the
# compile memoizes: the parts bound to state, and those they hold.
COLLECTIONS_MEMO_DECLARATIONS = [
    'const sx_85b08cf278 = stylex.create({ s: {"color": "var(--gray-12)", "fontFamily": "var(--default-font-family)", "fontWeight": "var(--font-weight-regular)", "fontStyle": "normal", "textAlign": "start", "display": "flex", "flexDirection": "column", "boxSizing": "border-box", "overflowX": "hidden", "overflowY": "hidden", "width": "100%", "--rx-list-padding": "var(--space-2)", "--rx-list-item-height": "var(--space-6)", "--rx-list-item-indent": "var(--space-5)", "--rx-list-separator-margin-right": "var(--space-3)", "borderTopLeftRadius": "0", "borderTopRightRadius": "0", "borderBottomRightRadius": "0", "borderBottomLeftRadius": "0", "--rx-list-font-size": "var(--font-size-2)", "--rx-list-line-height": "var(--line-height-2)", "--rx-list-letter-spacing": "var(--letter-spacing-2)", "--rx-list-label-font-size": "var(--font-size-2)", "--rx-list-label-letter-spacing": "var(--letter-spacing-2)", "--rx-list-item-radius": "var(--radius-2)", "--rx-list-check-size": "calc(10px * var(--scaling))", "--rx-list-highlight": "var(--accent-a4)", "--rx-list-highlight-color": "var(--accent-12)", "--rx-list-highlight-secondary": "var(--accent-a11)"} });',
    "const sx_85b08cf278_c = stylex.props(sx_85b08cf278.s).className;",
    'const sx_18815d1848 = stylex.create({ s: {"color": "var(--gray-12)", "fontFamily": "var(--default-font-family)", "fontWeight": "var(--font-weight-regular)", "fontStyle": "normal", "textAlign": "start", "display": "flex", "flexDirection": "column", "boxSizing": "border-box", "padding": "var(--rx-list-padding)", "overflowY": "auto", "outlineStyle": {"default": "none", ":focus-within": "solid"}, "outlineWidth": {"default": "medium", ":focus-within": "2px"}, "outlineOffset": {"default": "0", ":focus-within": "-1px"}, "outlineColor": {":focus-within": "var(--focus-8)"}, "scrollbarWidth": "thin", "scrollbarColor": "var(--gray-a8) transparent", "--rx-list-selected": "var(--accent-a3)", "--rx-list-selected-color": "var(--accent-12)", "--rx-list-padding": "var(--space-2)", "--rx-list-item-height": "var(--space-6)", "--rx-list-item-indent": "var(--space-5)", "--rx-list-separator-margin-right": "var(--space-3)", "borderTopLeftRadius": "var(--radius-4)", "borderTopRightRadius": "var(--radius-4)", "borderBottomRightRadius": "var(--radius-4)", "borderBottomLeftRadius": "var(--radius-4)", "--rx-list-font-size": "var(--font-size-2)", "--rx-list-line-height": "var(--line-height-2)", "--rx-list-letter-spacing": "var(--letter-spacing-2)", "--rx-list-label-font-size": "var(--font-size-2)", "--rx-list-label-letter-spacing": "var(--letter-spacing-2)", "--rx-list-item-radius": "var(--radius-2)", "--rx-list-check-size": "calc(10px * var(--scaling))", "backgroundColor": "var(--color-surface)", "boxShadow": "inset 0 0 0 1px var(--gray-a7)", "--rx-list-highlight": "var(--accent-9)", "--rx-list-highlight-color": "var(--accent-contrast)", "--rx-list-highlight-secondary": "var(--accent-contrast)"} });',
    "const sx_18815d1848_c = stylex.props(sx_18815d1848.s).className;",
    'const sx_fe4b01f5a3 = stylex.create({ s: {"display": "flex", "flexDirection": "column", "outlineStyle": "none"} });',
    "const sx_fe4b01f5a3_c = stylex.props(sx_fe4b01f5a3.s).className;",
    'const sx_3950aec0bf = stylex.create({ s: {"display": "inline-flex", "alignItems": "center", "justifyContent": "center", "flexShrink": 0, "width": "1.25em", "height": "1.25em", "color": "var(--gray-a11)", "visibility": {"default": "hidden", "[data-branch]": "visible"}, "transform": {"default": "none", "[data-expanded]": "rotate(90deg)"}, "transitionProperty": "transform", "transitionDuration": {"default": "0s", "@media (prefers-reduced-motion: no-preference)": "150ms"}} });',
    "const sx_3950aec0bf_c = stylex.props(sx_3950aec0bf.s).className;",
    'const sx_64906054d6 = stylex.create({ s: {"width": "1em", "height": "1em"} });',
    "const sx_64906054d6_c = stylex.props(sx_64906054d6.s).className;",
    'const sx_bc965078b6 = stylex.create({ s: {"display": "inline-flex", "alignItems": "center", "justifyContent": "center", "flexShrink": 0, "boxSizing": "border-box", "width": "calc(var(--space-4) * 0.9)", "height": "calc(var(--space-4) * 0.9)", "borderTopLeftRadius": "var(--radius-1)", "borderTopRightRadius": "var(--radius-1)", "borderBottomRightRadius": "var(--radius-1)", "borderBottomLeftRadius": "var(--radius-1)", "backgroundColor": {"default": "var(--color-surface)", "[data-checked]": "var(--accent-9)", "[data-indeterminate]": "var(--accent-9)"}, "boxShadow": {"default": "inset 0 0 0 1px var(--gray-a7)", "[data-checked]": "none", "[data-indeterminate]": "none"}, "color": "var(--accent-contrast)"} });',
    "const sx_bc965078b6_c = stylex.props(sx_bc965078b6.s).className;",
    'const sx_0f73559f24 = stylex.create({ s: {"width": "70%", "height": "70%", "display": {"default": "none", ":is([data-checked] > *)": "block"}} });',
    "const sx_0f73559f24_c = stylex.props(sx_0f73559f24.s).className;",
    'const sx_f69446dec3 = stylex.create({ s: {"width": "70%", "height": "70%", "display": {"default": "none", ":is([data-indeterminate] > *)": "block"}} });',
    "const sx_f69446dec3_c = stylex.props(sx_f69446dec3.s).className;",
    'const sx_11101172bb = stylex.create({ s: {"display": "flex", "alignItems": "center", "height": "var(--rx-list-item-height)", "paddingLeft": "calc(var(--space-1) + (var(--tree-level, 1) - 1) * var(--rx-tree-indent))", "paddingRight": "var(--space-2)", "userSelect": "none", "fontSize": "var(--rx-list-font-size)", "lineHeight": "var(--rx-list-line-height)", "letterSpacing": "var(--rx-list-letter-spacing)", "rowGap": "var(--space-1)", "columnGap": "var(--space-1)", "borderRadius": "var(--rx-list-item-radius)", "cursor": {"default": "var(--cursor-menu-item)", "[data-disabled]": "default"}, "color": {"default": "inherit", "[data-selected]": "var(--rx-tree-selected-color)", "[data-disabled]": "var(--gray-a8)"}, "backgroundColor": {"default": "transparent", "@media (hover: hover)": {":hover": "var(--gray-a3)"}, "[data-selected]": "var(--rx-tree-selected)"}, "fontWeight": {"default": "inherit", "[data-current]": "var(--font-weight-medium)"}, "outlineStyle": {"default": "none", ":is(:focus-visible > *)": "solid"}, "outlineWidth": {"default": "medium", ":is(:focus-visible > *)": "2px"}, "outlineColor": {"default": "currentcolor", ":is(:focus-visible > *)": "var(--focus-8)"}, "outlineOffset": {"default": "0", ":is(:focus-visible > *)": "-2px"}, "opacity": {"default": 1, "[data-loading]": 0.6}} });',
    "const sx_11101172bb_c = stylex.props(sx_11101172bb.s).className;",
    'const sx_9cfc0d1672 = stylex.create({ s: {"display": "flex", "flexDirection": "column"} });',
    "const sx_9cfc0d1672_c = stylex.props(sx_9cfc0d1672.s).className;",
    'const sx_9bc66b2c3a = stylex.create({ s: {"color": "var(--gray-12)", "fontFamily": "var(--default-font-family)", "fontWeight": "var(--font-weight-regular)", "fontStyle": "normal", "textAlign": "start", "display": "flex", "flexDirection": "column", "boxSizing": "border-box", "outlineStyle": "none", "--rx-list-padding": "var(--space-2)", "--rx-list-item-height": "var(--space-6)", "--rx-list-item-indent": "var(--space-5)", "--rx-list-separator-margin-right": "var(--space-3)", "borderTopLeftRadius": "0", "borderTopRightRadius": "0", "borderBottomRightRadius": "0", "borderBottomLeftRadius": "0", "--rx-list-font-size": "var(--font-size-2)", "--rx-list-line-height": "var(--line-height-2)", "--rx-list-letter-spacing": "var(--letter-spacing-2)", "--rx-list-label-font-size": "var(--font-size-2)", "--rx-list-label-letter-spacing": "var(--letter-spacing-2)", "--rx-list-item-radius": "var(--radius-2)", "--rx-list-check-size": "calc(10px * var(--scaling))", "--rx-tree-indent": "var(--space-4)", "--rx-tree-selected": "var(--accent-a4)", "--rx-tree-selected-color": "var(--accent-a11)"} });',
    "const sx_9bc66b2c3a_c = stylex.props(sx_9bc66b2c3a.s).className;",
    'const sx_df424457f1 = stylex.create({ s: {"display": "flex", "alignItems": "center", "height": "var(--rx-list-item-height)", "paddingLeft": "var(--rx-list-item-indent)", "paddingRight": "var(--rx-list-item-indent)", "userSelect": "none", "fontSize": "var(--rx-list-font-size)", "lineHeight": "var(--rx-list-line-height)", "letterSpacing": "var(--rx-list-letter-spacing)", "position": "relative", "boxSizing": "border-box", "outlineStyle": "none", "scrollMarginTop": "var(--rx-list-padding)", "scrollMarginBottom": "var(--rx-list-padding)", "borderRadius": "var(--rx-list-item-radius)", "cursor": {"default": "var(--cursor-menu-item)", "[data-disabled]": "default"}, "color": {"default": "inherit", "[data-selected]": "var(--rx-list-selected-color, inherit)", "[data-highlighted]": "var(--rx-list-highlight-color, inherit)", "[data-disabled]": "var(--gray-a8)"}, "backgroundColor": {"[data-selected]": "var(--rx-list-selected, transparent)", "[data-highlighted]": "var(--rx-list-highlight)"}, "rowGap": "var(--space-2)", "columnGap": "var(--space-2)"} });',
    "const sx_df424457f1_c = stylex.props(sx_df424457f1.s).className;",
    'const sx_df2de0cf46 = stylex.create({ s: {"position": "absolute", "left": "0", "top": "0", "bottom": "0", "width": "var(--rx-list-item-indent)", "display": "inline-flex", "alignItems": "center", "justifyContent": "center"} });',
    "const sx_df2de0cf46_c = stylex.props(sx_df2de0cf46.s).className;",
    'const sx_0dcc9e2ebf = stylex.create({ s: {"width": "var(--rx-list-check-size)", "height": "var(--rx-list-check-size)", "display": {"default": "block", ":is([aria-checked] > * > *)": "none", ":is([aria-checked=\'true\'] > * > *)": "block"}} });',
    "const sx_0dcc9e2ebf_c = stylex.props(sx_0dcc9e2ebf.s).className;",
    'const sx_7ac9535936 = stylex.create({ s: {"backgroundColor": "transparent", "color": "inherit", "fontWeight": "var(--font-weight-bold)", "textDecorationLine": "underline", "textDecorationThickness": "1px", "textUnderlineOffset": "2px"} });',
    "const sx_7ac9535936_c = stylex.props(sx_7ac9535936.s).className;",
    'const sx_d506e70f4a = stylex.create({ s: {"flexGrow": 1, "minWidth": "0", "overflowX": "hidden", "overflowY": "hidden", "textOverflow": "ellipsis", "whiteSpace": "nowrap"} });',
    "const sx_d506e70f4a_c = stylex.props(sx_d506e70f4a.s).className;",
]

# The declarations of its elements that read state, which the compiler moves
# into a module of their own: a custom property for the width, and the class
# names of each value of the variant.
# The rating and the knob of the primitives page: the styles of their roots,
# which the page binds to state.
PRIMITIVES_MEMO_DECLARATIONS = [
    'const sx_293eff2a48 = stylex.create({ s: {"display": "flex"} });',
    "const sx_293eff2a48_c = stylex.props(sx_293eff2a48.s).className;",
    'const sx_26ab4fa2ee = stylex.create({ s: {"width": "64px", "minWidth": "0"} });',
    "const sx_26ab4fa2ee_c = stylex.props(sx_26ab4fa2ee.s).className;",
]

STYLED_MEMO_DECLARATIONS = [
    (
        'const sx_723c142d42 = stylex.create({ s: {"boxSizing": "border-box", '
        '"display": "block", "width": "var(--v0)"} });'
    ),
    "const sx_723c142d42_c = stylex.props(sx_723c142d42.s).className;",
    (
        'const sx_5f1012736b = stylex.create({ s: {"paddingTop": "1px", '
        '"paddingRight": "1px", "paddingBottom": "1px", "paddingLeft": "1px"}, a0_0: '
        '{"color": "rgb(0, 0, 255)", "backgroundColor": "rgb(0, 128, 0)"}, a0_1: '
        '{"color": "rgb(255, 255, 255)", "backgroundColor": "rgb(255, 0, 0)"}, a0: '
        '{"color": "rgb(0, 0, 255)"} });'
    ),
    "const sx_5f1012736b_c = stylex.props(sx_5f1012736b.s).className;",
    (
        "const sx_5f1012736b_0 = { __proto__: null, "
        '"calm": stylex.props(sx_5f1012736b.a0_0).className, '
        '"loud": stylex.props(sx_5f1012736b.a0_1).className };'
    ),
    "const sx_5f1012736b_0d = stylex.props(sx_5f1012736b.a0).className;",
]


# The declarations of the buttons of the actions page that read state or
# send an event: the one whose loading is bound to state has a style for
# each value, and the other is a plain solid button.
ACTIONS_MEMO_DECLARATIONS = [
    (
        'const sx_046b512a21 = stylex.create({ s: {"marginTop": "0", "marginR'
        'ight": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "0'
        '", "paddingRight": "var(--space-3)", "paddingBottom": "0", "paddingL'
        'eft": "var(--space-3)", "borderTopWidth": "0", "borderRightWidth": "'
        '0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyl'
        'e": "none", "borderRightStyle": "none", "borderBottomStyle": "none",'
        ' "borderLeftStyle": "none", "backgroundColor": {"default": "var(--ac'
        'cent-9)", "@media (hover: hover)": {":hover:not(:active)": "var(--ac'
        'cent-10)"}, ":is([data-state=\'open\'], [data-open])": "var(--accent-1'
        '0)", ":active:not(:is([data-state=\'open\'], [data-open]))": "var(--ac'
        'cent-10)", "[data-disabled]": "var(--gray-a3)"}, "backgroundImage": '
        '"none", "appearance": "none", "boxSizing": "border-box", "fontSize":'
        ' "var(--font-size-2)", "lineHeight": "var(--line-height-2)", "letter'
        'Spacing": "var(--letter-spacing-2)", "fontWeight": "var(--font-weigh'
        't-medium)", "textTransform": "inherit", "textIndent": "initial", "te'
        'xtShadow": "inherit", "wordSpacing": "inherit", "cursor": {"default"'
        ': "inherit", ":where(button)": "var(--cursor-button)", ":any-link": '
        '"var(--cursor-link)", "[data-disabled]": "var(--cursor-disabled)"}, '
        '"outlineStyle": {"default": "none", "@media (pointer: coarse)": {":a'
        "ctive:not(:is([data-state='open'], [data-open]), [data-disabled], :f"
        'ocus-visible)": "solid"}, ":focus-visible:not([data-disabled])": "so'
        'lid"}, "WebkitTapHighlightColor": "transparent", "display": "inline-'
        'flex", "alignItems": "center", "justifyContent": "center", "flexShri'
        'nk": 0, "userSelect": "none", "verticalAlign": "top", "fontFamily": '
        '"var(--default-font-family)", "fontStyle": "normal", "textAlign": "c'
        'enter", "--spinner-opacity": {"[data-disabled]": "1"}, "--base-butto'
        'n-classic-active-padding-top": "2px", "--base-button-height": "var(-'
        '-space-6)", "borderRadius": "max(var(--radius-2), var(--radius-full)'
        ')", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)", "colo'
        'r": {"default": "var(--accent-contrast)", "[data-disabled]": "var(--'
        'gray-a8)"}, "filter": {":active:not(:is([data-state=\'open\'], [data-o'
        'pen]))": "var(--rx-if-light, brightness(0.92) saturate(1.1)) var(--r'
        'x-if-dark, brightness(1.08))", "[data-disabled]": "none"}, "outlineW'
        'idth": {"@media (pointer: coarse)": {":active:not(:is([data-state=\'o'
        'pen\'], [data-open]), [data-disabled], :focus-visible)": "0.5em"}, ":'
        'focus-visible:not([data-disabled])": "2px"}, "outlineColor": {"@medi'
        "a (pointer: coarse)\": {\":active:not(:is([data-state='open'], [data-o"
        'pen]), [data-disabled], :focus-visible)": "var(--accent-a4)"}, ":foc'
        'us-visible:not([data-disabled])": "var(--focus-8)"}, "outlineOffset"'
        ': {"@media (pointer: coarse)": {":active:not(:is([data-state=\'open\']'
        ', [data-open]), [data-disabled], :focus-visible)": "0"}, ":focus-vis'
        'ible:not([data-disabled])": "2px"}, "--rx-accent-text": "var(--accen'
        't-12)", "--rx-accent-link": "var(--accent-12)", "--rx-accent-link-li'
        'ne": "underline", "--rx-accent-link-line-color": "color-mix(in oklab'
        ', var(--accent-a6), var(--gray-a6))", "height": "var(--base-button-h'
        'eight)", "--rx-icon-opacity": "0.9"}, a0_0: {"position": "relative"}'
        " });"
    ),
    "const sx_046b512a21_c = stylex.props(sx_046b512a21.s).className;",
    (
        'const sx_046b512a21_0 = { __proto__: null, "true": stylex.props(sx_0'
        "46b512a21.a0_0).className };"
    ),
    (
        'const sx_16addd9092 = stylex.create({ s: {"marginTop": "0", "marginR'
        'ight": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "0'
        '", "paddingRight": "var(--space-3)", "paddingBottom": "0", "paddingL'
        'eft": "var(--space-3)", "borderTopWidth": "0", "borderRightWidth": "'
        '0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyl'
        'e": "none", "borderRightStyle": "none", "borderBottomStyle": "none",'
        ' "borderLeftStyle": "none", "backgroundColor": {"default": "var(--ac'
        'cent-9)", "@media (hover: hover)": {":hover:not(:active)": "var(--ac'
        'cent-10)"}, ":is([data-state=\'open\'], [data-open])": "var(--accent-1'
        '0)", ":active:not(:is([data-state=\'open\'], [data-open]))": "var(--ac'
        'cent-10)", "[data-disabled]": "var(--gray-a3)"}, "backgroundImage": '
        '"none", "appearance": "none", "boxSizing": "border-box", "fontSize":'
        ' "var(--font-size-2)", "lineHeight": "var(--line-height-2)", "letter'
        'Spacing": "var(--letter-spacing-2)", "fontWeight": "var(--font-weigh'
        't-medium)", "textTransform": "inherit", "textIndent": "initial", "te'
        'xtShadow": "inherit", "wordSpacing": "inherit", "cursor": {"default"'
        ': "inherit", ":where(button)": "var(--cursor-button)", ":any-link": '
        '"var(--cursor-link)", "[data-disabled]": "var(--cursor-disabled)"}, '
        '"outlineStyle": {"default": "none", "@media (pointer: coarse)": {":a'
        "ctive:not(:is([data-state='open'], [data-open]), [data-disabled], :f"
        'ocus-visible)": "solid"}, ":focus-visible:not([data-disabled])": "so'
        'lid"}, "WebkitTapHighlightColor": "transparent", "display": "inline-'
        'flex", "alignItems": "center", "justifyContent": "center", "flexShri'
        'nk": 0, "userSelect": "none", "verticalAlign": "top", "fontFamily": '
        '"var(--default-font-family)", "fontStyle": "normal", "textAlign": "c'
        'enter", "--spinner-opacity": {"[data-disabled]": "1"}, "--base-butto'
        'n-classic-active-padding-top": "2px", "--base-button-height": "var(-'
        '-space-6)", "borderRadius": "max(var(--radius-2), var(--radius-full)'
        ')", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)", "colo'
        'r": {"default": "var(--accent-contrast)", "[data-disabled]": "var(--'
        'gray-a8)"}, "filter": {":active:not(:is([data-state=\'open\'], [data-o'
        'pen]))": "var(--rx-if-light, brightness(0.92) saturate(1.1)) var(--r'
        'x-if-dark, brightness(1.08))", "[data-disabled]": "none"}, "outlineW'
        'idth": {"@media (pointer: coarse)": {":active:not(:is([data-state=\'o'
        'pen\'], [data-open]), [data-disabled], :focus-visible)": "0.5em"}, ":'
        'focus-visible:not([data-disabled])": "2px"}, "outlineColor": {"@medi'
        "a (pointer: coarse)\": {\":active:not(:is([data-state='open'], [data-o"
        'pen]), [data-disabled], :focus-visible)": "var(--accent-a4)"}, ":foc'
        'us-visible:not([data-disabled])": "var(--focus-8)"}, "outlineOffset"'
        ': {"@media (pointer: coarse)": {":active:not(:is([data-state=\'open\']'
        ', [data-open]), [data-disabled], :focus-visible)": "0"}, ":focus-vis'
        'ible:not([data-disabled])": "2px"}, "height": "var(--base-button-hei'
        'ght)", "--rx-icon-opacity": "0.9"} });'
    ),
    "const sx_16addd9092_c = stylex.props(sx_16addd9092.s).className;",
    (
        'const sx_cc3b8d15e3 = stylex.create({ s: {"boxSizing": "border-box", "fo'
        'ntFamily": "var(--default-font-family)", "fontWeight": "var(--font-weigh'
        't-medium)", "fontStyle": "normal", "zIndex": 0, "width": "100%", "height'
        '": "100%", "display": "flex", "alignItems": "center", "justifyContent": '
        '"center", "lineHeight": 1, "borderTopLeftRadius": "inherit", "borderTopR'
        'ightRadius": "inherit", "borderBottomRightRadius": "inherit", "borderBot'
        'tomLeftRadius": "inherit", "textTransform": "uppercase", "fontSize": {"['
        'data-letters=\'1\']": "var(--avatar-fallback-one-letter-font-size)", "[dat'
        "a-letters='2']\": \"var(--avatar-fallback-two-letters-font-size, var(--ava"
        'tar-fallback-one-letter-font-size))"}, "backgroundColor": "var(--accent-'
        'a3)", "color": "var(--accent-a11)"} });'
    ),
    ("const sx_cc3b8d15e3_c = stylex.props(sx_cc3b8d15e3.s).className;"),
    (
        'const sx_8df01e863a = stylex.create({ s: {"boxSizing": "border-box", "di'
        'splay": "inline-flex", "alignItems": "center", "justifyContent": "center'
        '", "verticalAlign": "middle", "userSelect": "none", "width": "var(--avat'
        'ar-size)", "height": "var(--avatar-size)", "flexShrink": 0, "--avatar-si'
        'ze": "var(--space-8)", "--avatar-fallback-one-letter-font-size": "var(--'
        'font-size-5)", "borderRadius": "max(var(--radius-3), var(--radius-full))'
        '", "letterSpacing": "var(--letter-spacing-4)", "--avatar-fallback-two-le'
        'tters-font-size": "var(--font-size-4)"} });'
    ),
    ("const sx_8df01e863a_c = stylex.props(sx_8df01e863a.s).className;"),
]

# The colors the theme pages are read through, as Radix Themes defines them.
INDIGO_11 = {"light": "rgb(58, 91, 199)", "dark": "rgb(158, 177, 255)"}
RED_11 = {"light": "rgb(206, 44, 49)", "dark": "rgb(255, 149, 146)"}
SLATE_2 = {"light": "rgb(249, 249, 251)", "dark": "rgb(24, 25, 27)"}

# The scripts of the token sweep of the javascript package, which read every
# custom property through a property of its type and hold the exceptions.
SWEEP_HARNESS = JS_SRC.parent / "tests" / "harness"
SWEEP_SCRIPTS = "/__reflex_ui_sweep__/"


# What the pages of the navigation components declare for their components
# bound to state.
NAVIGATION_MEMO_DECLARATIONS = [
    (
        'const sx_fff93c14f3 = stylex.create({ s: {"boxSizing": "border-box", "fo'
        'ntFamily": "var(--default-font-family)", "color": "var(--gray-12)", "fon'
        'tSize": "var(--font-size-2)", "lineHeight": "var(--line-height-2)", "let'
        'terSpacing": "var(--letter-spacing-2)", "--collapsible-padding-y": "var('
        '--space-2)", "--collapsible-padding-x": "var(--space-3)", "borderTopWidt'
        'h": "1px", "borderRightWidth": "1px", "borderBottomWidth": "1px", "borde'
        'rLeftWidth": "1px", "borderTopStyle": "solid", "borderRightStyle": "soli'
        'd", "borderBottomStyle": "solid", "borderLeftStyle": "solid", "borderTop'
        'Color": "var(--gray-a6)", "borderRightColor": "var(--gray-a6)", "borderB'
        'ottomColor": "var(--gray-a6)", "borderLeftColor": "var(--gray-a6)", "bor'
        'derTopLeftRadius": "var(--radius-3)", "borderTopRightRadius": "var(--rad'
        'ius-3)", "borderBottomRightRadius": "var(--radius-3)", "borderBottomLeft'
        'Radius": "var(--radius-3)", "backgroundColor": "var(--gray-surface)", "o'
        'verflowX": "hidden", "overflowY": "hidden"} });'
    ),
    "const sx_fff93c14f3_c = stylex.props(sx_fff93c14f3.s).className;",
    (
        'const sx_46e53a796c = stylex.create({ s: {"position": "relative", "boxSi'
        'zing": "border-box", "fontFamily": "var(--default-font-family)", "color"'
        ': "var(--gray-12)", "fontSize": "var(--font-size-2)", "lineHeight": "var'
        '(--line-height-2)", "letterSpacing": "var(--letter-spacing-2)", "--navig'
        'ation-menu-item-height": "var(--space-6)", "--navigation-menu-item-paddi'
        'ng": "var(--space-3)", "--navigation-menu-item-radius": "var(--radius-2)'
        '", "--navigation-menu-panel-padding": "var(--space-3)", "--navigation-me'
        'nu-panel-radius": "var(--radius-4)"} });'
    ),
    "const sx_46e53a796c_c = stylex.props(sx_46e53a796c.s).className;",
    (
        'const sx_875815e72f = stylex.create({ s: {"marginTop": "0", "marginRight'
        '": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "var(--spa'
        'ce-1)", "paddingRight": "var(--space-2)", "paddingBottom": "var(--space-'
        '1)", "paddingLeft": "var(--space-2)", "borderTopWidth": "0", "borderRigh'
        'tWidth": "0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderT'
        'opStyle": "none", "borderRightStyle": "none", "borderBottomStyle": "none'
        '", "borderLeftStyle": "none", "backgroundColor": {"default": "transparen'
        't", "@media (hover: hover)": {":hover:not(:active)": "var(--accent-a3)"}'
        ', ":is([data-state=\'open\'], [data-open])": "var(--accent-a3)", ":active:'
        'not(:is([data-state=\'open\'], [data-open]))": "var(--accent-a4)", "[data-'
        'disabled]": "transparent"}, "backgroundImage": "none", "appearance": "no'
        'ne", "boxSizing": "content-box", "fontSize": "var(--font-size-2)", "line'
        'Height": "var(--line-height-2)", "letterSpacing": "var(--letter-spacing-'
        '2)", "fontWeight": "normal", "textTransform": "inherit", "textIndent": "'
        'initial", "textShadow": "inherit", "wordSpacing": "inherit", "cursor": {'
        '"default": "inherit", ":where(button)": "var(--cursor-button)", ":any-li'
        'nk": "var(--cursor-link)", "[data-disabled]": "var(--cursor-disabled)"},'
        ' "outlineStyle": {"default": "none", ":focus-visible": "solid"}, "Webkit'
        'TapHighlightColor": "transparent", "display": "inline-flex", "alignItems'
        '": "center", "justifyContent": "center", "flexShrink": 0, "userSelect": '
        '"none", "verticalAlign": "top", "fontFamily": "var(--default-font-family'
        ')", "fontStyle": "normal", "textAlign": "center", "--spinner-opacity": {'
        '"[data-disabled]": "1"}, "--base-button-classic-active-padding-top": "2p'
        'x", "--base-button-height": "var(--space-6)", "borderRadius": "max(var(-'
        '-radius-2), var(--radius-full))", "rowGap": "var(--space-1)", "columnGap'
        '": "var(--space-1)", "color": {"default": "var(--accent-a11)", "[data-di'
        'sabled]": "var(--gray-a8)"}, "outlineWidth": {":focus-visible": "2px"}, '
        '"outlineColor": {":focus-visible": "var(--focus-8)"}, "outlineOffset": {'
        '":focus-visible": "-1px"}, "height": "fit-content"} });'
    ),
    "const sx_875815e72f_c = stylex.props(sx_875815e72f.s).className;",
    (
        'const sx_9826122515 = stylex.create({ s: {"appearance": "none", "boxSizi'
        'ng": "border-box", "marginTop": "0", "marginRight": "0", "marginBottom":'
        ' "0", "marginLeft": "0", "height": "var(--toolbar-item-height)", "width"'
        ': "9rem", "paddingTop": "0", "paddingBottom": "0", "paddingLeft": "var(-'
        '-space-2)", "paddingRight": "var(--space-2)", "borderTopWidth": "0", "bo'
        'rderRightWidth": "0", "borderBottomWidth": "0", "borderLeftWidth": "0", '
        '"borderTopStyle": "none", "borderRightStyle": "none", "borderBottomStyle'
        '": "none", "borderLeftStyle": "none", "borderTopLeftRadius": "var(--radi'
        'us-2)", "borderTopRightRadius": "var(--radius-2)", "borderBottomRightRad'
        'ius": "var(--radius-2)", "borderBottomLeftRadius": "var(--radius-2)", "f'
        'ontFamily": "inherit", "fontSize": "var(--font-size-2)", "lineHeight": "'
        'var(--line-height-2)", "letterSpacing": "var(--letter-spacing-2)", "colo'
        'r": {"default": "var(--gray-12)", "[data-disabled]": "var(--gray-a11)", '
        '"::placeholder": "var(--gray-a10)"}, "backgroundColor": {"default": "var'
        '(--color-surface)", "[data-disabled]": "var(--gray-a2)"}, "boxShadow": "'
        'inset 0 0 0 1px var(--gray-a7)", "cursor": {"default": "text", "[data-di'
        'sabled]": "var(--cursor-disabled)"}, "outlineStyle": {"default": "none",'
        ' ":focus-visible": "solid"}, "outlineWidth": {":focus-visible": "2px"}, '
        '"outlineColor": {":focus-visible": "var(--focus-8)"}, "outlineOffset": {'
        '":focus-visible": "-1px"}, "opacity": {"::placeholder": 1}} });'
    ),
    "const sx_9826122515_c = stylex.props(sx_9826122515.s).className;",
    (
        'const sx_fc81d4ff5f = stylex.create({ s: {"boxSizing": "border-box", "fo'
        'ntFamily": "var(--default-font-family)", "fontSize": "var(--font-size-2)'
        '", "lineHeight": "var(--line-height-2)", "letterSpacing": "var(--letter-'
        'spacing-2)", "--pagination-item-height": "var(--space-6)", "--pagination'
        '-item-padding": "var(--space-2)", "--pagination-item-radius": "max(var(-'
        '-radius-2), var(--radius-full))", "--pagination-gap": "var(--space-1)", '
        '"--pagination-current-color": "var(--accent-a11)", "--pagination-current'
        '-background": "var(--accent-a3)", "--pagination-current-hover": "var(--a'
        'ccent-a4)", "--pagination-current-shadow": "none"} });'
    ),
    "const sx_fc81d4ff5f_c = stylex.props(sx_fc81d4ff5f.s).className;",
    (
        'const sx_5c93cdaf19 = stylex.create({ s: {"display": "flex", "alignItems'
        '": "center", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)", '
        '"height": "var(--base-menu-item-height)", "paddingLeft": "var(--base-men'
        'u-item-padding-left)", "paddingRight": "var(--base-menu-item-padding-rig'
        'ht)", "boxSizing": "border-box", "position": "relative", "outlineStyle":'
        ' "none", "outlineWidth": "medium", "outlineColor": "currentColor", "scro'
        'llMarginTop": "var(--base-menu-content-padding)", "scrollMarginBottom": '
        '"var(--base-menu-content-padding)", "userSelect": "none", "cursor": {"de'
        'fault": "var(--cursor-menu-item)", "[aria-disabled=\'true\']": "default"},'
        ' "pointerEvents": {"default": "auto", "[aria-disabled=\'true\']": "none"},'
        ' "fontSize": "var(--rx-menu-font-size)", "lineHeight": "var(--rx-menu-li'
        'ne-height)", "letterSpacing": "var(--rx-menu-letter-spacing)", "borderRa'
        'dius": "var(--rx-menu-item-radius)", "color": {"[aria-disabled=\'true\']":'
        ' "var(--gray-a8)"}, "--rx-menu-shortcut-color": {"default": "var(--gray-'
        'a11)", "[data-highlighted]": "currentColor", "[aria-disabled=\'true\']": "'
        'currentColor", "[data-open]": "currentColor"}, "--rx-menu-chevron-color"'
        ': "var(--gray-12)", "--rx-menu-check": {"default": "none", "[aria-checke'
        'd=\'true\']": "inline-flex"}, "backgroundColor": {"[data-highlighted]": "v'
        'ar(--accent-a4)", ":not([data-highlighted])[data-open]": "var(--accent-a'
        '3)"}} });'
    ),
    "const sx_5c93cdaf19_c = stylex.props(sx_5c93cdaf19.s).className;",
    (
        'const sx_06cbeb02a6 = stylex.create({ s: {"appearance": "none", "marginT'
        'op": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "b'
        'orderTopWidth": "0", "borderRightWidth": "0", "borderBottomWidth": "0", '
        '"borderLeftWidth": "0", "borderTopStyle": "none", "borderRightStyle": "n'
        'one", "borderBottomStyle": "none", "borderLeftStyle": "none", "fontFamil'
        'y": "var(--default-font-family)", "fontWeight": "var(--font-weight-regul'
        'ar)", "color": {"default": "var(--gray-12)", ":disabled": "var(--gray-a1'
        '1)", "::placeholder": "var(--gray-a10)"}, "boxSizing": "border-box", "wi'
        'dth": "100%", "resize": "vertical", "borderTopLeftRadius": "var(--radius'
        '-2)", "borderTopRightRadius": "var(--radius-2)", "borderBottomRightRadiu'
        's": "var(--radius-2)", "borderBottomLeftRadius": "var(--radius-2)", "cur'
        'sor": {"default": "text", ":disabled": "var(--cursor-disabled)"}, "outli'
        'neStyle": {"default": "none", ":focus": "solid"}, "outlineWidth": {":foc'
        'us": "2px"}, "outlineColor": {":focus": "var(--focus-8)"}, "outlineOffse'
        't": {":focus": "-1px"}, "opacity": {"::placeholder": 1}, "fontSize": "va'
        'r(--font-size-2)", "lineHeight": "var(--line-height-2)", "letterSpacing"'
        ': "var(--letter-spacing-2)", "paddingTop": "var(--space-2)", "paddingBot'
        'tom": "var(--space-2)", "paddingLeft": "var(--space-3)", "paddingRight":'
        ' "var(--space-3)", "minHeight": "var(--space-9)", "backgroundColor": {"d'
        'efault": "var(--color-surface)", ":disabled": "var(--gray-a2)"}, "boxSha'
        'dow": "inset 0 0 0 1px var(--gray-a7)"} });'
    ),
    "const sx_06cbeb02a6_c = stylex.props(sx_06cbeb02a6.s).className;",
    (
        'const sx_93817127a5 = stylex.create({ s: {"boxSizing": "border-box", "wi'
        'dth": "100%", "height": "120px", "fontFamily": "var(--default-font-famil'
        'y)", "color": "var(--gray-12)", "borderTopWidth": "1px", "borderRightWid'
        'th": "1px", "borderBottomWidth": "1px", "borderLeftWidth": "1px", "borde'
        'rTopStyle": "solid", "borderRightStyle": "solid", "borderBottomStyle": "'
        'solid", "borderLeftStyle": "solid", "borderTopColor": "var(--gray-a6)", '
        '"borderRightColor": "var(--gray-a6)", "borderBottomColor": "var(--gray-a'
        '6)", "borderLeftColor": "var(--gray-a6)", "borderTopLeftRadius": "var(--'
        'radius-3)", "borderTopRightRadius": "var(--radius-3)", "borderBottomRigh'
        'tRadius": "var(--radius-3)", "borderBottomLeftRadius": "var(--radius-3)"'
        ', "backgroundColor": "var(--color-panel-solid)", "overflowX": "hidden", '
        '"overflowY": "hidden"} });'
    ),
    "const sx_93817127a5_c = stylex.props(sx_93817127a5.s).className;",
    (
        'const sx_d006e7c59d = stylex.create({ s: {"boxSizing": "border-box", "po'
        'sition": "relative", "display": "flex", "flexDirection": "column", "rowG'
        'ap": "var(--space-3)", "columnGap": "var(--space-3)", "minWidth": "0", "'
        'fontFamily": "var(--default-font-family)", "color": "var(--gray-12)", "-'
        '-carousel-gap": "var(--space-3)", "width": "300px"} });'
    ),
    "const sx_d006e7c59d_c = stylex.props(sx_d006e7c59d.s).className;",
    (
        'const sx_811f932be8 = stylex.create({ s: {"boxSizing": "border-box", "di'
        'splay": "flex", "flexDirection": "column", "alignItems": "flex-start", "'
        'rowGap": "var(--space-3)", "columnGap": "var(--space-3)", "width": "320p'
        'x", "fontFamily": "var(--default-font-family)", "color": "var(--gray-12)'
        '"} });'
    ),
    "const sx_811f932be8_c = stylex.props(sx_811f932be8.s).className;",
    (
        'const sx_64d484eb86 = stylex.create({ s: {"boxSizing": "border-box", "po'
        'sition": "relative", "display": "grid", "gridTemplateColumns": {"default'
        '": "var(--timeline-marker-size) minmax(0, 1fr)", "[data-orientation=\'hor'
        'izontal\']": "minmax(0, 1fr)"}, "alignContent": "start", "columnGap": "va'
        'r(--space-3)", "rowGap": {"default": "0", "[data-orientation=\'horizontal'
        '\']": "var(--space-1)"}, "paddingBottom": {"default": "var(--timeline-gap'
        ')", "[data-orientation=\'horizontal\']": "0"}, "paddingRight": {"[data-ori'
        'entation=\'horizontal\']": "var(--timeline-gap)"}, "borderTopLeftRadius": '
        '"var(--radius-2)", "borderTopRightRadius": "var(--radius-2)", "borderBot'
        'tomRightRadius": "var(--radius-2)", "borderBottomLeftRadius": "var(--rad'
        'ius-2)", "outlineStyle": {"default": "none", ":focus-visible": "solid"},'
        ' "outlineWidth": {":focus-visible": "2px"}, "outlineColor": {":focus-vis'
        'ible": "var(--focus-8)"}, "outlineOffset": {":focus-visible": "2px"}, "-'
        '-rx-timeline-connector": {"default": "block", "[data-last]": "none", ":l'
        'ast-child": "none"}} });'
    ),
    "const sx_64d484eb86_c = stylex.props(sx_64d484eb86.s).className;",
    (
        'const sx_dcb24fd0d3 = stylex.create({ s: {"boxSizing": "border-box", "gr'
        'idColumn": "1", "gridRow": {"default": "1 / span 3", "[data-orientation='
        '\'horizontal\']": "1"}, "display": "flex", "alignItems": "center", "justif'
        'yContent": "center", "width": "var(--timeline-marker-size)", "height": "'
        'var(--timeline-marker-size)", "marginTop": {"default": "calc((var(--time'
        'line-title-line-height) - var(--timeline-marker-size)) / 2)", "[data-ori'
        'entation=\'horizontal\']": "0"}, "borderTopWidth": "2px", "borderRightWidt'
        'h": "2px", "borderBottomWidth": "2px", "borderLeftWidth": "2px", "border'
        'TopStyle": "solid", "borderRightStyle": "solid", "borderBottomStyle": "s'
        'olid", "borderLeftStyle": "solid", "borderTopLeftRadius": "9999px", "bor'
        'derTopRightRadius": "9999px", "borderBottomRightRadius": "9999px", "bord'
        'erBottomLeftRadius": "9999px", "fontSize": "calc(var(--timeline-marker-s'
        'ize) * 0.6)", "lineHeight": "1", "position": "relative", "zIndex": 1, "b'
        'ackgroundColor": {"default": "var(--rx-timeline-marker-fill)", "[data-co'
        'mplete]": "var(--rx-timeline-marker-done-fill)", "[data-current]": "var('
        '--rx-timeline-marker-now-fill)"}, "borderColor": {"default": "var(--rx-t'
        'imeline-marker-edge)", "[data-complete]": "var(--rx-timeline-marker-done'
        '-edge)", "[data-current]": "var(--rx-timeline-marker-now-edge)"}, "color'
        '": {"default": "var(--rx-timeline-marker-ink)", "[data-complete]": "var('
        '--rx-timeline-marker-done-ink)", "[data-current]": "var(--rx-timeline-ma'
        'rker-now-ink)"}, "boxShadow": {"default": "none", "[data-current]": "0 0'
        ' 0 3px var(--accent-a4)"}} });'
    ),
    "const sx_dcb24fd0d3_c = stylex.props(sx_dcb24fd0d3.s).className;",
    (
        'const sx_39cbd49437 = stylex.create({ s: {"display": "var(--rx-timeline-'
        'connector)", "position": "absolute", "boxSizing": "border-box", "backgro'
        'undColor": {"default": "var(--gray-a6)", "[data-complete]": "var(--accen'
        't-9)"}, "top": {"default": "calc(var(--timeline-marker-size) + var(--spa'
        'ce-1))", "[data-orientation=\'horizontal\']": "calc(var(--timeline-marker-'
        'size) / 2 - 1px)"}, "bottom": {"default": "var(--space-1)", "[data-orien'
        'tation=\'horizontal\']": "auto"}, "insetInlineStart": {"default": "calc(va'
        'r(--timeline-marker-size) / 2 - 1px)", "[data-orientation=\'horizontal\']"'
        ': "calc(var(--timeline-marker-size) + var(--space-1))"}, "insetInlineEnd'
        '": {"default": "auto", "[data-orientation=\'horizontal\']": "var(--space-1'
        ')"}, "width": {"default": "2px", "[data-orientation=\'horizontal\']": "aut'
        'o"}, "height": {"default": "auto", "[data-orientation=\'horizontal\']": "2'
        'px"}, "borderTopLeftRadius": "9999px", "borderTopRightRadius": "9999px",'
        ' "borderBottomRightRadius": "9999px", "borderBottomLeftRadius": "9999px"'
        "} });"
    ),
    "const sx_39cbd49437_c = stylex.props(sx_39cbd49437.s).className;",
    (
        'const sx_98e303aa72 = stylex.create({ s: {"boxSizing": "border-box", "gr'
        'idColumn": {"default": "2", "[data-orientation=\'horizontal\']": "1"}, "ma'
        'rginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0'
        '", "fontSize": "var(--timeline-title-font-size)", "lineHeight": "var(--t'
        'imeline-title-line-height)", "fontWeight": "var(--font-weight-medium)", '
        '"color": "var(--gray-12)"} });'
    ),
    "const sx_98e303aa72_c = stylex.props(sx_98e303aa72.s).className;",
    (
        'const sx_9f01210e99 = stylex.create({ s: {"boxSizing": "border-box", "gr'
        'idColumn": {"default": "2", "[data-orientation=\'horizontal\']": "1"}, "ma'
        'rginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0'
        '", "fontSize": "var(--timeline-text-font-size)", "lineHeight": "var(--ti'
        'meline-text-line-height)", "display": "block", "color": "var(--gray-a11)'
        '", "fontVariantNumeric": "tabular-nums"} });'
    ),
    "const sx_9f01210e99_c = stylex.props(sx_9f01210e99.s).className;",
    (
        'const sx_c9cb041e94 = stylex.create({ s: {"boxSizing": "border-box", "gr'
        'idColumn": {"default": "2", "[data-orientation=\'horizontal\']": "1"}, "ma'
        'rginTop": "var(--space-1)", "marginRight": "0", "marginBottom": "0", "ma'
        'rginLeft": "0", "fontSize": "var(--timeline-text-font-size)", "lineHeigh'
        't": "var(--timeline-text-line-height)", "color": "var(--gray-a11)"} });'
    ),
    "const sx_c9cb041e94_c = stylex.props(sx_c9cb041e94.s).className;",
    (
        'const sx_eda56bdb2e = stylex.create({ s: {"boxSizing": "border-box", "di'
        'splay": "grid", "gridTemplateColumns": "minmax(max-content, 12rem) minma'
        'x(8rem, 1fr)", "position": "relative", "overflowX": "hidden", "overflowY'
        '": "hidden", "fontFamily": "var(--default-font-family)", "color": "var(-'
        '-gray-12)", "fontSize": "var(--font-size-2)", "lineHeight": "var(--line-'
        'height-2)", "letterSpacing": "var(--letter-spacing-2)", "--waterfall-cel'
        'l-padding-x": "var(--space-3)", "--waterfall-cell-padding-y": "var(--spa'
        'ce-2)", "--waterfall-row-height": "36px", "--waterfall-bar-inset": "9px"'
        ', "--waterfall-indent": "var(--space-4)", "borderTopWidth": "1px", "bord'
        'erRightWidth": "1px", "borderBottomWidth": "1px", "borderLeftWidth": "1p'
        'x", "borderTopStyle": "solid", "borderRightStyle": "solid", "borderBotto'
        'mStyle": "solid", "borderLeftStyle": "solid", "borderColor": "color-mix('
        'in oklab, var(--gray-a5), var(--gray-6))", "borderTopLeftRadius": "var(-'
        '-radius-4)", "borderTopRightRadius": "var(--radius-4)", "borderBottomRig'
        'htRadius": "var(--radius-4)", "borderBottomLeftRadius": "var(--radius-4)'
        '", "backgroundColor": "var(--color-panel)", "backgroundClip": "padding-b'
        'ox", "--rx-waterfall-header-background": "var(--gray-a2)"} });'
    ),
    "const sx_eda56bdb2e_c = stylex.props(sx_eda56bdb2e.s).className;",
]

# What the page of the dates and times declares for its components bound to
# state.
DATES_MEMO_DECLARATIONS = [
    (
        'const sx_acdfdbaa84 = stylex.create({ s: {"display": "inline-flex", "fle'
        'xDirection": "column", "gap": "var(--rx-calendar-gap)", "boxSizing": "bo'
        'rder-box", "fontFamily": "var(--default-font-family)", "fontWeight": "va'
        'r(--font-weight-regular)", "fontStyle": "normal", "color": "var(--gray-1'
        '2)", "userSelect": "none", "WebkitTapHighlightColor": "transparent", "--'
        'rx-calendar-cell-size": "var(--space-6)", "--rx-calendar-day-radius": "m'
        'ax(var(--radius-2), var(--radius-full))", "--rx-calendar-gap": "var(--sp'
        'ace-3)", "--rx-calendar-weekday-font-size": "var(--font-size-1)", "fontS'
        'ize": "var(--font-size-2)", "lineHeight": "var(--line-height-2)", "lette'
        'rSpacing": "var(--letter-spacing-2)", "--rx-calendar-selected-background'
        '": "var(--accent-9)", "--rx-calendar-selected-hover-background": "var(--'
        'accent-10)", "--rx-calendar-selected-color": "var(--accent-contrast)", "'
        '--rx-calendar-range-background": "var(--accent-a3)", "--rx-calendar-rang'
        'e-color": "var(--accent-a11)"} });'
    ),
    "const sx_acdfdbaa84_c = stylex.props(sx_acdfdbaa84.s).className;",
    (
        'const sx_4b4ba4aacb = stylex.create({ s: {"display": "inline-flex", "fle'
        'xDirection": "column", "gap": "var(--rx-calendar-gap)", "boxSizing": "bo'
        'rder-box", "fontFamily": "var(--default-font-family)", "fontWeight": "va'
        'r(--font-weight-regular)", "fontStyle": "normal", "color": "var(--gray-1'
        '2)", "userSelect": "none", "WebkitTapHighlightColor": "transparent", "--'
        'rx-calendar-cell-size": "var(--space-5)", "--rx-calendar-day-radius": "m'
        'ax(var(--radius-1), var(--radius-full))", "--rx-calendar-gap": "var(--sp'
        'ace-2)", "--rx-calendar-weekday-font-size": "var(--font-size-1)", "fontS'
        'ize": "var(--font-size-1)", "lineHeight": "var(--line-height-1)", "lette'
        'rSpacing": "var(--letter-spacing-1)", "--rx-calendar-selected-background'
        '": "var(--accent-9)", "--rx-calendar-selected-hover-background": "var(--'
        'accent-10)", "--rx-calendar-selected-color": "var(--accent-contrast)", "'
        '--rx-calendar-range-background": "var(--accent-a3)", "--rx-calendar-rang'
        'e-color": "var(--accent-a11)"} });'
    ),
    "const sx_4b4ba4aacb_c = stylex.props(sx_4b4ba4aacb.s).className;",
    (
        'const sx_c81cadab59 = stylex.create({ s: {"display": "inline-flex", "fle'
        'xDirection": "column", "gap": "var(--rx-calendar-gap)", "boxSizing": "bo'
        'rder-box", "fontFamily": "var(--default-font-family)", "fontWeight": "va'
        'r(--font-weight-regular)", "fontStyle": "normal", "color": "var(--gray-1'
        '2)", "userSelect": "none", "WebkitTapHighlightColor": "transparent", "--'
        'rx-calendar-cell-size": "var(--space-6)", "--rx-calendar-day-radius": "m'
        'ax(var(--radius-2), var(--radius-full))", "--rx-calendar-gap": "var(--sp'
        'ace-3)", "--rx-calendar-weekday-font-size": "var(--font-size-1)", "fontS'
        'ize": "var(--font-size-2)", "lineHeight": "var(--line-height-2)", "lette'
        'rSpacing": "var(--letter-spacing-2)", "--rx-calendar-selected-background'
        '": "var(--accent-a5)", "--rx-calendar-selected-hover-background": "var(-'
        '-accent-a6)", "--rx-calendar-selected-color": "var(--accent-a12)", "--rx'
        '-calendar-range-background": "var(--accent-a3)", "--rx-calendar-range-co'
        'lor": "var(--accent-a11)"} });'
    ),
    "const sx_c81cadab59_c = stylex.props(sx_c81cadab59.s).className;",
    (
        'const sx_4c3a00b2af = stylex.create({ s: {"display": "inline-flex", "fle'
        'xDirection": "column", "rowGap": "var(--space-1)", "columnGap": "var(--s'
        'pace-1)", "boxSizing": "border-box", "fontFamily": "var(--default-font-f'
        'amily)", "fontWeight": "var(--font-weight-regular)", "fontStyle": "norma'
        'l", "color": "var(--gray-12)", "userSelect": "auto", "WebkitTapHighlight'
        'Color": "transparent", "--rx-calendar-selected-background": "var(--accen'
        't-9)", "--rx-calendar-selected-hover-background": "var(--accent-10)", "-'
        '-rx-calendar-selected-color": "var(--accent-contrast)", "--rx-calendar-r'
        'ange-background": "var(--accent-a3)", "--rx-calendar-range-color": "var('
        '--accent-a11)", "--rx-calendar-cell-size": "var(--space-6)", "--rx-calen'
        'dar-day-radius": "max(var(--radius-2), var(--radius-full))", "--rx-calen'
        'dar-gap": "var(--space-3)", "--rx-calendar-weekday-font-size": "var(--fo'
        'nt-size-1)", "fontSize": "var(--font-size-2)", "lineHeight": "var(--line'
        '-height-2)", "letterSpacing": "var(--letter-spacing-2)"} });'
    ),
    "const sx_4c3a00b2af_c = stylex.props(sx_4c3a00b2af.s).className;",
    (
        'const sx_7396ce3201 = stylex.create({ s: {"appearance": "none", "marginT'
        'op": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "b'
        'orderTopWidth": "0", "borderRightWidth": "0", "borderBottomWidth": "0", '
        '"borderLeftWidth": "0", "borderTopStyle": "none", "borderRightStyle": "n'
        'one", "borderBottomStyle": "none", "borderLeftStyle": "none", "backgroun'
        'dColor": {"default": "transparent", ":focus:not([data-type=\'literal\'])":'
        ' "var(--text-field-selection-color)", "::selection": "transparent"}, "ba'
        'ckgroundImage": "none", "boxSizing": "content-box", "color": {"default":'
        ' "inherit", "[data-type=\'literal\']": "var(--gray-a10)", ":is([data-empty'
        ']:not([data-type=\'literal\']))": "var(--gray-a10)", ":is([data-disabled],'
        ' [data-readonly])": "var(--gray-a11)", "::placeholder": "var(--gray-a10)'
        '"}, "fontFamily": "inherit", "fontSize": "inherit", "fontWeight": "norma'
        'l", "fontStyle": "normal", "lineHeight": "inherit", "letterSpacing": "in'
        'herit", "textTransform": "inherit", "wordSpacing": "inherit", "outlineSt'
        'yle": "none", "outlineWidth": "medium", "outlineColor": "currentcolor", '
        '"outlineOffset": "0", "whiteSpace": "pre", "WebkitTapHighlightColor": "t'
        'ransparent", "width": {"default": "2ch", "[data-type=\'year\']": "4ch", "['
        'data-type=\'dayPeriod\']": "3ch", "[data-type=\'literal\']": "auto"}, "paddi'
        'ngTop": "0", "paddingBottom": "0", "paddingLeft": {"default": "1px", "[d'
        'ata-type=\'literal\']": "0"}, "paddingRight": {"default": "1px", "[data-ty'
        'pe=\'literal\']": "0"}, "textAlign": "center", "fontVariantNumeric": "tabu'
        'lar-nums", "borderTopLeftRadius": "var(--radius-1)", "borderTopRightRadi'
        'us": "var(--radius-1)", "borderBottomRightRadius": "var(--radius-1)", "b'
        'orderBottomLeftRadius": "var(--radius-1)", "caretColor": "transparent", '
        '"cursor": {"default": "text", "[data-type=\'literal\']": "default", "[data'
        '-disabled]": "var(--cursor-disabled)"}, "opacity": {"::placeholder": 1}}'
        " });"
    ),
    "const sx_7396ce3201_c = stylex.props(sx_7396ce3201.s).className;",
    (
        'const sx_c6952eb378 = stylex.create({ s: {"display": "inline-flex", "ali'
        'gnItems": "center", "fontFamily": "var(--default-font-family)", "fontWei'
        'ght": "var(--font-weight-regular)", "fontStyle": "normal", "textAlign": '
        '"start", "boxSizing": "border-box", "height": "var(--text-field-height)"'
        ', "padding": "var(--text-field-border-width)", "borderRadius": "var(--te'
        'xt-field-border-radius)", "outlineWidth": {":has(> :is(input, textarea):'
        'focus)": "2px"}, "outlineStyle": {":has(> :is(input, textarea):focus)": '
        '"solid"}, "outlineColor": {":has(> :is(input, textarea):focus)": "var(--'
        'text-field-focus-color)"}, "outlineOffset": {":has(> :is(input, textarea'
        '):focus)": "-1px"}, "backgroundColor": {"default": "var(--color-surface)'
        '", "::selection": "var(--text-field-selection-color)"}, "--rx-text-field'
        '-indent": {"default": "var(--text-field-padding)", ":has(> [data-side=\'l'
        'eft\'])": "0"}, "--rx-text-field-padding-left": {"default": "var(--text-f'
        'ield-padding)", ":has(> [data-side=\'left\'])": "0"}, "--rx-text-field-pad'
        'ding-right": {"default": "var(--text-field-padding)", ":has(> [data-side'
        '=\'right\'])": "0"}, "--rx-text-field-radius-left": {"default": "calc(var('
        '--text-field-border-radius) - var(--text-field-border-width))", ":has(> '
        '[data-side=\'left\'])": "0"}, "--rx-text-field-radius-right": {"default": '
        '"calc(var(--text-field-border-radius) - var(--text-field-border-width))"'
        ', ":has(> [data-side=\'right\'])": "0"}, "--rx-text-field-slot-cursor": {"'
        'default": "text", ":has(> :is(input, textarea):is(:disabled, :read-only)'
        ':placeholder-shown)": "var(--cursor-disabled)"}, "paddingTop": "0", "pad'
        'dingBottom": "0", "paddingLeft": "var(--text-field-padding)", "paddingRi'
        'ght": "var(--text-field-padding)", "cursor": "text", "fontVariantNumeric'
        '": "tabular-nums", "whiteSpace": "nowrap", "boxShadow": {"default": "ins'
        'et 0 0 0 var(--text-field-border-width) var(--gray-a7)", ":has(> :is(inp'
        'ut, textarea):is(:disabled, :read-only))": "inset 0 0 0 var(--text-field'
        '-border-width) var(--gray-a6)", ":has(> :is(input, textarea):autofill:no'
        't(:is(:disabled, :read-only)))": "inset 0 0 0 1px var(--focus-a5), inset'
        ' 0 0 0 1px var(--gray-a5)", ":has(> :is(input, textarea)[aria-invalid=\'t'
        'rue\']:not(:is(:disabled, :read-only)))": "inset 0 0 0 1px var(--red-a8)"'
        '}, "--text-field-focus-color": {"default": "var(--focus-8)", ":has(> :is'
        '(input, textarea):is(:disabled, :read-only))": "var(--gray-8)", ":has(> '
        ":is(input, textarea)[aria-invalid='true']:not(:is(:disabled, :read-only)"
        '))": "var(--red-8)"}, "--text-field-height": "var(--space-6)", "--text-f'
        'ield-padding": "calc(var(--space-2) - var(--text-field-border-width))", '
        '"--text-field-border-radius": "max(var(--radius-2), var(--radius-full))"'
        ', "--text-field-native-icon-size": "var(--space-4)", "fontSize": "var(--'
        'font-size-2)", "letterSpacing": "var(--letter-spacing-2)", "--rx-text-fi'
        'eld-slot-gap": "var(--space-2)", "--rx-text-field-slot-padding": "var(--'
        'space-2)", "--text-field-selection-color": {"default": "var(--focus-a5)"'
        ', ":has(> :is(input, textarea):is(:disabled, :read-only))": "var(--gray-'
        'a5)"}, "--text-field-border-width": "1px", "color": "var(--gray-12)", "-'
        '-rx-text-field-slot-color": "var(--gray-a11)", "backgroundImage": {":has'
        '(> :is(input, textarea):is(:disabled, :read-only))": "linear-gradient(va'
        'r(--gray-a2), var(--gray-a2))", ":has(> :is(input, textarea):autofill:no'
        't(:is(:disabled, :read-only)))": "linear-gradient(var(--focus-a2), var(-'
        '-focus-a2))"}, "backgroundClip": "content-box"} });'
    ),
    "const sx_c6952eb378_c = stylex.props(sx_c6952eb378.s).className;",
]


# What the page of the form controls declares for the components bound to
# state: a text field, and the parts of a select.
CONTROLS_MEMO_DECLARATIONS = [
    (
        'const sx_629705dd3e = stylex.create({ s: {"display": {"default": "flex",'
        ' ":has(> input:is([hidden], [type=\'hidden\' i]))": "none"}, "alignItems":'
        ' "stretch", "fontFamily": "var(--default-font-family)", "fontWeight": "v'
        'ar(--font-weight-regular)", "fontStyle": "normal", "textAlign": "start",'
        ' "boxSizing": "border-box", "height": "var(--text-field-height)", "paddi'
        'ng": "var(--text-field-border-width)", "borderRadius": "var(--text-field'
        '-border-radius)", "outlineWidth": {":has(> :is(input, textarea):focus)":'
        ' "2px"}, "outlineStyle": {":has(> :is(input, textarea):focus)": "solid"}'
        ', "outlineColor": {":has(> :is(input, textarea):focus)": "var(--text-fie'
        'ld-focus-color)"}, "outlineOffset": {":has(> :is(input, textarea):focus)'
        '": "-1px"}, "backgroundColor": {"default": "var(--color-surface)", "::se'
        'lection": "var(--text-field-selection-color)"}, "--rx-text-field-indent"'
        ': {"default": "var(--text-field-padding)", ":has(> [data-side=\'left\'])":'
        ' "0"}, "--rx-text-field-padding-left": {"default": "var(--text-field-pad'
        'ding)", ":has(> [data-side=\'left\'])": "0"}, "--rx-text-field-padding-rig'
        'ht": {"default": "var(--text-field-padding)", ":has(> [data-side=\'right\''
        '])": "0"}, "--rx-text-field-radius-left": {"default": "calc(var(--text-f'
        'ield-border-radius) - var(--text-field-border-width))", ":has(> [data-si'
        'de=\'left\'])": "0"}, "--rx-text-field-radius-right": {"default": "calc(va'
        'r(--text-field-border-radius) - var(--text-field-border-width))", ":has('
        '> [data-side=\'right\'])": "0"}, "--rx-text-field-slot-cursor": {"default"'
        ': "text", ":has(> :is(input, textarea):is(:disabled, :read-only):placeho'
        'lder-shown)": "var(--cursor-disabled)"}, "--text-field-height": "var(--s'
        'pace-6)", "--text-field-padding": "calc(var(--space-2) - var(--text-fiel'
        'd-border-width))", "--text-field-border-radius": "max(var(--radius-2), v'
        'ar(--radius-full))", "--text-field-native-icon-size": "var(--space-4)", '
        '"fontSize": "var(--font-size-2)", "letterSpacing": "var(--letter-spacing'
        '-2)", "--rx-text-field-slot-gap": "var(--space-2)", "--rx-text-field-slo'
        't-padding": "var(--space-2)", "--text-field-selection-color": {"default"'
        ': "var(--focus-a5)", ":has(> :is(input, textarea):is(:disabled, :read-on'
        'ly))": "var(--gray-a5)"}, "--text-field-focus-color": {"default": "var(-'
        '-focus-8)", ":has(> :is(input, textarea):is(:disabled, :read-only))": "v'
        "ar(--gray-8)\", \":has(> :is(input, textarea)[aria-invalid='true']:not(:is"
        '(:disabled, :read-only)))": "var(--red-8)"}, "--text-field-border-width"'
        ': "1px", "color": "var(--gray-12)", "--rx-text-field-slot-color": "var(-'
        '-gray-a11)", "boxShadow": {"default": "inset 0 0 0 var(--text-field-bord'
        'er-width) var(--gray-a7)", ":has(> :is(input, textarea):is(:disabled, :r'
        'ead-only))": "inset 0 0 0 var(--text-field-border-width) var(--gray-a6)"'
        ', ":has(> :is(input, textarea):autofill:not(:is(:disabled, :read-only)))'
        '": "inset 0 0 0 1px var(--focus-a5), inset 0 0 0 1px var(--gray-a5)", ":'
        "has(> :is(input, textarea)[aria-invalid='true']:not(:is(:disabled, :read"
        '-only)))": "inset 0 0 0 1px var(--red-a8)"}, "backgroundImage": {":has(>'
        ' :is(input, textarea):is(:disabled, :read-only))": "linear-gradient(var('
        '--gray-a2), var(--gray-a2))", ":has(> :is(input, textarea):autofill:not('
        ':is(:disabled, :read-only)))": "linear-gradient(var(--focus-a2), var(--f'
        'ocus-a2))"}, "backgroundClip": "content-box"} });'
    ),
    "const sx_629705dd3e_c = stylex.props(sx_629705dd3e.s).className;",
    (
        'const sx_345c25de08 = stylex.create({ s: {"appearance": {"default": "non'
        'e", "[type=\'number\']": "textfield", "::-webkit-inner-spin-button": "none'
        '", "::-webkit-search-cancel-button": "none"}, "marginTop": "0", "marginR'
        'ight": {"default": "0", "::-webkit-calendar-picker-indicator": "calc(var'
        '(--space-1) * -1)"}, "marginBottom": "0", "marginLeft": {"default": "0",'
        ' "::-webkit-calendar-picker-indicator": {"default": "var(--space-1)", "['
        'type=\'time\']": "0"}}, "borderTopWidth": "0", "borderRightWidth": "0", "b'
        'orderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyle": "none"'
        ', "borderRightStyle": "none", "borderBottomStyle": "none", "borderLeftSt'
        'yle": "none", "backgroundColor": {"default": "transparent", "::selection'
        '": "var(--text-field-selection-color)"}, "backgroundImage": "none", "box'
        'Sizing": {"default": "border-box", "::-webkit-calendar-picker-indicator"'
        ': "content-box"}, "color": {"default": "inherit", ":is(:disabled, :read-'
        'only)": "var(--gray-a11)", "::placeholder": "var(--gray-a10)"}, "fontFam'
        'ily": "inherit", "fontSize": "inherit", "fontWeight": "normal", "fontSty'
        'le": "normal", "lineHeight": "inherit", "letterSpacing": "inherit", "tex'
        'tTransform": "inherit", "wordSpacing": "inherit", "outlineStyle": "none"'
        ', "outlineWidth": "medium", "outlineColor": "currentcolor", "outlineOffs'
        'et": "0", "whiteSpace": "pre-wrap", "WebkitTapHighlightColor": "transpar'
        'ent", "cursor": {"default": "text", ":is(:disabled, :read-only):placehol'
        'der-shown": "var(--cursor-disabled)"}, "WebkitTextFillColor": {":is(:dis'
        'abled, :read-only)": "var(--gray-a11)", ":autofill": "var(--gray-12)"}, '
        '"width": {"default": "100%", "::-webkit-calendar-picker-indicator": "var'
        '(--text-field-native-icon-size)"}, "display": "flex", "alignItems": "cen'
        'ter", "textAlign": "inherit", "borderRadius": {"::-webkit-calendar-picke'
        'r-indicator": "calc(var(--text-field-border-radius) - 2px)"}, "borderTop'
        'LeftRadius": "var(--rx-text-field-radius-left)", "borderBottomLeftRadius'
        '": "var(--rx-text-field-radius-left)", "borderTopRightRadius": "var(--rx'
        '-text-field-radius-right)", "borderBottomRightRadius": "var(--rx-text-fi'
        'eld-radius-right)", "textIndent": {"default": "var(--rx-text-field-inden'
        "t)\", \":is([type='date'], [type='datetime-local'], [type='time'], [type='"
        'week\'], [type=\'month\'])": "0"}, "paddingTop": {"default": "0", "::-webki'
        't-calendar-picker-indicator": "var(--space-1)"}, "paddingLeft": {"defaul'
        "t\": \"0\", \":is([type='date'], [type='datetime-local'], [type='time'], [ty"
        "pe='week'], [type='month'])\": \"var(--rx-text-field-padding-left)\", \"::-w"
        'ebkit-calendar-picker-indicator": "var(--space-1)"}, "paddingRight": {"d'
        "efault\": \"0\", \":is([type='date'], [type='datetime-local'], [type='time']"
        ", [type='week'], [type='month'])\": \"var(--rx-text-field-padding-right)\","
        ' "::-webkit-calendar-picker-indicator": "var(--space-1)"}, "height": {":'
        ':-webkit-calendar-picker-indicator": "var(--text-field-native-icon-size)'
        '"}, "paddingBottom": {"default": "0.5px", "::-webkit-calendar-picker-ind'
        'icator": "var(--space-1)"}, "backgroundClip": {":autofill": "text"}, "us'
        'erSelect": {"::placeholder": "none"}, "opacity": {"::placeholder": {"def'
        'ault": 1, ":is(:disabled, :read-only)": 0.5}}} });'
    ),
    "const sx_345c25de08_c = stylex.props(sx_345c25de08.s).className;",
    'const sx_5073704993 = stylex.create({ s: {"width": "100%"} });',
    "const sx_5073704993_c = stylex.props(sx_5073704993.s).className;",
    # What the radio groups of the rows of a list render: their items that run
    # hooks of their own render in components of their own.
    'const sx_8f60d95144 = stylex.create({ s: {"appearance": "none", "marginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "paddingTop": "0", "paddingRight": "0", "paddingBottom": "0", "paddingLeft": "0", "borderTopWidth": "0", "borderRightWidth": "0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyle": "none", "borderRightStyle": "none", "borderBottomStyle": "none", "borderLeftStyle": "none", "backgroundColor": {"default": "transparent", "::before": {"default": "var(--color-surface)", ":checked:not(:disabled)": "var(--accent-indicator)", ":disabled": "var(--gray-a3)"}, "::after": {"default": "var(--accent-contrast)", ":disabled": "var(--gray-a8)"}}, "backgroundImage": {"default": "none", "::before": {"default": "none", ":checked:not(:disabled)": "linear-gradient(to bottom, var(--white-a3), transparent, var(--black-a3))"}}, "boxSizing": "border-box", "color": "inherit", "fontSize": "inherit", "lineHeight": "inherit", "letterSpacing": "inherit", "fontWeight": "normal", "fontStyle": "normal", "textIndent": "initial", "outlineStyle": {"default": "none", "::before": {":focus-visible": "solid"}}, "outlineWidth": {"default": "medium", "::before": {":focus-visible": "2px"}}, "outlineColor": {"default": "currentcolor", "::before": {":focus-visible": "var(--focus-8)"}}, "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}}, "WebkitTapHighlightColor": "transparent", "position": {"default": "relative", "::after": "absolute"}, "display": {"default": "inline-flex", "::before": "block"}, "alignItems": "center", "justifyContent": "center", "verticalAlign": "top", "flexShrink": 0, "cursor": {"default": "var(--cursor-radio)", ":disabled": "var(--cursor-disabled)"}, "height": {"default": "var(--line-height, var(--radio-size))", "::before": "var(--radio-size)", "::after": "var(--radio-size)"}, "content": {"::before": "\'\'", "::after": {":checked": "\'\'"}}, "width": {"::before": "var(--radio-size)", "::after": "var(--radio-size)"}, "borderTopLeftRadius": {"::before": "100%", "::after": "100%"}, "borderTopRightRadius": {"::before": "100%", "::after": "100%"}, "borderBottomRightRadius": {"::before": "100%", "::after": "100%"}, "borderBottomLeftRadius": {"::before": "100%", "::after": "100%"}, "pointerEvents": {"::after": "none"}, "transform": {"::after": "scale(0.4)"}, "--radio-size": "var(--space-4)", "boxShadow": {"::before": {"default": "inset 0 0 0 1px var(--gray-7), var(--shadow-1)", ":checked:not(:disabled)": "inset 0 0.5px 0.5px var(--white-a4), inset 0 -0.5px 0.5px var(--black-a4)", ":disabled": "var(--shadow-1)"}}} });',
    "const sx_8f60d95144_c = stylex.props(sx_8f60d95144.s).className;",
    'const sx_8e51139181 = stylex.create({ s: {"appearance": "none", "position": "absolute", "top": "0", "right": "0", "bottom": "0", "left": "0", "marginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "opacity": 0, "pointerEvents": "none"} });',
    "const sx_8e51139181_c = stylex.props(sx_8e51139181.s).className;",
    'const sx_a088d40a93 = stylex.create({ s: {"boxSizing": "border-box", "display": "flex", "flexDirection": "column", "rowGap": "var(--space-1)", "columnGap": "var(--space-1)"} });',
    "const sx_a088d40a93_c = stylex.props(sx_a088d40a93.s).className;",
    'const sx_9da8de0129 = stylex.create({ s: {"boxSizing": "border-box", "display": "flex", "justifyContent": "flex-start", "flexDirection": "row", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)"} });',
    "const sx_9da8de0129_c = stylex.props(sx_9da8de0129.s).className;",
    'const sx_d1083f6dbf = stylex.create({ s: {"marginTop": "0", "marginRight": "0", "marginBottom": "0", "marginLeft": "0", "lineHeight": "var(--line-height, var(--default-line-height))", "letterSpacing": "var(--letter-spacing, inherit)", "fontSize": "var(--font-size-2)", "--line-height": "var(--line-height-2)", "--letter-spacing": "var(--letter-spacing-2)", "WebkitTapHighlightColor": {"@media (pointer: coarse)": "transparent"}, "outlineWidth": {"@media (pointer: coarse)": {":active": "0.75em"}}, "outlineStyle": {"@media (pointer: coarse)": {":active": "solid"}}, "outlineColor": {"@media (pointer: coarse)": {":active": "var(--gray-a4)"}}, "outlineOffset": {"@media (pointer: coarse)": {":active": "-0.6em"}}} });',
    "const sx_d1083f6dbf_c = stylex.props(sx_d1083f6dbf.s).className;",
    'const sx_1362d43b5f = stylex.create({ s: {"boxSizing": "border-box", "display": "flex", "justifyContent": "flex-start", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)"} });',
    "const sx_1362d43b5f_c = stylex.props(sx_1362d43b5f.s).className;",
    'const sx_a11baf901a = stylex.create({ s: {"boxSizing": "border-box", "display": "grid", "alignItems": "stretch", "justifyContent": "flex-start", "gridTemplateColumns": "repeat(auto-fit, minmax(160px, 1fr))", "gridTemplateRows": "none", "rowGap": "var(--space-4)", "columnGap": "var(--space-4)", "lineHeight": "var(--line-height)", "letterSpacing": "var(--letter-spacing)", "cursor": "default", "fontSize": "var(--font-size-2)", "--line-height": "var(--line-height-2)", "--letter-spacing": "var(--letter-spacing-2)", "--radio-cards-item-padding-x": "var(--space-4)", "--radio-cards-item-padding-y": "calc(var(--space-4) * 0.875)", "--radio-cards-item-border-radius": "var(--radius-3)"} });',
    "const sx_a11baf901a_c = stylex.props(sx_a11baf901a.s).className;",
    'const sx_a4bbfb9e0c = stylex.create({ s: {"display": "flex", "alignItems": "center", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)", "position": {"default": "relative", "::before": "absolute", "::after": "absolute"}, "overflowX": "hidden", "overflowY": "hidden", "borderRadius": {"default": "var(--radio-cards-item-border-radius)", "::before": "calc(var(--radio-cards-item-border-radius) - 1px)", "::after": "calc(var(--radio-cards-item-border-radius) - 1px)"}, "fontFamily": "var(--default-font-family)", "fontStyle": "normal", "textAlign": "start", "paddingTop": "var(--radio-cards-item-padding-y)", "paddingRight": "var(--radio-cards-item-padding-x)", "paddingBottom": "var(--radio-cards-item-padding-y)", "paddingLeft": "var(--radio-cards-item-padding-x)", "boxSizing": "border-box", "contain": "paint", "--inset-border-width": "1px", "--inset-border-radius": "var(--radio-cards-item-border-radius)", "--inset-padding-top": "calc(var(--radio-cards-item-padding-y) - 1px)", "--inset-padding-right": "calc(var(--radio-cards-item-padding-x) - 1px)", "--inset-padding-bottom": "calc(var(--radio-cards-item-padding-y) - 1px)", "--inset-padding-left": "calc(var(--radio-cards-item-padding-x) - 1px)", "WebkitTapHighlightColor": "transparent", "cursor": {"default": "var(--cursor-button)", ":has(:disabled)": "var(--cursor-disabled)"}, "justifyContent": "center", "color": {"default": "inherit", ":has(:disabled)": "var(--gray-a9)"}, "borderTopWidth": "0", "borderRightWidth": "0", "borderBottomWidth": "0", "borderLeftWidth": "0", "borderTopStyle": "none", "borderRightStyle": "none", "borderBottomStyle": "none", "borderLeftStyle": "none", "content": {"::before": "\'\'", "::after": "\'\'"}, "pointerEvents": {"::before": "none", "::after": "none"}, "transitionProperty": {"::before": "inherit", "::after": "inherit"}, "transitionDuration": {"::before": "inherit", "::after": "inherit"}, "transitionTimingFunction": {"::before": "inherit", "::after": "inherit"}, "transitionDelay": {"::before": "inherit", "::after": "inherit"}, "top": {"::before": "1px", "::after": "1px"}, "right": {"::before": "1px", "::after": "1px"}, "bottom": {"::before": "1px", "::after": "1px"}, "left": {"::before": "1px", "::after": "1px"}, "zIndex": {"::before": -1}, "backgroundColor": {"::before": "var(--color-surface)"}, "backgroundImage": {"::before": {":has(:checked):has(:focus-visible)": "linear-gradient(var(--focus-a3), var(--focus-a3))", ":has(:disabled)": "linear-gradient(var(--gray-a2), var(--gray-a2))"}}, "outlineOffset": {"::after": "-1px"}, "outlineStyle": {"::after": {":has(:checked)": "solid", ":has(:focus-visible)": "solid"}}, "outlineWidth": {"::after": {":has(:checked)": "2px", ":has(:focus-visible)": "2px"}}, "outlineColor": {"::after": {":has(:checked):not(:has(:focus-visible), :has(:disabled))": "var(--accent-indicator)", ":has(:focus-visible):not(:has(:checked))": "var(--focus-8)", ":has(:checked):has(:focus-visible)": "var(--focus-10)", ":has(:disabled)": "var(--gray-8)"}}, "boxShadow": {"::after": {"default": "0 0 0 1px color-mix(in oklab, var(--gray-a5), var(--gray-5) 25%)", "@media (hover: hover)": {":hover:not(:has(:checked), :has(:disabled))": "0 0 0 1px color-mix(in oklab, var(--gray-a7), var(--gray-7) 25%)"}}}} });',
    "const sx_a4bbfb9e0c_c = stylex.props(sx_a4bbfb9e0c.s).className;",
]


def UIComponentsApp(radix: bool = False):
    """An app with a page for each thing the rx.ui tests look at.

    Args:
        radix: Whether the app also has Radix Themes and its components.
    """
    import asyncio
    import datetime
    import json
    from pathlib import Path
    from typing import Any, ClassVar, Literal

    from reflex_components_ui import _radix_tokens
    from reflex_components_ui.base import UIComponent
    from reflex_components_ui.event import ChangeDetails
    from reflex_components_ui.style import ComponentStyles, unchecked

    import reflex as rx

    tokens = rx.ui.tokens

    class StyleState(rx.State):
        """What the styles of the styled page are bound to."""

        width: rx.Field[str] = rx.field("100px")
        tone: rx.Field[str] = rx.field("calm")

        @rx.event
        def change(self):
            """Change every value a style is bound to."""
            self.width = "200px"
            self.tone = "loud"

    class Tone(UIComponent):
        """An element whose look a prop selects."""

        styles: ClassVar[ComponentStyles] = {
            "base": {"color": "rgb(0, 0, 255)", "padding": "1px"},
            "variants": {
                "tone": {
                    "calm": {"background_color": "rgb(0, 128, 0)"},
                    "loud": {
                        "background_color": "rgb(255, 0, 0)",
                        "color": "rgb(255, 255, 255)",
                    },
                },
            },
        }

        # Which look the element has.
        tone: rx.Var[Literal["calm", "loud"]]

    class Chip(UIComponent):
        """An element with a color of its own."""

        styles: ClassVar[ComponentStyles] = {
            "base": {
                "background_color": tokens.accent[9],
                "outline_color": tokens.focus[8],
            },
        }

        # The accent color of the element.
        color_scheme: rx.Var[str]

    def index():
        return rx.el.main(
            rx.ui.box("plain", id="plain"),
            rx.ui.box("styled", id="styled", style={"padding": "4px"}),
            rx.ui.box(
                "utility", id="utility", style={"padding": "4px"}, class_name="p-8"
            ),
            rx.ui.box(
                "unlayered",
                id="unlayered",
                style={"padding": "4px"},
                class_name="p-8 unlayered",
            ),
        )

    def literal():
        return rx.ui.box("literal", id="literal", style={"padding": "6px"})

    def probe(name: str):
        # Each style reads a token through a property that takes its value.
        return rx.ui.box(
            name,
            id=name,
            style={
                "color": tokens.accent[11],
                "background_color": tokens.gray[2],
                "border_top_left_radius": tokens.radius[3],
                "padding_top": tokens.space[4],
                "font_size": tokens.font_size[2],
            },
        )

    def theme():
        return rx.el.main(
            probe("root-probe"),
            rx.ui.theme(
                probe("nested-probe"),
                rx.el.div(
                    probe("popover-probe"),
                    id="popover",
                    custom_attrs={"popover": "auto"},
                ),
                accent_color="red",
                radius="full",
                scaling="110%",
                appearance="dark",
                id="nested",
            ),
            probe("after-probe"),
            Chip.create("theme", id="chip-theme"),
            Chip.create("red", id="chip-red", color_scheme="red"),
            Chip.create("gray", id="chip-gray", color_scheme="gray"),
            rx.el.button("toggle", id="toggle", on_click=rx.toggle_color_mode),
        )

    # The themes the sweep compares with Radix Themes: every accent with the
    # gray that matches it and every gray, in both appearances, then every
    # radius, scaling and panel background. Each sets every option, as a
    # nested theme of Radix Themes inherits from the Radix theme of the app
    # and one of rx.ui from the rx.ui one. A gray is given an appearance
    # because Radix Themes has no rule for the plain gray: without the class
    # of an appearance, its nested theme keeps the gray around it.
    defaults = {
        "accent_color": "indigo",
        "gray_color": "auto",
        "radius": "medium",
        "scaling": "100%",
        "panel_background": "translucent",
    }
    variations = [
        {"accent_color": accent, "appearance": appearance}
        for accent in _radix_tokens.ACCENT_THEMES
        for appearance in ("light", "dark")
    ]
    variations += [
        {"gray_color": gray, "appearance": appearance}
        for gray in _radix_tokens.GRAY_THEMES
        for appearance in ("light", "dark")
    ]
    variations += [{"radius": radius} for radius in _radix_tokens.RADIUS_THEMES]
    variations += [{"scaling": scaling} for scaling in _radix_tokens.SCALING_THEMES]
    variations += [
        {"panel_background": panel} for panel in _radix_tokens.PANEL_BACKGROUND_THEMES
    ]
    configs: list[dict[str, Any]] = [
        {**defaults, **variation} for variation in variations
    ]

    def sweep():
        themes = []
        for index, config in enumerate(configs):
            label = {"data-sweep": json.dumps(config)}
            themes.append(rx.ui.theme(id=f"ui-{index}", custom_attrs=label, **config))
            if radix:
                # Reflex keeps the appearance of an `rx.theme` for the color
                # mode of the app. Radix Themes selects on the class, and gives
                # a theme with an appearance its background.
                options: dict[str, Any] = {
                    k: v for k, v in config.items() if k != "appearance"
                }
                if "appearance" in config:
                    options.update(class_name=config["appearance"], has_background=True)
                themes.append(
                    rx.theme(id=f"radix-{index}", custom_attrs=label, **options)
                )
        # The tokens no theme defines are on a page through what uses them: a
        # step of a color scale is declared by a style that reads it.
        uses = rx.ui.box(
            style=unchecked({
                "cursor": tokens.cursor.button,
                **{
                    f"--white-probe-{step}": tokens.white.a[step]  # pyright: ignore[reportArgumentType]
                    for step in range(1, 13)
                },
            })
        )
        return rx.el.main(*themes, uses)

    def buttons():
        return rx.fragment(
            rx.button("accent"),
            rx.button("green", color_scheme="green", variant="soft"),
        )

    def mixed():
        return rx.el.main(
            rx.button("radix", id="radix-button"),
            probe("ui-box"),
            # Beside Radix Themes a theme with an appearance names its gray:
            # the Radix stylesheet sets the plain gray wherever the class of
            # an appearance is.
            rx.ui.theme(
                buttons(),
                accent_color="red",
                gray_color="slate",
                appearance="dark",
                id="ui-dark",
            ),
            rx.theme(
                buttons(),
                accent_color="red",
                gray_color="slate",
                class_name="dark",
                has_background=True,
                id="radix-dark",
            ),
        )

    def styled():
        return rx.el.main(
            rx.ui.box("var", id="var", width=StyleState.width),
            rx.ui.box(
                "hover",
                id="hover",
                style={"color": "rgb(0, 0, 0)", "_hover": {"color": "rgb(255, 0, 0)"}},
            ),
            rx.ui.box("responsive", id="responsive", margin_top=["2px", "6px"]),
            Tone.create("tone", id="tone", tone=StyleState.tone),
            Tone.create("loud", id="loud", tone="loud"),
            rx.el.button("change", id="change", on_click=StyleState.change),
            *[
                rx.ui.box(
                    f"row {index}",
                    class_name="row",
                    style={"padding": "3px", "_hover": {"opacity": 0.5}},
                )
                for index in range(100)
            ],
        )

    assets = Path.cwd() / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "unlayered.css").write_text(".unlayered { padding: 2px }")

    def wave():
        return rx.el.main(
            rx.ui.center(
                rx.ui.text("middle", id="middle"),
                id="center",
                style={"height": "200px"},
            ),
            rx.ui.vstack(rx.ui.box("one"), rx.ui.box("two"), id="vstack"),
            rx.ui.heading(
                "Title", size=rx.breakpoints(initial="2", md="8"), id="heading"
            ),
            rx.ui.text(
                "See ",
                rx.ui.link("the styled page", href="/styled", id="link"),
                color_scheme="ruby",
                id="colored",
            ),
            # The child is bound to state, and stays the element all the same.
            rx.ui.flex(
                rx.ui.text(StyleState.tone, size="5", id="slot"),
                as_child=True,
                direction="column",
            ),
            rx.ui.separator(id="separator"),
        )

    class ActionState(rx.State):
        """What the display and action components are bound to."""

        busy: rx.Field[bool] = rx.field(False)
        initials: rx.Field[str] = rx.field("A")

        @rx.event
        def start(self):
            """Start loading."""
            self.busy = True
            self.initials = "AB"

        @rx.event
        def finish(self):
            """Stop loading."""
            self.busy = False

    def actions():
        table = rx.ui.table
        return rx.el.main(
            # Loading bound to state, a color and a radius of its own.
            rx.ui.button(
                "Save",
                id="save",
                loading=ActionState.busy,
                on_click=ActionState.start,
                color_scheme="red",
                radius="full",
            ),
            rx.ui.button("Done", id="done", on_click=ActionState.finish),
            # The style a class adds when an app is compiled.
            rx.ui.icon_button(rx.el.span("+"), id="add", variant="ghost", size="1"),
            rx.ui.spinner(id="spinner"),
            rx.ui.skeleton("1,204 euros", id="skeleton"),
            # What differs between the appearances and is no color.
            rx.ui.button("Light", variant="classic", id="classic-light"),
            rx.ui.theme(
                rx.ui.button("Dark", variant="classic", id="classic-dark"),
                appearance="dark",
            ),
            rx.ui.card(
                rx.ui.inset(rx.el.div("edge", id="edge"), side="top", id="inset"),
                rx.ui.badge("Paid", color_scheme="green", id="badge"),
                rx.ui.callout("Saved.", id="callout"),
                rx.ui.progress(value=40, id="progress"),
                id="card",
                size="2",
            ),
            rx.ui.avatar(fallback="AB", id="initials"),
            rx.ui.avatar(fallback=ActionState.initials, size="4", id="bound"),
            rx.el.div(rx.ui.avatar(src="/missing.png", fallback="CD"), id="broken"),
            rx.ui.box(
                rx.ui.scroll_area(rx.ui.box(height="400px"), id="area"),
                height="100px",
            ),
            table.root(
                table.header(table.row(table.column_header_cell("Name", id="th"))),
                table.body(table.row(table.cell("Ada", id="td"))),
                variant="surface",
                id="table",
            ),
            rx.ui.data_list.root(
                rx.ui.data_list.item(
                    rx.ui.data_list.label("Name", id="dt"),
                    rx.ui.data_list.value("Ada", id="dd"),
                ),
            ),
        )

    class ControlState(rx.State):
        """What the form controls are bound to."""

        name: rx.Field[str] = rx.field("Ada")
        plan: rx.Field[str] = rx.field("Free")
        billing: rx.Field[str] = rx.field("")
        submitted: rx.Field[dict[str, Any]] = rx.field(default_factory=dict)

        @rx.event
        def set_name(self, name: str):
            """Follow the text field.

            Args:
                name: What it holds.
            """
            self.name = name

        @rx.event
        def set_plan(self, plan: str):
            """Follow the select.

            Args:
                plan: The chosen option.
            """
            self.plan = plan

        @rx.event
        def set_billing(self, billing: str):
            """Follow the select that starts with nothing chosen.

            Args:
                billing: The chosen option.
            """
            self.billing = billing

        @rx.event
        def submit(self, data: dict[str, Any]):
            """Keep what the form submitted.

            Args:
                data: The values of the form.
            """
            self.submitted = data

    def controls():
        cards, boxes = rx.ui.radio_cards, rx.ui.checkbox_cards
        return rx.el.main(
            # Controls the app marks invalid, which ring red.
            rx.ui.input(aria_invalid=True, id="invalid-email"),
            rx.ui.text_area(aria_invalid=True, id="invalid-notes"),
            rx.ui.select.root(
                rx.ui.select.trigger(
                    aria_invalid=True, aria_label="Plan", id="invalid-plan"
                ),
                rx.ui.select.content(rx.ui.select.item("Free", value="free")),
            ),
            # A segmented control of five items in a box as wide as the screen.
            rx.el.div(
                rx.ui.segmented_control.root(
                    rx.ui.segmented_control.item("Today", value="1"),
                    rx.ui.segmented_control.item("7 days", value="7"),
                    rx.ui.segmented_control.item("30 days", value="30"),
                    rx.ui.segmented_control.item("90 days", value="90"),
                    rx.ui.segmented_control.item("All time", value="all"),
                    default_value="7",
                    size="1",
                    id="periods",
                ),
                id="periods-box",
            ),
            # A group named for assistive technology, whose items are labels.
            rx.ui.radio_group.root(
                rx.ui.radio_group.item("Standard", value="standard"),
                rx.ui.radio_group.item("Express", value="express"),
                default_value="standard",
                direction="row",
                spacing="4",
                aria_label="Shipping speed",
                id="shipping",
            ),
            rx.ui.checkbox_group.root(
                rx.ui.checkbox_group.item("SMS", value="sms"),
                aria_label="Notifications",
                id="notify",
            ),
            rx.ui.form.root(
                # A text field and a select bound to state.
                rx.ui.input(
                    name="name",
                    value=ControlState.name,
                    on_change=ControlState.set_name,
                    id="name",
                ),
                rx.ui.select(
                    ["Free", "Pro"],
                    name="plan",
                    value=ControlState.plan,
                    on_change=ControlState.set_plan,
                    aria_label="Plan",
                    id="plan",
                ),
                # A select whose state chooses nothing shows its placeholder.
                rx.ui.select(
                    ["Monthly", "Yearly"],
                    placeholder="Billing",
                    value=ControlState.billing,
                    on_change=ControlState.set_billing,
                    aria_label="Billing",
                    id="billing",
                ),
                rx.el.span(ControlState.billing, id="billing-value"),
                rx.ui.text_area(name="notes", default_value="None", id="notes"),
                rx.ui.checkbox("Agree", name="agree", default_checked=True, id="agree"),
                # The label that the error of a switch given text names.
                rx.ui.text(
                    rx.ui.flex(
                        rx.ui.switch(name="alerts", id="alerts"), "Alerts", spacing="2"
                    ),
                    as_="label",
                ),
                rx.ui.radio(["a", "b"], name="letter", default_value="b"),
                rx.ui.checkbox_group.root(
                    rx.ui.checkbox_group.item("Ham", value="ham"),
                    rx.ui.checkbox_group.item("Egg", value="egg"),
                    name="toppings",
                    default_value=["egg"],
                ),
                cards.root(
                    cards.item("S", value="s"),
                    cards.item("M", value="m"),
                    name="size",
                    default_value="m",
                ),
                boxes.root(boxes.item("Gift", value="gift"), name="extras"),
                rx.ui.segmented_control.root(
                    rx.ui.segmented_control.item("List", value="list"),
                    rx.ui.segmented_control.item("Grid", value="grid"),
                    default_value="grid",
                    id="view",
                ),
                rx.ui.slider(name="volume", default_value=[30], id="volume"),
                rx.el.button("Send", id="send"),
                on_submit=ControlState.submit,
                id="form",
            ),
            # A group with no name for each row of a list: a choice in one row
            # leaves the others as they are.
            # Groups whose item runs a hook of its own, which renders apart
            # from its group, in a list and on its own.
            rx.foreach(
                ["one", "two"],
                lambda row: rx.el.div(
                    rx.ui.radio(["Yes", "No"]),
                    cards.root(
                        cards.item("Tea", value="tea"), cards.item("Milk", value="milk")
                    ),
                    rx.ui.radio.root(
                        rx.ui.radio.item(value="up", on_mount=rx.console_log(row)),
                        rx.ui.radio.item(value="down"),
                    ),
                    cards.root(
                        cards.item("Hot", value="hot", on_mount=rx.console_log(row)),
                        cards.item("Iced", value="iced"),
                    ),
                    # A loop of items inside the group, each with a hook.
                    rx.ui.radio.root(
                        rx.foreach(
                            ["x", "y"],
                            lambda option: rx.ui.radio.item(
                                value=option, on_mount=rx.console_log(option)
                            ),
                        )
                    ),
                    id="row-" + row,
                ),
            ),
            rx.el.div(
                rx.ui.radio.root(
                    rx.ui.radio.item(value="up", on_mount=rx.console_log("alone")),
                    rx.ui.radio.item(value="down"),
                ),
                id="row-alone",
            ),
            # Fields, accordion items and menu checkbox items for each row of
            # a list, given no id or value: each row has its own.
            rx.ui.form.root(
                rx.foreach(
                    ["one", "two"],
                    lambda row: rx.ui.form.field(
                        rx.ui.form.label("Email " + row),
                        rx.ui.form.control(rx.el.input(required=True)),
                        rx.ui.form.message("Needed " + row, match="valueMissing"),
                        name="email-" + row,
                    ),
                ),
                # A control bound to state renders through a debounce input.
                rx.ui.form.field(
                    rx.ui.form.label("Nickname"),
                    rx.ui.form.control(
                        rx.ui.input(
                            value=ControlState.name, on_change=ControlState.set_name
                        )
                    ),
                    name="nickname",
                ),
                rx.el.button("Check", id="check"),
                id="rows-form",
            ),
            rx.ui.accordion.root(
                rx.foreach(
                    ["Ships", "Returns"],
                    lambda topic: rx.ui.accordion.item(
                        header=topic, content="About " + topic
                    ),
                ),
                type="multiple",
                id="topics",
            ),
            rx.ui.context_menu.root(
                rx.ui.context_menu.trigger(rx.el.div("Views", id="views")),
                rx.ui.context_menu.content(
                    rx.foreach(
                        ["Grid", "Rulers"],
                        lambda view: rx.ui.context_menu.checkbox(view),
                    ),
                ),
            ),
            # Typing waits for the page to be hydrated.
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
            rx.el.span(ControlState.name, id="name-value"),
            rx.el.span(ControlState.submitted.to_string(), id="submitted"),
        )

    def overlays():
        tabs = rx.ui.tabs
        return rx.el.main(
            # Panels an app lays out: the one that is not selected stays hidden.
            tabs.root(
                tabs.list(
                    tabs.trigger("First", value="first"),
                    tabs.trigger("Second", value="second"),
                ),
                tabs.content("One", value="first", display="flex", id="first-panel"),
                tabs.content("Two", value="second", display="flex", id="second-panel"),
                default_value="first",
            ),
            # An accordion of several open items, and one whose open item stays.
            rx.ui.accordion.root(
                rx.ui.accordion.item(header="Shipping", content="Two days."),
                rx.ui.accordion.item(header="Returns", content="Thirty days."),
                type="multiple",
                id="faq",
            ),
            rx.ui.accordion.root(
                rx.ui.accordion.item(header="Plan", content="Free.", value="plan"),
                rx.ui.accordion.item(header="Seats", content="Five.", value="seats"),
                default_value="plan",
                id="account",
            ),
            # A drawer from the right, a panel of its own.
            rx.ui.drawer.root(
                rx.ui.drawer.trigger(rx.ui.button("Filters")),
                rx.ui.drawer.portal(
                    rx.ui.drawer.overlay(),
                    rx.ui.drawer.content(
                        # Named for a screen reader, with no title shown.
                        rx.ui.visually_hidden(
                            rx.ui.drawer.title("Filters"), id="filters-title"
                        ),
                        rx.ui.drawer.close(rx.ui.button("Apply")),
                        id="filters",
                    ),
                ),
                direction="right",
            ),
            # A dialog that starts open, and one for each row of a list.
            rx.ui.dialog.root(
                rx.ui.dialog.content(
                    rx.ui.dialog.title("Welcome"),
                    rx.ui.dialog.close(rx.ui.button("Start", id="start")),
                    id="welcome",
                ),
                default_open=True,
            ),
            rx.foreach(
                ["ada", "bob"],
                lambda name: rx.ui.dialog.root(
                    rx.ui.dialog.trigger(rx.ui.button(name)),
                    rx.ui.dialog.content(
                        rx.ui.dialog.title("Edit ", name),
                        rx.ui.dialog.close(rx.ui.button("Done")),
                    ),
                ),
            ),
            # A popover for each row of a list: each trigger opens its own.
            rx.foreach(
                ["cut", "dye"],
                lambda name: rx.ui.popover.root(
                    rx.ui.popover.trigger(rx.ui.button("About ", name)),
                    rx.ui.popover.content(
                        "All about ",
                        name,
                        rx.ui.popover.close(rx.ui.button("Got it")),
                    ),
                ),
            ),
            # A menu for each row of a list, each with a sub-menu: each trigger
            # opens its own menu, and each item its own sub-menu.
            rx.foreach(
                ["ink", "jet"],
                lambda name: rx.ui.dropdown_menu.root(
                    rx.ui.dropdown_menu.trigger(rx.ui.button("Menu ", name)),
                    rx.ui.dropdown_menu.content(
                        rx.ui.dropdown_menu.item("Open ", name),
                        rx.ui.dropdown_menu.sub(
                            rx.ui.dropdown_menu.sub_trigger("Share ", name),
                            rx.ui.dropdown_menu.sub_content(
                                rx.ui.dropdown_menu.item("Mail ", name)
                            ),
                        ),
                    ),
                ),
            ),
            rx.ui.context_menu.root(
                rx.ui.context_menu.trigger(rx.el.div("Canvas", id="canvas")),
                rx.ui.context_menu.content(
                    rx.ui.context_menu.checkbox("Snap", default_checked=True)
                ),
            ),
            rx.ui.hover_card.root(
                rx.ui.hover_card.trigger(rx.ui.link("Author", href="#author")),
                rx.ui.hover_card.content("Writes things"),
                open_delay=0,
            ),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class CollectionsState(rx.State):
        """What the collections of the collections page are bound to."""

        fruit: rx.Field[str] = rx.field("")
        reason: rx.Field[str] = rx.field("")
        colors: rx.Field[list[str]] = rx.field([])
        search: rx.Field[str] = rx.field("")
        submitted: rx.Field[str] = rx.field("")
        ran: rx.Field[str] = rx.field("")
        palette: rx.Field[bool] = rx.field(False)
        topics: rx.Field[list[str]] = rx.field(["Mentions"])
        file: rx.Field[str] = rx.field("")
        checked: rx.Field[list[str]] = rx.field([])
        files: rx.Field[list[dict[str, Any]]] = rx.field([
            {
                "value": "app",
                "label": "app",
                "children": [{"value": "app/page.py", "label": "page.py"}],
            },
            {"value": "assets", "label": "assets", "children": []},
            {"value": "README.md", "label": "README.md"},
        ])
        cities: rx.Field[list[str]] = rx.field([])
        movie: rx.Field[str] = rx.field("")

        @rx.event
        def pick_fruit(self, value: str | None, details: rx.ui.ChangeDetails):
            """Follow the fruit, and why it changed."""
            self.fruit = value or ""
            self.reason = details["reason"]

        @rx.event
        def pick_colors(self, value: list[str]):
            """Follow the colors."""
            self.colors = value

        @rx.event
        def type_search(self, value: str):
            """Follow the text of the search."""
            self.search = value

        @rx.event
        def submit(self, value: str):
            """Search for the text."""
            self.submitted = value

        @rx.event
        def run(self, value: str):
            """Run a command of the palette, which closes it."""
            self.ran = value
            self.palette = False

        @rx.event
        def show_palette(self, value: bool):
            """Open or close the palette."""
            self.palette = value

        @rx.event
        def pick_topics(self, value: list[str]):
            """Follow the topics."""
            self.topics = value

        @rx.event
        def pick_file(self, value: str | None):
            """Follow the selected file."""
            self.file = value or ""

        @rx.event
        def check(self, value: list[str]):
            """Follow the checked files."""
            self.checked = value

        @rx.event
        def load_children(self, value: str):
            """Load the files of a folder the first time it opens."""
            self.files = [
                {
                    **item,
                    "children": [{"value": f"{value}/logo.svg", "label": "logo.svg"}],
                }
                if item["value"] == value
                else item
                for item in self.files
            ]

        @rx.event
        def search_cities(self, query: str):
            """Load the cities for a text."""
            self.cities = [
                city
                for city in ("Paris", "Prague", "Porto", "Berlin")
                if query and query.lower() in city.lower()
            ]

        @rx.event
        def pick_movie(self, value: str | None):
            """Follow the movie."""
            self.movie = value or ""

    fruits = ["Apple", "Apricot", "Banana", "Cherry"]

    def collections():
        return rx.ui.flex(
            rx.ui.combobox(
                fruits,
                label="Fruit",
                placeholder="Pick a fruit",
                value=CollectionsState.fruit,
                on_value_change=CollectionsState.pick_fruit,
            ),
            rx.el.p(CollectionsState.fruit, id="fruit"),
            rx.el.p(CollectionsState.reason, id="fruit-reason"),
            rx.ui.combobox(
                ["Red", "Green", "Blue"],
                label="Colors",
                multiple=True,
                value=CollectionsState.colors,
                on_value_change=CollectionsState.pick_colors,
            ),
            rx.el.p(CollectionsState.colors.join(","), id="colors"),
            rx.ui.autocomplete(
                fruits,
                label="Search",
                on_value_change=CollectionsState.type_search,
                on_submit=CollectionsState.submit,
            ),
            rx.el.p(CollectionsState.search, id="search"),
            rx.el.p(CollectionsState.submitted, id="submitted"),
            # A command palette: a command list in a dialog, closed by a command.
            rx.ui.dialog.root(
                rx.ui.dialog.trigger(rx.ui.button("Open palette")),
                rx.ui.dialog.content(
                    rx.ui.dialog.title("Command palette"),
                    rx.ui.command(
                        [
                            {
                                "type": "group",
                                "label": "Settings",
                                "items": [
                                    {
                                        "value": "profile",
                                        "label": "Profile",
                                        "shortcut": "mod+p",
                                    },
                                    {"value": "billing", "label": "Billing"},
                                ],
                            },
                        ],
                        variant="ghost",
                        on_action=CollectionsState.run,
                    ),
                ),
                open=CollectionsState.palette,
                on_open_change=CollectionsState.show_palette,
            ),
            rx.el.p(CollectionsState.ran, id="ran"),
            rx.ui.listbox(
                ["Comments", "Mentions", "Reactions"],
                multiple=True,
                aria_label="Topics",
                value=CollectionsState.topics,
                on_value_change=CollectionsState.pick_topics,
            ),
            rx.el.p(CollectionsState.topics.join(","), id="topics"),
            # A tree of checkboxes selects nothing: an item both checked and
            # selected would mean two things.
            rx.ui.tree(
                CollectionsState.files,
                aria_label="Files",
                checkable=True,
                mode="none",
                on_checked_change=CollectionsState.check,
                on_load_children=CollectionsState.load_children,
            ),
            rx.ui.tree(
                [
                    {"value": "README.md", "label": "README.md"},
                    {"value": "LICENSE", "label": "LICENSE"},
                ],
                aria_label="Paths",
                on_value_change=CollectionsState.pick_file,
            ),
            rx.el.p(CollectionsState.file, id="file"),
            rx.el.p(CollectionsState.checked.join(","), id="checked"),
            rx.ui.combobox(
                rx.ui.async_options(
                    items=CollectionsState.cities,
                    on_query=CollectionsState.search_cities,
                ),
                label="City",
            ),
            rx.ui.combobox(
                rx.ui.async_options("/api/movies", debounce=50),
                label="Movie",
                on_value_change=CollectionsState.pick_movie,
            ),
            rx.el.p(CollectionsState.movie, id="movie"),
            rx.ui.command(["Light"], id="light-command"),
            rx.ui.theme(rx.ui.command(["Dark"], id="dark-command"), appearance="dark"),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
            direction="column",
            spacing="2",
            width="360px",
        )

    def movies_api():
        """Answer with a page of the movies that match a text, as an API route of the app that needs its session.

        Returns:
            The app that serves the route.
        """
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        titles = ["Alien", "Amelie", "Arrival", "Inception", "Interstellar", "Parasite"]

        def movies(request: Request) -> JSONResponse:
            # A route of the app that serves only its browser session: the
            # options load with the session cookie, on another port too.
            if request.scope.get("reflex.session") is None:
                return JSONResponse({"detail": "no session"}, status_code=401)
            query = request.query_params.get("query", "").lower()
            page = int(request.query_params.get("page", "0"))
            found = [title for title in titles if query in title.lower()]
            return JSONResponse({
                "items": [
                    {"value": title.lower(), "label": title}
                    for title in found[page * 3 : page * 3 + 3]
                ],
                "hasMore": len(found) > page * 3 + 3,
            })

        return Starlette(routes=[Route("/api/movies", movies)])

    class NavigationState(rx.State):
        """What the navigation, layout and feedback components are bound to."""

        shown: bool = False
        changes: rx.Field[list[str]] = rx.field([])

        @rx.event
        def set_shown(self, shown: bool):
            """Follow the collapsible bound to state.

            Args:
                shown: Whether its panel is open.
            """
            self.shown = shown
            self.changes.append(f"shown {shown}")

    def navigation():
        """The page of the collapsible.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.el.button("toggle", id="nav-toggle", on_click=rx.toggle_color_mode),
            # A collapsible bound to state, in a card.
            rx.ui.collapsible.root(
                rx.ui.collapsible.trigger("Order #4189", id="order-trigger"),
                rx.ui.collapsible.panel("Linen shirt", id="order-panel"),
                open=NavigationState.shown,
                on_open_change=NavigationState.set_shown,
                variant="surface",
                id="order",
            ),
            rx.el.span(NavigationState.changes.join(", "), id="nav-changes"),
            # A toast on a page that places no region: the app's shows it.
            rx.el.button(
                "Notify", id="nav-notify", on_click=rx.ui.toast("Order placed")
            ),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class TimelinesState(rx.State):
        """What the timeline and the waterfall are bound to."""

        events: list[dict[str, str]] = [
            {
                "title": "Placed",
                "time": "Nov 1",
                "date_time": "2026-11-01",
                "status": "complete",
            },
            {
                "title": "Shipped",
                "time": "Nov 3",
                "date_time": "2026-11-03",
                "status": "current",
            },
            {
                "title": "Delivered",
                "time": "Nov 5",
                "date_time": "2026-11-05",
                "status": "upcoming",
            },
        ]
        selected: str = ""
        expanded: rx.Field[list[str]] = rx.field([])

        @rx.event
        def select(self, value: str | None):
            """Follow the selected span.

            Args:
                value: The value of the selected span, or None.
            """
            self.selected = value or ""

        @rx.event
        def expand(self, expanded: list[str]):
            """Follow the expanded spans.

            Args:
                expanded: Their values.
            """
            self.expanded = expanded

    def navigation_timelines():
        """The page of the timeline and the waterfall.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.el.button(
                "toggle", id="timelines-toggle", on_click=rx.toggle_color_mode
            ),
            # A timeline of events in state, and one written part by part.
            rx.ui.timeline(
                TimelinesState.events, aria_label="Order", id="order-status"
            ),
            rx.ui.timeline.root(
                rx.ui.timeline.item(
                    rx.ui.timeline.marker(),
                    rx.ui.timeline.connector(),
                    rx.ui.timeline.title("Kickoff"),
                    rx.ui.timeline.time("January", date_time="2026-01"),
                    value="kickoff",
                ),
                rx.ui.timeline.item(
                    rx.ui.timeline.marker(),
                    rx.ui.timeline.title("Launch"),
                    value="launch",
                ),
                orientation="horizontal",
                loop=False,
                aria_label="Roadmap",
            ),
            # A trace whose selection and expanded spans reach state.
            rx.ui.waterfall(
                [
                    {
                        "value": "checkout",
                        "label": "POST /checkout",
                        "start": 0,
                        "duration": 900,
                        "children": [
                            {
                                "value": "auth",
                                "label": "auth.verify",
                                "start": 10,
                                "duration": 60,
                            },
                            {
                                "value": "charge",
                                "label": "payments.charge",
                                "start": 100,
                                "duration": 700,
                            },
                        ],
                    },
                    {
                        "value": "email",
                        "label": "email.enqueue",
                        "start": 880,
                        "duration": 20,
                    },
                ],
                aria_label="Checkout trace",
                on_value_change=TimelinesState.select,
                on_expanded_change=TimelinesState.expand,
                variant="surface",
                id="trace",
            ),
            rx.el.span(TimelinesState.selected, id="trace-selected"),
            rx.el.span(TimelinesState.expanded.join(","), id="trace-expanded"),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    # A landscape, drawn rather than fetched, as the image cropper's photo.
    photo = (
        "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
        "width='640' height='420'%3E%3Crect width='640' height='420' "
        "fill='%23e5e5e5'/%3E%3Ccircle cx='460' cy='150' r='56' fill='%23fafafa'/%3E"
        "%3Cpath d='M0 330l160-80 120 70 150-80 210 85v95H0z' fill='%23525252'/%3E"
        "%3C/svg%3E"
    )

    class LayoutState(rx.State):
        """What the resizable group, the carousel and the image cropper are bound to."""

        layout: list[float] = [40, 60]
        committed: str = ""
        page: int = 1
        crop: str = ""
        avatar: str = ""

        @rx.event
        def set_layout(self, layout: list[float]):
            """Follow the layout of the group.

            Args:
                layout: Each panel's size in percent.
            """
            self.layout = layout

        @rx.event
        def commit_layout(self, layout: list[float]):
            """Note the layout once a move ends.

            Args:
                layout: Each panel's size in percent.
            """
            self.committed = ", ".join(str(round(size)) for size in layout)

        @rx.event
        def set_page(self, page: int):
            """Follow the page of the carousel.

            Args:
                page: The page, from 1.
            """
            self.page = page

        @rx.event
        def set_crop(self, crop: dict[str, Any]):
            """Note the crop once a move of the selection ends.

            Args:
                crop: The crop, in the image's own pixels.
            """
            self.crop = f"{crop['x']} {crop['y']} {crop['width']} {crop['height']}"

        @rx.event
        def set_avatar(self, avatar: str):
            """Show the image cut out of the photo.

            Args:
                avatar: The image, as a data URL.
            """
            self.avatar = avatar

        @rx.event
        def crop_on_the_server(self):
            """Crop the photo from a handler of the backend.

            Returns:
                The event that crops it in the browser.
            """
            return rx.ui.image_cropper.crop_image(
                photo,
                {"x": 0, "y": 0, "width": 210, "height": 210},
                LayoutState.set_avatar,
                width=32,
            )

    def navigation_layout():
        """The page of the resizable group, the carousel and the image cropper.

        Returns:
            The page.
        """
        cropper = rx.ui.image_cropper
        return rx.el.main(
            rx.el.button("toggle", id="layout-toggle", on_click=rx.toggle_color_mode),
            rx.ui.resizable.root(
                rx.ui.resizable.panel("Files", min_size=20, id="files"),
                rx.ui.resizable.handle(aria_label="Resize files", id="files-handle"),
                rx.ui.resizable.panel("Editor", min_size=20, id="editor"),
                layout=LayoutState.layout,
                on_layout_change=LayoutState.set_layout,
                on_layout_commit=LayoutState.commit_layout,
                step=10,
                variant="surface",
                id="ide",
                height="120px",
            ),
            rx.el.span(LayoutState.committed, id="layout-committed"),
            rx.ui.carousel.root(
                rx.ui.carousel.viewport(
                    rx.ui.carousel.content(*[
                        rx.ui.carousel.item(name, height="60px")
                        for name in ("Dunes", "Forest", "Glacier")
                    ]),
                    id="slides",
                ),
                rx.ui.carousel.previous(id="previous-slide"),
                rx.ui.carousel.next(id="next-slide"),
                rx.ui.carousel.indicator_group(
                    *[
                        rx.ui.carousel.indicator(aria_label=name)
                        for name in ("Dunes", "Forest", "Glacier")
                    ],
                    aria_label="Choose a photo",
                ),
                page=LayoutState.page,
                on_page_change=LayoutState.set_page,
                aria_label="Photos",
                id="photos",
                width="300px",
            ),
            rx.el.span(LayoutState.page, id="carousel-page"),
            cropper.root(
                cropper.viewport(
                    cropper.image(alt="Hills"),
                    cropper.selection(cropper.grid(), id="selection"),
                    cropper.handle(position="se"),
                ),
                cropper.rotate(),
                src=photo,
                aspect_ratio=1,
                default_crop={"x": 100, "y": 100, "width": 200, "height": 200},
                on_crop_commit=LayoutState.set_crop,
                id="cropper",
                width="320px",
            ),
            rx.el.span(LayoutState.crop, id="crop"),
            rx.el.button(
                "crop",
                id="crop-button",
                on_click=cropper.crop_image(
                    photo,
                    {"x": 0, "y": 0, "width": 210, "height": 210},
                    LayoutState.set_avatar,
                    width=64,
                ),
            ),
            rx.el.button(
                "crop on the server",
                id="backend-crop-button",
                on_click=LayoutState.crop_on_the_server,
            ),
            rx.cond(
                LayoutState.avatar,
                rx.el.img(src=LayoutState.avatar, id="avatar", alt="Avatar"),
            ),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class MenusState(rx.State):
        """What the menubar and the trigger menu are bound to."""

        chosen: rx.Field[list[str]] = rx.field([])
        ruler: rx.Field[bool] = rx.field(False)
        appearance: rx.Field[str] = rx.field("system")
        message: rx.Field[str] = rx.field("")

        @rx.event
        def choose(self, value: str):
            """Follow an item of the menubar that runs.

            Args:
                value: The value of the item.
            """
            self.chosen.append(value)

        @rx.event
        def set_ruler(self, checked: bool):
            """Follow the checkbox item of the menubar.

            Args:
                checked: Whether it is checked.
            """
            self.ruler = checked

        @rx.event
        def set_appearance(self, value: str):
            """Follow the radio group of the menubar.

            Args:
                value: The selected value.
            """
            self.appearance = value

        @rx.event
        def mention(self, value: str):
            """Follow a choice of the trigger menu.

            Args:
                value: The value of the chosen item.
            """
            self.chosen.append(f"@{value}")

        @rx.event
        def set_message(self, message: str):
            """Follow the text of the trigger menu's field.

            Args:
                message: The text.
            """
            self.message = message

    def navigation_menus():
        """The page of the menubar and the trigger menu.

        Returns:
            The page.
        """
        mb = rx.ui.menubar
        return rx.el.main(
            rx.el.button("toggle", id="menus-toggle", on_click=rx.toggle_color_mode),
            mb.root(
                mb.menu(
                    mb.trigger("File", id="file-trigger"),
                    mb.content(
                        mb.item("New", value="new", shortcut="mod+n"),
                        mb.item("Open", value="open"),
                        mb.separator(),
                        mb.sub(
                            mb.sub_trigger("Share"),
                            mb.sub_content(mb.item("Mail", value="mail")),
                        ),
                    ),
                    on_action=MenusState.choose,
                ),
                mb.menu(
                    mb.trigger("View", id="view-trigger"),
                    mb.content(
                        mb.checkbox_item(
                            "Ruler",
                            value="ruler",
                            checked=MenusState.ruler,
                            on_checked_change=MenusState.set_ruler,
                        ),
                        mb.separator(),
                        mb.radio_group(
                            mb.group_label("Appearance"),
                            mb.radio_item("Light", value="light"),
                            mb.radio_item("Dark", value="dark"),
                            mb.radio_item("System", value="system"),
                            value=MenusState.appearance,
                            on_value_change=MenusState.set_appearance,
                        ),
                        variant="soft",
                    ),
                ),
                mb.menu(
                    mb.trigger("Help", disabled=True, id="help-trigger"),
                    mb.content(mb.item("About")),
                ),
                aria_label="Application",
                id="menubar",
            ),
            rx.ui.trigger_menu(
                triggers=[
                    {
                        "char": "@",
                        "items": [
                            {"value": "hollis", "label": "Hollis Grant"},
                            {"value": "nina", "label": "Nina Moreau"},
                            "kofi",
                        ],
                    },
                    {
                        "char": "#",
                        "items": [
                            {
                                "type": "group",
                                "label": "Teams",
                                "items": ["design", "growth"],
                            },
                            {"type": "separator"},
                            {"type": "group", "label": "Rooms", "items": ["general"]},
                        ],
                    },
                ],
                empty="No one found",
                on_select=MenusState.mention,
                on_change=MenusState.set_message,
                placeholder="Type @ to mention someone",
                aria_label="Message",
                id="message",
            ),
            rx.el.span(MenusState.chosen.join(", "), id="menus-chosen"),
            rx.el.span(MenusState.ruler.to_string(), id="menus-ruler"),
            rx.el.span(MenusState.appearance, id="menus-appearance"),
            rx.el.span(MenusState.message, id="menus-message"),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class BarsState(rx.State):
        """What the navigation menu, the toolbar and the pagination are bound to."""

        section: str = ""
        page: int = 3
        query: str = ""
        pressed: rx.Field[list[str]] = rx.field(default_factory=list)

        @rx.event
        def set_section(self, section: str | None):
            """Follow the navigation menu.

            Args:
                section: The value of the open item, or None.
            """
            self.section = section or "none"

        @rx.event
        def set_page(self, page: int):
            """Follow the pagination.

            Args:
                page: The new page.
            """
            self.page = page

        @rx.event
        def set_query(self, query: str):
            """Follow the field of the toolbar.

            Args:
                query: What it holds.
            """
            self.query = query

        @rx.event
        def press(self, name: str):
            """Note a button of the toolbar that was pressed.

            Args:
                name: Its name.
            """
            self.pressed.append(name)

    def navigation_bars():
        """The page of the navigation menu, the toolbar and the pagination.

        Returns:
            The page.
        """
        nm, tb = rx.ui.navigation_menu, rx.ui.toolbar
        return rx.el.main(
            rx.el.button("toggle", id="bars-toggle", on_click=rx.toggle_color_mode),
            nm.root(
                nm.list(
                    nm.item(
                        nm.trigger("Products", id="products"),
                        nm.content(
                            nm.link("Analytics", href="#analytics", id="analytics"),
                            nm.link("Storage", href="#storage"),
                        ),
                        value="products",
                    ),
                    nm.item(
                        nm.trigger("Learn", id="learn"),
                        nm.content(nm.link("Guides", href="#guides")),
                        value="learn",
                    ),
                    nm.item(nm.link("Blog", href="#blog", current=True, id="blog")),
                ),
                nm.viewport(id="nav-viewport"),
                nm.indicator(),
                on_value_change=BarsState.set_section,
                aria_label="Main",
                id="site-nav",
            ),
            rx.el.span(BarsState.section, id="nav-section"),
            tb.root(
                tb.group(
                    tb.button("Bold", on_click=BarsState.press("bold"), id="bold"),
                    tb.button("Italic", on_click=BarsState.press("italic")),
                    aria_label="Format",
                ),
                tb.separator(id="bars-separator"),
                tb.input(
                    placeholder="Find",
                    on_change=BarsState.set_query,
                    id="find",
                ),
                tb.button("Share", disabled=True, id="share"),
                aria_label="Editor",
                id="editor",
            ),
            rx.el.span(BarsState.pressed.join(","), id="pressed"),
            rx.el.span(BarsState.query, id="query"),
            rx.ui.pagination(
                page=BarsState.page,
                page_count=20,
                on_page_change=BarsState.set_page,
                id="pages",
            ),
            rx.el.span(BarsState.page, id="page"),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class FeedbackState(rx.State):
        """What the toasts, the shortcuts and the preferences are bound to."""

        log: rx.Field[list[str]] = rx.field([])
        view: str = ""
        densities: rx.Field[list[str]] = rx.field(["cozy", "compact"])
        density: str = "cozy"
        scheme: str = ""

        @rx.event
        def compact(self):
            """Make the density preference compact by default."""
            self.density = "compact"

        @rx.event
        def note(self, entry: str):
            """Write down what happened.

            Args:
                entry: What happened.
            """
            self.log.append(entry)

        @rx.event
        def dismissed(self, reason: str):
            """Write down why a toast closed.

            Args:
                reason: Why, as UI SDK says it.
            """
            self.log.append(f"dismissed {reason}")

        @rx.event
        def set_view(self, view: str):
            """Follow the view preference.

            Args:
                view: Its value.
            """
            self.view = view

        @rx.event
        def set_scheme(self, scheme: str):
            """Follow the color scheme.

            Args:
                scheme: "system", "light" or "dark".
            """
            self.scheme = scheme

        @rx.event
        def notify(self):
            """Show a toast from the backend.

            Returns:
                The event that shows it.
            """
            return rx.ui.toast.success("From the server", id="server")

    def navigation_feedback():
        """The page of the toasts, the shortcuts and the preferences.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.el.button("toggle", id="feedback-toggle", on_click=rx.toggle_color_mode),
            # A toast shown on the page, and one a backend handler shows.
            rx.el.button(
                "Archive",
                id="archive",
                on_click=rx.ui.toast(
                    "Message archived",
                    description="From the inbox",
                    duration=float("inf"),
                    action={"label": "Undo", "on_action": FeedbackState.note("undo")},
                    on_dismiss=FeedbackState.dismissed,
                ),
            ),
            # No page places a region: the toasts these pages show give the app
            # its default one, which a toast from the backend reaches too.
            rx.el.button("Notify", id="notify", on_click=FeedbackState.notify),
            # Shortcuts bound to handlers, and the keys of one for this platform.
            rx.ui.shortcuts({"mod+s": FeedbackState.note("saved")}),
            rx.ui.shortcuts.shortcut(
                keys="n", on_press=FeedbackState.note("new"), description="New note"
            ),
            rx.ui.shortcuts.hint(keys="mod+s", id="save-hint"),
            # A preference kept in local storage, set from an event.
            rx.ui.preferences.root(
                rx.el.span("files", id="files"),
                attribute="data-view",
                values=["list", "grid"],
                default_value="list",
                storage="local",
                on_value_change=FeedbackState.set_view,
                id="view-preference",
            ),
            rx.el.button(
                "Grid", id="grid", on_click=rx.ui.preferences.set("data-view", "grid")
            ),
            # A preference whose options are bound to state, and kept nowhere.
            rx.ui.preferences.root(
                rx.el.span("rows"),
                attribute="data-density",
                values=FeedbackState.densities,
                default_value=FeedbackState.density,
                id="density-preference",
            ),
            rx.el.button("Compact", id="compact", on_click=FeedbackState.compact),
            # The color scheme, which Reflex's color mode keeps.
            rx.ui.preferences.root(
                attribute="data-color-scheme",
                on_value_change=FeedbackState.set_scheme,
                id="scheme-preference",
            ),
            rx.el.button(
                "Dark",
                id="dark-scheme",
                on_click=rx.ui.preferences.set("data-color-scheme", "dark"),
            ),
            rx.el.span(FeedbackState.scheme, id="feedback-scheme"),
            rx.el.span(FeedbackState.log.join(", "), id="feedback-log"),
            rx.el.span(FeedbackState.view, id="feedback-view"),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class DateState(rx.State):
        """What the dates page is bound to: dates and times, typed as such."""

        day: datetime.date | None = datetime.date(2026, 10, 16)
        month: str = "2026-10"
        shown: str = "2026-10"
        stay: rx.Field[list[str]] = rx.field([])
        due: datetime.date | None = None
        born: datetime.date | None = None
        alarm: datetime.time | None = datetime.time(9, 30)
        reason: str = ""

        @rx.var
        def day_text(self) -> str:
            """The day the calendar chose, as Python holds it.

            Returns:
                Its type and its value.
            """
            return f"{type(self.day).__name__} {self.day}"

        @rx.var
        def due_text(self) -> str:
            """The date the date picker chose, as Python holds it.

            Returns:
                Its type and its value.
            """
            return f"{type(self.due).__name__} {self.due}"

        @rx.var
        def born_text(self) -> str:
            """The date the date input holds, as Python holds it.

            Returns:
                Its type and its value.
            """
            return f"{type(self.born).__name__} {self.born}"

        @rx.var
        def alarm_text(self) -> str:
            """The time the time input holds, as Python holds it.

            Returns:
                Its type and its value.
            """
            return f"{type(self.alarm).__name__} {self.alarm}"

        @rx.event
        def set_day(self, day: datetime.date | None, details: ChangeDetails):
            """Follow the calendar, and say why it changed.

            Args:
                day: The selected date.
                details: Why it changed, and from what.
            """
            self.day = day
            self.reason = details["reason"]

        @rx.event
        def set_month(self, month: str):
            """Follow the month the calendar shows.

            Args:
                month: The first month shown, like "2026-11".
            """
            self.month = month

        @rx.event
        def show_december(self):
            """Turn the calendar bound to state to December."""
            self.shown = "2026-12"

        @rx.event
        def set_stay(self, stay: list[str] | None):
            """Follow the range calendar.

            Args:
                stay: The start and the end, or None.
            """
            self.stay = stay or []

        @rx.event
        def set_due(self, due: datetime.date | None):
            """Follow the date picker.

            Args:
                due: The chosen date.
            """
            self.due = due

        @rx.event
        def set_born(self, born: datetime.date | None):
            """Follow the date input.

            Args:
                born: The date, or None until every part holds something.
            """
            self.born = born

        @rx.event
        async def set_alarm(self, alarm: datetime.time | None):
            """Follow the time input.

            Args:
                alarm: The time, or None until every part holds something.
            """
            # Slow, as a server far away is: a second key arrives before
            # state sends the first value back.
            await asyncio.sleep(0.3)
            self.alarm = alarm

    def dates():
        """The calendar, the date picker and the date and time inputs, bound to state.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.ui.calendar(
                value=DateState.day,
                on_value_change=DateState.set_day,
                month=DateState.month,
                on_month_change=DateState.set_month,
                today="2026-10-20",
                id="calendar",
            ),
            rx.el.span(DateState.day_text, id="day"),
            rx.el.span(DateState.month, id="month"),
            rx.el.span(DateState.reason, id="reason"),
            rx.ui.calendar(month=DateState.shown, size="1", id="shown"),
            rx.el.button("December", id="december", on_click=DateState.show_december),
            rx.ui.calendar.root(
                rx.ui.calendar.grid(
                    rx.ui.calendar.weekdays(),
                    rx.ui.calendar.weeks(
                        lambda cell: rx.ui.calendar.day(
                            value=cell.date, data_testid="stay-day"
                        )
                    ),
                ),
                mode="range",
                default_month="2026-10",
                week_starts_on=1,
                on_value_change=DateState.set_stay,
                variant="soft",
                color_scheme="grass",
                id="stay",
            ),
            rx.el.span(DateState.stay.join(","), id="stay-value"),
            rx.ui.calendar(
                locale="de-DE",
                default_value="2026-10-16",
                months=2,
                weekday_format="short",
                id="german",
            ),
            rx.ui.date_picker.root(
                rx.ui.date_picker.field(
                    rx.ui.date_picker.input(aria_label="Due date"),
                    rx.ui.date_picker.clear(aria_label="Clear date"),
                    rx.ui.date_picker.trigger(),
                ),
                rx.ui.date_picker.hint(id="due-hint"),
                rx.ui.date_picker.content(),
                value=DateState.due,
                on_value_change=DateState.set_due,
                locale="en-US",
                today="2026-10-20",
                id="due",
            ),
            rx.el.span(DateState.due_text, id="due-value"),
            rx.ui.date_picker(mode="range", default_month="2026-10", id="trip"),
            rx.ui.date_input(
                value=DateState.born,
                on_value_change=DateState.set_born,
                locale="en-US",
                aria_label="Birthday",
                id="born",
            ),
            rx.el.span(DateState.born_text, id="born-value"),
            rx.ui.time_input(
                value=DateState.alarm,
                on_value_change=DateState.set_alarm,
                hour_cycle=24,
                aria_label="Alarm",
                id="alarm",
            ),
            rx.el.span(DateState.alarm_text, id="alarm-value"),
            rx.ui.theme(
                rx.ui.calendar(default_value="2026-10-16", id="dark-calendar"),
                rx.ui.date_input(default_value="2026-11-02", id="dark-input"),
                appearance="dark",
            ),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    class ColorPickerState(rx.State):
        """What the color pickers of the inputs page are bound to."""

        color: str = "#0ea5e9"
        committed: str = ""

        @rx.event
        def set_color(self, color: str):
            """Follow the picker.

            Args:
                color: The color, as CSS.
            """
            self.color = color

        @rx.event
        def commit(self, color: str):
            """Keep the color an interaction ended on.

            Args:
                color: The color, as CSS.
            """
            self.committed = color

    def color_picker_section():
        """Show the color pickers the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.color_picker(
                value=ColorPickerState.color,
                on_value_change=ColorPickerState.set_color,
                on_value_commit=ColorPickerState.commit,
                presets=["#ef4444", "#22c55e", "#6366f1"],
                alpha=True,
                aria_label="Brand color",
                id="color_picker-brand",
            ),
            rx.el.span(ColorPickerState.color, id="color_picker-value"),
            rx.el.span(ColorPickerState.committed, id="color_picker-committed"),
            rx.el.span(
                rx.ui.color.format(ColorPickerState.color, "hsl", precision=3),
                id="color_picker-hsl",
            ),
            rx.el.span(
                # Rounded: the server and the browser can differ in the last digit.
                round(
                    rx.ui.color.contrast_ratio(ColorPickerState.color, "white"), 2
                ).to_string(),
                id="color_picker-contrast",
            ),
            rx.ui.color_picker.root(
                rx.ui.color_picker.channel_input(channel="red", aria_label="Red"),
                rx.ui.color_picker.input(aria_label="Form color"),
                space="srgb",
                format="hex",
                default_value="#336699",
                name="color_picker_form",
                variant="soft",
                size="3",
                aria_label="Form picker",
                id="color_picker-form",
            ),
            id="color_picker",
        )

    class FileInputState(rx.State):
        """What the file input of the inputs page hands its files to."""

        names: list[str] = []
        rejected: list[str] = []
        uploaded: list[str] = []

        @rx.event
        def change(self, files: list[dict[str, Any]]):
            """Keep each file the input holds.

            Args:
                files: The files, described.
            """
            self.names = [f"{f['name']}:{f['size']}:{f['type']}" for f in files]

        @rx.event
        def reject(self, rejected: list[dict[str, Any]]):
            """Keep each file the input turned down, and why.

            Args:
                rejected: The files and their reasons.
            """
            self.rejected = [
                f"{r['file']['name']}:{','.join(r['reasons'])}" for r in rejected
            ]

        @rx.event
        async def upload(self, files: list[rx.UploadFile]):
            """Keep the name and the length of each uploaded file.

            Args:
                files: The uploaded files.
            """
            self.uploaded = [f"{f.name}:{len(await f.read())}" for f in files]

    def file_input_section():
        """Show the file inputs the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.file_input(
                multiple=True,
                upload_id="file-input-upload",
                accept=[".txt", ".csv"],
                max_size=1000,
                on_value_change=FileInputState.change,
                on_reject=FileInputState.reject,
                id="file_input-root",
            ),
            rx.el.button(
                "Upload",
                id="file_input-upload",
                on_click=FileInputState.upload(
                    rx.upload_files(upload_id="file-input-upload")
                ),
            ),
            rx.el.div(
                rx.foreach(FileInputState.names, rx.el.span), id="file_input-names"
            ),
            rx.el.div(
                rx.foreach(FileInputState.rejected, rx.el.span),
                id="file_input-rejected",
            ),
            rx.el.div(
                rx.foreach(FileInputState.uploaded, rx.el.span),
                id="file_input-uploaded",
            ),
            rx.el.div(
                rx.foreach(rx.selected_files("file-input-upload"), rx.el.span),
                id="file_input-selected",
            ),
            id="file_input",
        )

    class TokenInputState(rx.State):
        """What the token input of the inputs page is bound to."""

        value: rx.Field[list[Any]] = rx.field([])
        submitted: rx.Field[list[Any]] = rx.field([])

        @rx.event
        def change(self, value: list[Any]):
            """Follow the token input.

            Args:
                value: The text and the tokens.
            """
            self.value = value

        @rx.event
        def submit(self, value: list[Any]):
            """Keep what was submitted.

            Args:
                value: The text and the tokens.
            """
            self.submitted = value

    def token_input_section():
        """Show the token inputs the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.token_input(
                default_value=[
                    "Ask ",
                    {"type": "mention", "value": "ada", "label": "Ada", "id": "ada"},
                    " now",
                ],
                placeholder="Write a message",
                submit_shortcut="enter",
                on_value_change=TokenInputState.change,
                on_submit=TokenInputState.submit,
                aria_label="Message",
                id="token_input-editor",
            ),
            rx.el.span(TokenInputState.value.to_string(), id="token_input-value"),
            rx.el.span(
                TokenInputState.submitted.to_string(), id="token_input-submitted"
            ),
            rx.ui.token_input(
                placeholder="Nothing yet", aria_label="Empty", id="token_input-empty"
            ),
            id="token_input",
        )

    class MeterState(rx.State):
        """What the meter of the inputs page is bound to."""

        used: float = 68

        @rx.event
        def fill(self):
            """Use more of the storage."""
            self.used = 90

    def meter_section():
        """Show the meters the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.meter(
                value=MeterState.used,
                label="Storage used",
                id="meter-storage",
                width="300px",
            ),
            rx.ui.meter(
                value=3,
                max=12,
                format={"style": "decimal"},
                value_label="{value} of {max} files",
                aria_label="Files",
                id="meter-files",
            ),
            rx.el.button("Fill", id="meter-fill", on_click=MeterState.fill),
            id="meter",
        )

    class RatingState(rx.State):
        """What the rating of the inputs page is bound to."""

        score: rx.Field[float | None] = rx.field(2)

        @rx.event
        def set_score(self, score: float | None):
            """Follow the rating.

            Args:
                score: The score, or None once it is cleared.
            """
            self.score = score

    def rating_section():
        """Show the ratings the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.rating(
                value=RatingState.score,  # pyright: ignore[reportArgumentType]
                on_value_change=RatingState.set_score,
                deselectable=True,
                aria_label="Score",
                id="rating-score",
            ),
            rx.el.span(RatingState.score.to_string(), id="rating-value"),
            rx.ui.rating(
                default_value=3.5,
                read_only=True,
                value_label="{value} of {max}",
                id="rating-average",
            ),
            id="rating",
        )

    class ToggleState(rx.State):
        """What the toggles of the inputs page are bound to."""

        pinned: rx.Field[bool] = rx.field(False)
        formats: rx.Field[list[str]] = rx.field(["bold"])

        @rx.event
        def set_pinned(self, pinned: bool):
            """Follow the toggle.

            Args:
                pinned: Whether it is pressed.
            """
            self.pinned = pinned

        @rx.event
        def set_formats(self, formats: list[str]):
            """Follow the group.

            Args:
                formats: The values of the pressed toggles.
            """
            self.formats = formats

    LOCKED = rx.client_state(False, name="locked")

    def toggle_section():
        """Show the toggles and toggle groups the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.toggle(
                "Pin",
                pressed=ToggleState.pinned,
                on_pressed_change=ToggleState.set_pinned,
                id="toggle-pin",
            ),
            rx.el.span(ToggleState.pinned.to_string(), id="toggle-pinned"),
            rx.ui.toggle_group(
                ["bold", "italic", "underline"],
                value=ToggleState.formats,
                on_value_change=ToggleState.set_formats,
                multiple=True,
                variant="surface",
                aria_label="Formatting",
                id="toggle-group",
            ),
            rx.el.span(ToggleState.formats.to_string(), id="toggle-formats"),
            # Client state whose handler keeps it off: it refuses every press.
            rx.ui.toggle(
                "Locked",
                pressed=LOCKED.value,
                on_pressed_change=LOCKED.set(False),
                id="toggle-locked",
            ),
            id="toggle",
        )

    class NumberInputState(rx.State):
        """What the number inputs of the inputs page are bound to."""

        count: rx.Field[float | None] = rx.field(3)
        committed: rx.Field[str] = rx.field("")

        @rx.event
        def set_count(self, value: float | None):
            """Follow the number input.

            Args:
                value: The number, or None when the input is empty.
            """
            self.count = value

        @rx.event
        def commit(self, value: float | None):
            """Keep the number once an interaction ends.

            Args:
                value: The number, or None when the input is empty.
            """
            self.committed = str(value)

    def number_input_section():
        """Show the number inputs the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.number_input(
                value=NumberInputState.count,  # pyright: ignore[reportArgumentType]
                on_value_change=NumberInputState.set_count,
                on_value_commit=NumberInputState.commit,
                min=0,
                max=1000,
                aria_label="Quantity",
                id="number_input-count",
            ),
            rx.ui.number_input(
                default_value=0.5,
                format={"style": "percent"},
                step=0.01,
                size="1",
                variant="soft",
                aria_label="Discount",
                id="number_input-percent",
            ),
            rx.ui.number_input.root(
                rx.ui.number_input.group(
                    rx.ui.number_input.scrub_area("W", id="number_input-scrub"),
                    rx.ui.number_input.control(aria_label="Width"),
                ),
                default_value=100,
            ),
            rx.el.span(NumberInputState.count.to_string(), id="number_input-value"),
            rx.el.span(NumberInputState.committed, id="number_input-committed"),
            id="number_input",
        )

    class OTPInputState(rx.State):
        """What the OTP input of the inputs page is bound to."""

        code: rx.Field[str] = rx.field("")
        complete: rx.Field[str] = rx.field("")

        @rx.event
        def set_code(self, value: str):
            """Follow the code.

            Args:
                value: The code.
            """
            self.code = value

        @rx.event
        def verify(self, value: str):
            """Keep the code once every slot is filled.

            Args:
                value: The whole code.
            """
            self.complete = value

    def otp_input_section():
        """Show the one-time code inputs the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.otp_input(
                groups=[3, 3],
                value=OTPInputState.code,
                on_value_change=OTPInputState.set_code,
                on_value_commit=OTPInputState.verify,
                pattern="digits",
                aria_label="Verification code",
                id="otp_input-code",
            ),
            rx.ui.otp_input(
                max_length=4,
                pattern="[0-9A-F]",
                size="3",
                variant="soft",
                aria_label="Device code",
                id="otp_input-hex",
            ),
            rx.el.span(OTPInputState.code, id="otp_input-value"),
            rx.el.span(OTPInputState.complete, id="otp_input-complete"),
            id="otp_input",
        )

    class PasswordInputState(rx.State):
        """What the password input of the inputs page is bound to."""

        password: rx.Field[str] = rx.field("")
        shown: rx.Field[bool] = rx.field(False)
        submitted: rx.Field[str] = rx.field("")

        @rx.event
        def set_password(self, value: str):
            """Follow the password.

            Args:
                value: The password.
            """
            self.password = value

        @rx.event
        def set_shown(self, value: bool):
            """Follow whether the password shows.

            Args:
                value: Whether it shows.
            """
            self.shown = value

        @rx.event
        def submit(self, data: dict):
            """Keep what the form submitted.

            Args:
                data: The form's values.
            """
            self.submitted = json.dumps(data, sort_keys=True)

    def password_input_section():
        """Show the password inputs the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.el.form(
                rx.ui.password_input(
                    value=PasswordInputState.password,
                    on_value_change=PasswordInputState.set_password,
                    on_visible_change=PasswordInputState.set_shown,
                    name="password",
                    aria_label="Password",
                    placeholder="Password",
                    id="password_input-field",
                ),
                rx.el.button("Sign in", id="password_input-submit"),
                on_submit=PasswordInputState.submit,
            ),
            rx.el.span(PasswordInputState.password, id="password_input-value"),
            rx.el.span(PasswordInputState.shown.to_string(), id="password_input-shown"),
            rx.el.span(PasswordInputState.submitted, id="password_input-submitted"),
            id="password_input",
        )

    class ButtonInputsState(rx.State):
        """What the buttons of the inputs page change."""

        submitted: str = ""
        clicks: int = 0

        @rx.event
        def submit(self, data: dict[str, Any]):
            """Keep what the form handed over.

            Args:
                data: The values of the form.
            """
            self.submitted = json.dumps(data, sort_keys=True)

        @rx.event
        def click(self):
            """Count a press."""
            self.clicks += 1

    def button_section():
        """Show the buttons, in a form and as a link the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.form(
                rx.el.input(name="who", default_value="ada"),
                rx.ui.dialog.root(
                    rx.ui.dialog.trigger(rx.ui.button("Open", id="button-open")),
                    rx.ui.dialog.content(
                        rx.ui.dialog.title("Inside a form"),
                        rx.ui.dialog.close(rx.ui.button("Close", id="button-close")),
                    ),
                ),
                rx.ui.button("Plain", type="button", id="button-plain"),
                rx.ui.button("Send", id="button-send"),
                on_submit=ButtonInputsState.submit,
                reset_on_submit=False,
            ),
            rx.el.span(ButtonInputsState.submitted, id="button-submitted"),
            rx.ui.button(
                rx.el.a("Docs", href="/wave"),
                as_child=True,
                disabled=True,
                id="button-link",
            ),
            rx.ui.button(
                "Off",
                disabled=True,
                focusable_when_disabled=True,
                on_click=ButtonInputsState.click,
                id="button-off",
            ),
            rx.el.span(ButtonInputsState.clicks, id="button-clicks"),
            id="button",
        )

    def label_section():
        """Show the labels the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.label("Volume", html_for="label-volume", id="label-volume-label"),
            rx.ui.slider(id="label-volume", default_value=40),
            rx.ui.label(rx.ui.switch(id="label-updates"), "Updates", id="label-wrap"),
            id="label",
        )

    class TextAreaInputsState(rx.State):
        """What the text areas of the inputs page are bound to."""

        text: str = "Hi"
        sent: str = ""

        @rx.event
        def set_text(self, value: str):
            """Follow the bound text area.

            Args:
                value: Its text.
            """
            self.text = value

        @rx.event
        def send(self, value: str):
            """Keep what the chat submitted.

            Args:
                value: Its text.
            """
            self.sent = value

    def text_area_section():
        """Show the text areas the tests of the inputs page look at.

        Returns:
            The section.
        """
        return rx.el.section(
            rx.ui.label("Notes", html_for="text_area-notes"),
            rx.ui.text_area(
                id="text_area-notes",
                value=TextAreaInputsState.text,
                on_change=TextAreaInputsState.set_text,
            ),
            rx.el.span(TextAreaInputsState.text, id="text_area-text"),
            rx.ui.text_area(
                id="text_area-chat",
                aria_label="Chat",
                submit_shortcut="enter",
                on_submit=TextAreaInputsState.send,
                auto_resize=True,
                min_height="40px",
                max_height="200px",
            ),
            rx.el.span(TextAreaInputsState.sent, id="text_area-sent"),
            id="text_area",
        )

    def inputs():
        """Show a section for each form input, and a switch of the color mode.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.el.button("dark", id="inputs-dark", on_click=rx.toggle_color_mode),
            color_picker_section(),
            file_input_section(),
            token_input_section(),
            meter_section(),
            rating_section(),
            toggle_section(),
            number_input_section(),
            otp_input_section(),
            password_input_section(),
            button_section(),
            label_section(),
            text_area_section(),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    def panel():
        return rx.el.main(
            rx.ui.theme_panel(),
            rx.ui.box(
                id="panel-probe",
                background_color=tokens.accent[9],
                color=tokens.gray[11],
                border_top_left_radius=tokens.radius[3],
                width=tokens.space[5],
                height=tokens.space[5],
            ),
            rx.ui.color_mode.button(id="mode-button", position="bottom-left"),
            rx.ui.color_mode.switch(id="mode-switch"),
            # A modal over the page pauses its shortcuts, the panel's among them.
            rx.ui.dialog.root(
                rx.ui.dialog.trigger(rx.ui.button("Open settings")),
                rx.ui.dialog.content(
                    rx.ui.dialog.title("Settings"),
                    rx.ui.dialog.close(rx.ui.button("Done")),
                ),
            ),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    # The app's own JavaScript, as an app keeps it beside its Python: a module
    # the knob formats its value with, which imports a module of its own and
    # a helper of UI SDK.
    here = Path(__file__).parent
    (here / "js").mkdir(exist_ok=True)
    (here / "js" / "knob.js").write_text(
        'import { decibels } from "./format.js";\n\n'
        "export const gainText = (value) => decibels(value);\n"
    )
    (here / "js" / "format.js").write_text(
        'import { formatNumber } from "@ui-sdk/core/number";\n\n'
        "export const decibels = (value) =>\n"
        '  `${formatNumber((value - 100) * 0.6, "en-US", { maximumFractionDigits: 1 })} dB`;\n'
    )
    knob_js = rx.ui.js.module("js/knob.js")
    js = rx.ui.js

    def rating_api(context):
        """The api of UI SDK's star rating of "Compose Behaviors", in Python.

        Args:
            context: The context of the instance.

        Returns:
            Its methods and behaviours.
        """
        change = js.const("change", rx.ui.core.create_change(context))
        roving = js.const(
            "roving",
            rx.ui.core.create_roving_focus(
                context,
                slot="star",
                key="focused",
                remember=False,
                preferred=lambda star: js.number(star.key) == context.store.get().value,
                claims=lambda state, star: js.cond(
                    state.value, js.number(star.key) == state.value, star.key == "1"
                ),
                orientation=lambda: "both",
                loop=lambda: True,
            ),
        )

        def keydown(event, el):
            moved = js.const("moved", roving.keydown(event, el))
            js.if_(
                moved,
                lambda: js.do(
                    change(
                        "value",
                        js.number(moved.key),
                        reason="list-navigation",
                        event=event,
                    )
                ),
            )

        return {
            "roving": roving,
            "rate": lambda value, event: change(
                "value", value, reason="item-press", event=event
            ),
            "keydown": keydown,
        }

    star_rating = rx.ui.define_primitive(
        "star-rating",
        options={
            "value": "number",
            "default_value": "number",
            "on_value_change": "callback",
        },
        controlled=["value"],
        state=lambda options: {
            "value": js.coalesce(options.value, options.default_value, 0),
            "focused": None,
        },
        api=rating_api,
        slots={
            "root": rx.ui.slot(
                role="radiogroup",
                # A radio group moves with keys: say which part handles them.
                keys={"none": "Each star handles the arrow keys."},
            ),
            "star": rx.ui.slot(
                props={"value": "string"},
                role="radio",
                focus="roving",
                attrs=lambda state, part: {
                    "type": "button",
                    "aria-checked": js.string(js.number(part.key) == state.value),
                    "tabindex": part.api.roving.tab_index(state, part),
                    "data-filled": js.cond(js.number(part.key) <= state.value, ""),
                },
                press=lambda part, event: part.api.rate(js.number(part.key), event),
                on={
                    "keydown": lambda event, part: js.if_(
                        part.el, lambda: js.do(part.api.keydown(event, part.el))
                    )
                },
                bind=lambda el, part: part.api.roving.bind(el, part),
            ),
        },
    )
    stars = star_rating.create_parts(root="div", star="button")

    knob = rx.ui.primitives.slider.create_parts(
        root="div", control="div", track="div", thumb="div", thumb_input="input"
    )
    # The slider has no wheel, so the knob adds one on its api: a controller
    # of its own, stepped by UI SDK's numbers.
    knob_controller = js.once(rx.ui.core.entry("slider").create_slider_controller())
    numbers = rx.ui.core.entry("number")

    def knob_wheel(el):
        """Step the knob with the wheel, without scrolling the page.

        Args:
            el: The element the wheel turns the knob over.

        Returns:
            What removes the listener.
        """

        def turn(event):
            js.do(event.prevent_default())
            js.do(
                knob_controller.set_value(
                    numbers.step_by(
                        knob_controller.get_value(),
                        {
                            # Shift turns a wheel sideways: deltaY is 0.
                            "direction": js.cond(
                                js.cond(event.delta_y, event.delta_y, event.delta_x)
                                < 0,
                                1,
                                -1,
                            ),
                            "size": js.cond(event.shift_key, "large", "step"),
                        },
                        {"min": 0, "max": 100, "step": 1},
                    ),
                    reason="wheel",
                    event=event,
                )
            )

        listener = js.const("listener", turn)
        js.do(el.add_event_listener("wheel", listener, passive=False))
        return lambda: js.do(el.remove_event_listener("wheel", listener))

    knob_wheel_ref = js.once(knob_wheel)

    # UI SDK's own primitives, given parts of the page's own as createParts
    # gives them: elements, and nothing of the components rx.ui wraps.
    sdk_checkbox = rx.ui.primitives.checkbox.create_parts(
        root="button", indicator="span"
    )
    sdk_toggle = rx.ui.primitives.toggle.create_parts(root="button")
    sdk_number = rx.ui.primitives.number_input.create_parts(
        root="div",
        group="div",
        control="input",
        increment="button",
        decrement="button",
    )
    sdk_tabs = rx.ui.primitives.tabs.create_parts(
        root="div", list="div", tab="button", panel="div"
    )

    # Primitives without a root slot: their root only shares the instance.
    sdk_dialog = rx.ui.primitives.dialog.create_parts(
        trigger="button", content="div", title="h2", close="button"
    )
    sdk_menu = rx.ui.primitives.menu.create_parts(
        trigger="button", content="div", item="div"
    )

    sdk_listbox = rx.ui.primitives.listbox.create_parts(root="div", item="div")
    sdk_accordion = rx.ui.primitives.accordion.create_parts(
        root="div", item="div", header="h3", trigger="button", panel="div"
    )
    sdk_popover = rx.ui.primitives.popover.create_parts(
        trigger="button", content="div", title="h2", close="button"
    )
    sdk_tooltip = rx.ui.primitives.tooltip.create_parts(trigger="button", content="div")

    def sdk_primitives():
        """Render a few of UI SDK's primitives with bare parts.

        Returns:
            The section.
        """
        return rx.el.section(
            # Bare, the box is as big as what it holds: its indicator, while
            # it is checked, and its label.
            sdk_checkbox.root(
                sdk_checkbox.indicator("✓", id="checkbox-mark"),
                "Agree",
                id="sdk-checkbox",
            ),
            sdk_toggle.root("Bold", id="sdk-toggle"),
            sdk_number.root(
                sdk_number.group(
                    sdk_number.decrement("-", aria_label="Less", id="sdk-less"),
                    sdk_number.control(aria_label="Count", id="sdk-count"),
                    sdk_number.increment("+", aria_label="More", id="sdk-more"),
                ),
                default_value=5,
                min=0,
                max=10,
            ),
            sdk_tabs.root(
                sdk_tabs.list(
                    sdk_tabs.tab("One", value="one"),
                    sdk_tabs.tab("Two", value="two"),
                    aria_label="Pages",
                ),
                sdk_tabs.panel("First", value="one", id="sdk-panel-one"),
                sdk_tabs.panel("Second", value="two", id="sdk-panel-two"),
                default_value="one",
            ),
            sdk_dialog.root(
                sdk_dialog.trigger("Open dialog"),
                sdk_dialog.content(
                    sdk_dialog.title("Settings"),
                    sdk_dialog.close("Done"),
                    id="sdk-dialog",
                ),
            ),
            sdk_menu.root(
                sdk_menu.trigger("Actions"),
                sdk_menu.content(
                    sdk_menu.item("Copy", value="copy"),
                    sdk_menu.item("Paste", value="paste"),
                ),
                on_action=PrimitiveState.run_action,
            ),
            rx.el.span(PrimitiveState.action, id="sdk-action"),
            sdk_listbox.root(
                sdk_listbox.item("Red", value="red"),
                sdk_listbox.item("Green", value="green"),
                sdk_listbox.item("Blue", value="blue"),
                aria_label="Colors",
                default_value="green",
            ),
            sdk_accordion.root(
                *[
                    sdk_accordion.item(
                        sdk_accordion.header(sdk_accordion.trigger(title)),
                        sdk_accordion.panel(f"About {title}"),
                        value=title.lower(),
                    )
                    for title in ("Shipping", "Returns")
                ],
            ),
            sdk_popover.root(
                sdk_popover.trigger("Filters"),
                sdk_popover.content(
                    sdk_popover.title("Filter by"),
                    sdk_popover.close("Apply"),
                ),
            ),
            sdk_tooltip.root(
                sdk_tooltip.trigger("Save"),
                sdk_tooltip.content("Save the draft"),
                delay=0,
            ),
            id="sdk-primitives",
        )

    class PrimitiveState(rx.State):
        """What the rating and the knob are bound to."""

        stars: rx.Field[int] = rx.field(2)
        stars_reason: rx.Field[str] = rx.field("")
        gain: rx.Field[float] = rx.field(40)
        committed: rx.Field[float] = rx.field(40)
        gain_reason: rx.Field[str] = rx.field("")
        action: rx.Field[str] = rx.field("")
        knob_locked: rx.Field[bool] = rx.field(False)

        @rx.event
        def lock_knob(self):
            """Disable the knob."""
            self.knob_locked = True

        @rx.event
        def run_action(self, value: str):
            """Keep the action a menu ran.

            Args:
                value: The value of its item.
            """
            self.action = value

        @rx.event
        def set_stars(self, value: int, details: ChangeDetails):
            """Follow the rating.

            Args:
                value: The stars.
                details: What changed them.
            """
            self.stars = value
            self.stars_reason = f"{details['reason']} {details['source']}"

        @rx.event
        def set_gain(self, value: float, details: ChangeDetails):
            """Follow the knob while it turns.

            Args:
                value: The gain.
                details: What changed it.
            """
            self.gain = value
            self.gain_reason = f"{details['reason']} {details['source']}"
            # A wheel step or a reset changes the value through the api,
            # which commits nothing: each is final.
            if details["reason"] in ("wheel", "reset"):
                self.committed = value

        @rx.event
        def commit_gain(self, value: float):
            """Keep the gain the knob settles on.

            Args:
                value: The gain.
            """
            self.committed = value

    def primitives():
        """Show a primitive defined in Python, and a knob on UI SDK's slider.

        Returns:
            The page.
        """
        return rx.el.main(
            rx.ui.button("Before", id="before"),
            stars.root(
                *[
                    stars.star(
                        "★",
                        value=str(n),
                        aria_label=f"{n} stars",
                        color={
                            "default": "rgb(128, 128, 128)",
                            "[data-filled]": tokens.accent[9],
                        },
                    )
                    for n in range(1, 6)
                ],
                id="stars",
                aria_label="Stars",
                display="flex",
                value=PrimitiveState.stars,
                on_value_change=PrimitiveState.set_stars,
                slots={"star-rating-star": {"font_size": "24px"}},
            ),
            rx.el.span(PrimitiveState.stars, id="stars-value"),
            rx.el.span(PrimitiveState.stars_reason, id="stars-reason"),
            knob.root(
                knob.control(
                    knob.track(
                        # The dial, turned by the slider's value: from -135 to
                        # 135 degrees across 0 to 100.
                        lambda state: rx.fragment(
                            rx.ui.box(
                                rx.ui.box(
                                    width="4px",
                                    height="40%",
                                    margin="0 auto",
                                    background_color=tokens.gray[12],
                                ),
                                id="dial",
                                width="100%",
                                height="100%",
                                border_radius="50%",
                                background_color=tokens.accent[9],
                                rotate=(state.value.to(float) * 2.7 - 135).to_string()
                                + "deg",
                            ),
                            # Twice as tall as the knob, it covers the knob
                            # wherever the value puts it, so a press anywhere
                            # drags from where it lands.
                            knob.thumb(
                                knob.thumb_input(aria_label="Gain", id="gain-input"),
                                width="100%",
                                height="200%",
                                background_color="transparent",
                                border="none",
                                border_radius="0",
                            ),
                        ),
                        width="100%",
                        height="100%",
                        background_color="transparent",
                    ),
                    id="knob-control",
                    width="64px",
                    height="64px",
                    overflow="hidden",
                    border_radius="50%",
                    # The range input inside the thumb takes the focus, and is
                    # hidden: the knob shows it.
                    outline={
                        "default": "none",
                        ":has(:focus-visible)": f"2px solid {tokens.focus[8]}",
                    },
                    outline_offset="2px",
                ),
                # The values made once belong to the element that reads them:
                # the root reads both, so the wheel steps its own controller.
                custom_attrs={"ref": knob_wheel_ref},
                # A Reflex trigger reaches the controller too.
                # Its argument is Reflex's event data: read its keys as written.
                on_double_click=js.function(
                    lambda event: js.do(
                        knob_controller.set_value(
                            js.cond(event["shift_key"], 0, 50), reason="reset"
                        )
                    )
                ),
                disabled=PrimitiveState.knob_locked,
                width="64px",
                min_width="0",
                orientation="vertical",
                min=0,
                max=100,
                controller=knob_controller,
                format=knob_js.gain_text,
                value=PrimitiveState.gain,
                on_value_change=PrimitiveState.set_gain,
                on_value_commit=PrimitiveState.commit_gain,
            ),
            rx.el.span(PrimitiveState.gain, id="gain"),
            rx.el.span(PrimitiveState.committed, id="committed"),
            rx.el.span(PrimitiveState.gain_reason, id="gain-reason"),
            rx.el.button("Lock the knob", on_click=PrimitiveState.lock_knob),
            sdk_primitives(),
            rx.el.span(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
        )

    # The style of the app for a component of the wave, as an app writes it.
    app = rx.App(
        stylesheets=["unlayered.css"],
        style={rx.ui.heading: {"text_transform": "uppercase"}},
        api_transformer=movies_api(),
    )
    app.add_page(index)
    app.add_page(wave, route="/wave")
    app.add_page(actions, route="/actions")
    app.add_page(controls, route="/controls")
    app.add_page(overlays, route="/overlays")
    app.add_page(panel, route="/panel")
    app.add_page(inputs, route="/inputs")
    app.add_page(collections, route="/collections")
    app.add_page(navigation, route="/navigation")
    app.add_page(navigation_feedback, route="/navigation-feedback")
    app.add_page(navigation_bars, route="/navigation-bars")
    app.add_page(navigation_menus, route="/navigation-menus")
    app.add_page(navigation_layout, route="/navigation-layout")
    app.add_page(navigation_timelines, route="/navigation-timelines")
    app.add_page(dates, route="/dates")
    app.add_page(literal, route="/literal")
    app.add_page(styled, route="/styled")
    app.add_page(theme, route="/theme")
    app.add_page(sweep, route="/sweep")
    app.add_page(primitives, route="/primitives")
    if radix:
        app.add_page(mixed, route="/mixed")

        class ThemeState(rx.State):
            accent: str = "red"
            appearance: str = "inherit"

            @rx.event
            def change(self):
                self.accent = "green"
                self.appearance = "dark"

        def bound():
            return rx.el.main(
                rx.ui.theme(
                    probe("bound-probe"),
                    accent_color=ThemeState.accent,  # pyright: ignore [reportArgumentType]
                    gray_color="slate",
                    appearance=ThemeState.appearance,  # pyright: ignore [reportArgumentType]
                    id="bound",
                ),
                Chip.create("bound", id="chip-bound", color_scheme=ThemeState.accent),
                rx.el.button("change", id="change", on_click=ThemeState.change),
            )

        app.add_page(bound, route="/bound")

    config = rx.config.get_config()
    config.plugins = [
        rx.plugins.UIPlugin(theme=rx.ui.Theme(accent_color="indigo", radius="large")),  # pyright: ignore[reportPrivateImportUsage]
        rx.plugins.TailwindV4Plugin(),
    ]
    if radix:
        # Its own theme is blue: the theme of rx.ui is the one a page follows.
        config.plugins.append(rx.plugins.RadixThemesPlugin())


def _run(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
    radix: bool,
) -> Generator[AppHarness, None, None]:
    """Run the shared app in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.
        radix: Whether the app also has Radix Themes.

    Yields:
        The running harness.
    """
    name = f"ui_{'mixed' if radix else 'components'}_{app_harness_env.__name__.lower()}"
    with app_harness_env.create(
        root=tmp_path_factory.mktemp(name),
        app_name=name,
        app_source=functools.partial(UIComponentsApp, radix=radix),
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


@pytest.fixture(scope="module")
def ui_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the shared app in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    yield from _run(app_harness_env, tmp_path_factory, radix=False)


@pytest.fixture(scope="module")
def mixed_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the shared app beside Radix Themes, in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    yield from _run(app_harness_env, tmp_path_factory, radix=True)


@pytest.fixture
def prod_app(ui_app: AppHarness) -> AppHarness:
    """Skip a test of the production build when the app runs in dev.

    Args:
        ui_app: The running harness.

    Returns:
        The harness, running a production build.
    """
    if not isinstance(ui_app, AppHarnessProd):
        pytest.skip("only a production build is prerendered and bundled")
    return ui_app


def _computed_styles(
    page: Page, elements: dict[str, dict[str, str]]
) -> dict[str, dict[str, str]]:
    """Read the computed style of elements of the page.

    Args:
        page: A page of the app.
        elements: The properties to read, as the keys of a dict, by element id.

    Returns:
        The properties as the browser computed them, by element id.
    """
    return page.evaluate(
        """(elements) => Object.fromEntries(
            Object.entries(elements).map(([id, properties]) => {
                const style = getComputedStyle(document.getElementById(id));
                return [
                    id,
                    Object.fromEntries(
                        Object.keys(properties).map((name) => [
                            name,
                            style.getPropertyValue(name),
                        ]),
                    ),
                ];
            }),
        )""",
        elements,
    )


def test_box_is_styled_in_cascade_order(ui_app: AppHarness, page: Page):
    """The box is a styled div, between the resets and the utilities."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url)
    # In dev the styles of a page arrive once its module was compiled.
    expect(page.locator("#styled")).to_have_css("padding", "4px")
    assert _computed_styles(page, BOX_STYLES) == BOX_STYLES
    assert page.locator("#plain").evaluate("(box) => box.tagName") == "DIV"


def test_first_paint_is_styled_without_javascript(
    prod_app: AppHarness, browser: Browser
):
    """The prerendered page links the styles and carries the class names."""
    assert prod_app.frontend_url is not None
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(prod_app.frontend_url)
        # Evaluating in the page still works: only its own scripts are off.
        assert _computed_styles(page, BOX_STYLES) == BOX_STYLES
    finally:
        context.close()


def _client_files(harness: AppHarness) -> dict[str, bytes]:
    """Read what the production build serves to the browser.

    Args:
        harness: A harness running a production build.

    Returns:
        The content of every file, by path. The compressed copies are left
        out: each is derived from a file that is included.
    """
    client = harness.app_path / ".web" / "build" / "client"
    return {
        path.relative_to(client).as_posix(): path.read_bytes()
        for path in sorted(client.rglob("*"))
        if path.is_file() and path.suffix != ".gz"
    }


def _styled_url(harness: AppHarness) -> str:
    """Get the address of the styled page.

    Args:
        harness: The running harness.

    Returns:
        The address.
    """
    assert harness.frontend_url is not None
    return harness.frontend_url.rstrip("/") + "/styled/"


def test_styles_follow_the_viewport_the_state_and_the_pointer(
    ui_app: AppHarness, page: Page
):
    """Every kind of style applies where and when it should."""
    page.set_viewport_size({"width": 400, "height": 600})
    page.goto(_styled_url(ui_app))
    # In dev the styles of a page arrive once its module was compiled.
    expect(page.locator("#tone")).to_have_css("padding", "1px")
    assert _computed_styles(page, STYLED) == STYLED

    page.set_viewport_size({"width": 1280, "height": 600})
    expect(page.locator("#responsive")).to_have_css("margin-top", "6px")
    assert _computed_styles(page, STYLED) == STYLED_WIDE

    page.set_viewport_size({"width": 400, "height": 600})
    page.locator("#hover").hover()
    expect(page.locator("#hover")).to_have_css("color", "rgb(255, 0, 0)")

    # The value bound to state is a custom property of the element.
    variable = "(box) => box.style.getPropertyValue('--v0')"
    assert page.locator("#var").evaluate(variable) == "100px"
    page.locator("#change").click()
    expect(page.locator("#var")).to_have_css("width", "200px")
    assert _computed_styles(page, STYLED) == STYLED_CHANGED
    assert page.locator("#var").evaluate(variable) == "200px"


def test_equal_styles_share_one_declaration(ui_app: AppHarness, page: Page):
    """A hundred rows with one style declare it once and carry the same classes."""
    web = ui_app.app_path / ".web"

    def declarations(path: Path) -> list[str]:
        return re.findall(r"^const sx_\w+ = .*$", path.read_text(), re.MULTILINE)

    (route,) = (web / "app" / "routes").glob("*styled*.jsx")
    assert declarations(route) == STYLED_PAGE_DECLARATIONS
    name = ui_app.app_name
    assert declarations(web / "app_components" / name / f"{name}.jsx") == [
        *WAVE_MEMO_DECLARATIONS,
        *ACTIONS_MEMO_DECLARATIONS,
        *CONTROLS_MEMO_DECLARATIONS,
        *PANEL_MEMO_DECLARATIONS,
        *INPUTS_MEMO_DECLARATIONS,
        *COLLECTIONS_MEMO_DECLARATIONS,
        *NAVIGATION_MEMO_DECLARATIONS,
        *DATES_MEMO_DECLARATIONS,
        *STYLED_MEMO_DECLARATIONS,
        *PRIMITIVES_MEMO_DECLARATIONS,
    ]

    page.goto(_styled_url(ui_app))
    rows = page.locator(".row")
    expect(rows).to_have_count(100)
    class_names = set(rows.evaluate_all("(rows) => rows.map((row) => row.className)"))
    assert len(class_names) == 1
    (class_name,) = class_names
    # Its own class, then display, box-sizing, the four sides of the padding and
    # the opacity. While developing, StyleX names the declaration ahead of them.
    assert re.fullmatch(r"row (\w+__sx_e9f4c4c063\.s )?x\w+( x\w+){6}", class_name), (
        class_name
    )
    expect(rows.first).to_have_css("padding", "3px")


def _scripts(harness: AppHarness) -> dict[str, str]:
    """Read the scripts the production build serves to the browser.

    Args:
        harness: A harness running a production build.

    Returns:
        The source of every script, by path.
    """
    return {
        name: content.decode()
        for name, content in _client_files(harness).items()
        if name.endswith(".js")
    }


def test_literal_page_folds_to_class_names(prod_app: AppHarness, page: Page):
    """StyleX leaves a class name string in the page, and none of itself."""
    assert prod_app.frontend_url is not None
    page.goto(prod_app.frontend_url.rstrip("/") + "/literal/")
    box = page.locator("#literal")
    expect(box).to_have_css("padding", "6px")
    class_name = box.get_attribute("class")
    assert class_name is not None
    # Six atomic classes: display, box-sizing and the four sides of the padding.
    assert re.fullmatch(r"x\w+( x\w+){5}", class_name), class_name

    scripts = _scripts(prod_app)
    literal_chunks = [name for name in scripts if name.startswith("assets/_literal_")]
    assert len(literal_chunks) == 1, sorted(scripts)
    # The chunk of the page holds the folded string once, and nothing else
    # that names a class.
    assert re.findall(r"className:`([^`]*)`", scripts[literal_chunks[0]]) == [
        class_name
    ]


def test_no_page_ships_the_stylex_runtime(prod_app: AppHarness):
    """Styles bound to state are compiled away too.

    A value bound to state is a custom property, and a variant bound to state
    indexes a table of folded class names, so no script holds a call into
    StyleX: neither the literal page nor the styled one, whose element holds
    the table.
    """
    scripts = _scripts(prod_app)
    # No script holds the StyleX runtime, whose name minifying leaves alone.
    assert [
        name for name, code in scripts.items() if re.search(r"stylex|styleq", code)
    ] == []
    # A compiled style is only kept where a theme reads it: a theme is
    # declared in a module of its own, so its classes are joined when the
    # page loads. The pages without a theme of their own hold none.
    assert [
        name
        for name, code in scripts.items()
        if name.startswith(("assets/_literal_", "assets/_styled_", "assets/_index"))
        and "$$css" in code
    ] == []
    # The table of the variant, in the chunk that renders the element: the
    # class names of each value. The element is in the module of the
    # components the app keeps apart from their pages, which two pages load.
    tables = [
        (name.split("-")[0], table)
        for name, code in scripts.items()
        for table in re.findall(r"\{__proto__:null,calm:.*?,loud:.*?\}[^}]*\}", code)
    ]
    ((chunk, table),) = tables
    assert chunk == f"assets/{prod_app.app_name}"
    assert re.fullmatch(
        r"\{__proto__:null,calm:\{className:`x\w+ x\w+`\}\.className,"
        r"loud:\{className:`x\w+ x\w+`\}\.className\}",
        table,
    ), table


def test_no_script_ships_emotion(prod_app: AppHarness, page: Page):
    """An app built from rx.ui has no ``css`` prop, so nothing imports Emotion.

    Neither do the parts every app with state gets from Reflex itself: the
    connection indicator and the error boundary are styled by a stylesheet
    React keeps in the document head.
    """
    scripts = _scripts(prod_app)
    assert [
        name
        for name, code in scripts.items()
        if re.search(r"emotion", name + code, re.IGNORECASE)
    ] == []

    page.goto(_styled_url(prod_app))
    expect(page.locator("#var")).to_have_css("width", "100px")
    assert page.locator(".rx-connection-pulser").evaluate(
        """(pulser) => {
            const style = getComputedStyle(pulser);
            return [style.position, style.height];
        }"""
    ) == ["fixed", "0px"]
    assert page.locator("style[data-emotion]").count() == 0


def _digests(files: dict[str, bytes]) -> dict[str, str]:
    """Reduce files to what tells two versions of one apart.

    Args:
        files: The content of every file, by path.

    Returns:
        The digest of every file, by path.
    """
    return {
        name: hashlib.sha256(content).hexdigest() for name, content in files.items()
    }


def _rebuild_literal_page(harness: AppHarness, old: str, new: str) -> dict[str, str]:
    """Change a style of the compiled literal page and build again.

    Args:
        harness: A harness running a production build.
        old: The style as the page declares it.
        new: The style to declare instead.

    Returns:
        The digest of every file of the new build, by path.
    """
    routes = harness.app_path / ".web" / "app" / "routes"
    (page,) = routes.glob("*literal*.jsx")
    source = page.read_text()
    assert source.count(old) == 1, source
    page.write_text(source.replace(old, new))
    with chdir(harness.app_path):
        build.build()
    return _digests(_client_files(harness))


def test_changed_style_renames_every_changed_file(prod_app: AppHarness, tmp_path: Path):
    """A browser never keeps a stale file under the name of a new one.

    StyleX renames the stylesheet after the chunks were named, and writes the
    new name into the chunk that links it.
    """
    static = prod_app.app_path / ".web" / "build" / "client"
    # Outside the web directory: a build removes its output, and Tailwind
    # reads class names from every file beside it.
    kept = tmp_path / "client"
    shutil.copytree(static, kept)
    before = _digests(_client_files(prod_app))
    try:
        after = _rebuild_literal_page(prod_app, LITERAL_STYLE, CHANGED_STYLE)
        restored = _rebuild_literal_page(prod_app, CHANGED_STYLE, LITERAL_STYLE)
    finally:
        # The other tests of the module read the build the harness serves.
        shutil.rmtree(static)
        shutil.move(kept, static)

    def named(digests: dict[str, str]) -> dict[str, str]:
        # A document is addressed by its route and is not cached by its name.
        return {
            name: digest
            for name, digest in digests.items()
            if not name.endswith(".html")
        }

    before, after, restored = named(before), named(after), named(restored)
    changed_in_place = sorted(
        name for name, digest in after.items() if before.get(name, digest) != digest
    )
    assert changed_in_place == []
    renamed = sorted(Path(name).name.split("-")[0] for name in after.keys() - before)
    assert renamed == [
        "__reflex_global_styles",
        "_literal_._index",
        "manifest",
        "root",
    ]
    # The same styles build the same files: a name is a function of content.
    assert restored == before


# What each probe of the theme page reads, and through which token.
PROBE_PROPERTIES = (
    "color",
    "background-color",
    "border-top-left-radius",
    "padding-top",
    "font-size",
)

# The probes under the theme of the app, indigo and large, in each color mode.
APP_PROBE = {
    mode: {
        "color": INDIGO_11[mode],
        "background-color": SLATE_2[mode],
        "border-top-left-radius": "9px",
        "padding-top": "16px",
        "font-size": "14px",
    }
    for mode in ("light", "dark")
}

# The probes under the nested theme: red, full, 110% and always dark.
NESTED_PROBE = {
    "color": RED_11["dark"],
    # The gray is the one around the theme, as an accent does not set it.
    "background-color": SLATE_2["dark"],
    "border-top-left-radius": "9.9px",
    "padding-top": "17.6px",
    "font-size": "15.4px",
}


def _probes(page: Page) -> dict[str, dict[str, str]]:
    """Read the probes of the theme page.

    Args:
        page: A page showing the theme page of the app.

    Returns:
        The properties in PROBE_PROPERTIES as the browser computed them, by
        probe id.
    """
    return page.evaluate(
        """(properties) => Object.fromEntries(
            [...document.querySelectorAll('[id$="-probe"]')].map((probe) => {
                const style = getComputedStyle(probe);
                return [
                    probe.id,
                    Object.fromEntries(
                        properties.map((name) => [name, style.getPropertyValue(name)]),
                    ),
                ];
            }),
        )""",
        list(PROBE_PROPERTIES),
    )


def _goto_theme_page(harness: AppHarness, page: Page) -> None:
    """Show the theme page, styled.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/theme/")
    # In dev the styles of a page arrive once its module was compiled.
    expect(page.locator("#nested-probe")).to_have_css("font-size", "15.4px")


def test_nested_theme_overrides_its_subtree_only(ui_app: AppHarness, page: Page):
    """The theme of the plugin is around the page, and a nested one inside it."""
    _goto_theme_page(ui_app, page)
    page.locator("#popover").evaluate("(popover) => popover.showPopover()")
    assert _probes(page) == {
        "root-probe": APP_PROBE["light"],
        "nested-probe": NESTED_PROBE,
        # The browser renders a popover in the top layer, outside the theme
        # element: it inherits from where it is declared all the same.
        "popover-probe": NESTED_PROBE,
        "after-probe": APP_PROBE["light"],
    }
    themes = page.evaluate(
        """() => [...document.querySelectorAll(".reflex-ui-theme")].map((theme) => {
            const style = getComputedStyle(theme);
            const parent = theme.parentElement;
            return [
                theme.id,
                style.colorScheme,
                style.backgroundColor,
                style.minHeight,
                parent.classList.contains("dark"),
                getComputedStyle(parent).display,
            ];
        })"""
    )
    # Text selected inside a theme has the color of its focus ring.
    selection = page.evaluate(
        """() => ["root-probe", "nested-probe"].map((id) => {
            const probe = document.getElementById(id);
            const reference = probe.appendChild(document.createElement("i"));
            reference.style.color = "var(--focus-a5)";
            return [
                getComputedStyle(probe, "::selection").backgroundColor,
                getComputedStyle(reference).color,
            ];
        })"""
    )
    # Indigo a5 of the light scale, and red a5 of the dark one.
    assert selection == [
        ["rgba(0, 68, 255, 0.176)", "rgba(0, 68, 255, 0.176)"],
        ["rgba(255, 32, 71, 0.337)", "rgba(255, 32, 71, 0.337)"],
    ]
    viewport = page.viewport_size
    assert viewport is not None
    assert themes == [
        # The background of a light theme is white, and of a dark one its
        # darkest gray: slate here. Only the theme of the app fills the page.
        ["", "light", "rgb(255, 255, 255)", f"{viewport['height']}px", False, "block"],
        # The class of an appearance is on an element without a box.
        ["nested", "dark", "rgb(17, 17, 19)", "0px", True, "contents"],
    ]


def test_color_mode_toggle_flips_the_palette(ui_app: AppHarness, page: Page):
    """A color is one value for both modes, chosen by the class of the page."""
    _goto_theme_page(ui_app, page)
    html = page.locator("html")
    expect(html).to_have_class("light")
    assert _probes(page)["root-probe"] == APP_PROBE["light"]
    page.locator("#toggle").click()
    expect(html).to_have_class("dark")
    assert _probes(page) == {
        "root-probe": APP_PROBE["dark"],
        # A theme with an appearance of its own keeps it.
        "nested-probe": NESTED_PROBE,
        "popover-probe": NESTED_PROBE,
        "after-probe": APP_PROBE["dark"],
    }
    page.locator("#toggle").click()
    expect(html).to_have_class("light")
    assert _probes(page)["root-probe"] == APP_PROBE["light"]


def test_prerendered_theme_page_is_themed_without_javascript(
    prod_app: AppHarness, browser: Browser
):
    """The theme is class names in the document, and needs no script."""
    assert prod_app.frontend_url is not None
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(prod_app.frontend_url.rstrip("/") + "/theme/")
        # Nothing has set the class of a color mode: the page is light.
        assert page.locator("html").get_attribute("class") is None
        assert _probes(page) == {
            "root-probe": APP_PROBE["light"],
            "nested-probe": NESTED_PROBE,
            "popover-probe": NESTED_PROBE,
            "after-probe": APP_PROBE["light"],
        }
    finally:
        context.close()


# The themes of the sweep page, as the app builds them.
SWEEP_DEFAULTS = {
    "accent_color": "indigo",
    "gray_color": "auto",
    "radius": "medium",
    "scaling": "100%",
    "panel_background": "translucent",
}
SWEEP_CONFIGS: list[dict[str, str]] = [
    {**SWEEP_DEFAULTS, **variation}
    for variation in (
        *(
            {"accent_color": accent, "appearance": appearance}
            for accent in _radix_tokens.ACCENT_THEMES
            for appearance in ("light", "dark")
        ),
        *(
            {"gray_color": gray, "appearance": appearance}
            for gray in _radix_tokens.GRAY_THEMES
            for appearance in ("light", "dark")
        ),
        *({"radius": radius} for radius in _radix_tokens.RADIUS_THEMES),
        *({"scaling": scaling} for scaling in _radix_tokens.SCALING_THEMES),
        *(
            {"panel_background": panel}
            for panel in _radix_tokens.PANEL_BACKGROUND_THEMES
        ),
    )
]

# Every custom property Radix Themes defines: the modules add two of their
# own, through which a theme switches the background of its panels.
SWEEP_NAMES = [
    name
    for _, names in _radix_tokens.VAR_GROUPS.values()
    for name in names
    if name not in ("--panel-solid", "--color-panel-if-solid")
]

READ_SWEEP = """async ([scripts, names, prefix]) => {
    const { labels, mount, read } = await import(scripts + "probe.js");
    const container = document.createElement("div");
    const probes = mount(container, names);
    const themes = [...document.querySelectorAll(`[data-sweep][id^="${prefix}-"]`)];
    return {
        labels: labels(names),
        themes: themes.map((theme) => {
            theme.append(container);
            return [theme.id, theme.dataset.sweep, read(probes, theme)];
        }),
    };
}"""


def _serve_sweep_script(route: Route) -> None:
    """Answer a request for a script of the token sweep with the file.

    Args:
        route: The intercepted request.
    """
    name = route.request.url.rsplit("/", 1)[1]
    route.fulfill(path=SWEEP_HARNESS / name, content_type="text/javascript")


def _read_sweep(harness: AppHarness, page: Page, prefix: str) -> dict[str, Any]:
    """Read every custom property under every theme of the sweep page.

    Args:
        harness: The running harness.
        page: The page to navigate.
        prefix: What the ids of the themes to read start with: ``ui`` for the
            ones of rx.ui, ``radix`` for the ones of Radix Themes.

    Returns:
        The names of the values, and the id, the options and the values of
        each theme.
    """
    assert harness.frontend_url is not None
    page.route(f"**{SWEEP_SCRIPTS}*", _serve_sweep_script)
    page.goto(harness.frontend_url.rstrip("/") + "/sweep/")
    # In dev the styles of a page arrive once its module was compiled.
    expect(page.locator("#ui-0")).to_have_css("overflow-wrap", "break-word")
    return page.evaluate(READ_SWEEP, [SWEEP_SCRIPTS, SWEEP_NAMES, prefix])


def _sweep_differences(
    reference: dict[str, Any], ours: dict[str, Any]
) -> list[tuple[str, str, str, str]]:
    """List where two readings of the sweep page differ.

    Args:
        reference: The reading under the themes of Radix Themes.
        ours: A reading under the themes of rx.ui.

    Returns:
        The options, the name of the value, the value under Radix Themes and
        the value under rx.ui, for each difference.
    """
    return [
        (config, label, expected, value)
        for (_, config, expected_values), (_, _, values) in zip(
            reference["themes"], ours["themes"], strict=True
        )
        for label, expected, value in zip(
            reference["labels"], expected_values, values, strict=True
        )
        if expected != value
    ]


def test_tokens_resolve_as_under_radix_themes(
    ui_app: AppHarness, mixed_app: AppHarness, page: Page
):
    """Every custom property has the value Radix Themes gives it.

    The same themes are read under ``rx.theme`` and under ``rx.ui.theme`` on
    one page, and under ``rx.ui.theme`` in the app without Radix Themes. What
    may differ is listed with its reason in the exceptions of the javascript
    package, which the script that reads the values applies.
    """
    radix = _read_sweep(mixed_app, page, "radix")
    mixed = _read_sweep(mixed_app, page, "ui")
    alone = _read_sweep(ui_app, page, "ui")

    configs = [json.dumps(config) for config in SWEEP_CONFIGS]
    assert len(configs) == 76
    for reading, prefix in ((radix, "radix"), (mixed, "ui"), (alone, "ui")):
        assert [theme[:2] for theme in reading["themes"]] == [
            [f"{prefix}-{index}", config] for index, config in enumerate(configs)
        ]
    assert len(radix["labels"]) == 1068 + 11
    # A value neither side defines would compare equal: Radix defines them all.
    assert [
        (config, label, value)
        for _, config, values in radix["themes"]
        for label, value in zip(radix["labels"], values, strict=True)
        if value.startswith("INVALID")
    ] == []
    assert _sweep_differences(radix, mixed) == []
    assert _sweep_differences(radix, alone) == []


def test_radix_components_follow_the_rx_ui_theme(mixed_app: AppHarness, page: Page):
    """On a page with both, a Radix button and an rx.ui box show one palette."""
    assert mixed_app.frontend_url is not None
    page.goto(mixed_app.frontend_url.rstrip("/") + "/mixed/")
    expect(page.locator("#ui-box")).to_have_css("color", INDIGO_11["light"])
    accents = page.evaluate(
        """() => ["radix-button", "ui-box"].map((id) =>
            getComputedStyle(document.getElementById(id)).getPropertyValue("--accent-9"),
        )"""
    )
    # Indigo, the accent of the rx.ui theme, and not the blue of the Radix one.
    assert accents == ["#3e63dd", "#3e63dd"]
    expect(page.locator("#radix-button")).to_have_css(
        "background-color", "rgb(62, 99, 221)"
    )

    # A nested rx.ui theme is to the Radix components inside it what a nested
    # Radix theme is: its accent, and the dark scale of a color of their own.
    def read(theme: str) -> list[list[str]]:
        return page.locator(f"#{theme}").evaluate(
            """(theme) => [theme, ...theme.querySelectorAll("button")].map((element) => {
                const style = getComputedStyle(element);
                return [style.backgroundColor, style.color];
            })"""
        )

    in_ui_theme = read("ui-dark")
    assert in_ui_theme == [
        # The theme itself, its red button and its soft green button: slate 1
        # and 12, red 9, then green a3 and a11, all of the dark scales.
        ["rgb(17, 17, 19)", "rgb(237, 238, 240)"],
        ["rgb(229, 72, 77)", "rgb(255, 255, 255)"],
        ["rgba(34, 255, 153, 0.118)", "rgba(70, 254, 165, 0.83)"],
    ]
    assert in_ui_theme == read("radix-dark")


def test_theme_bound_to_state_follows_it(mixed_app: AppHarness, page: Page):
    """Every accent is on the page, and the browser applies the one in state."""
    assert mixed_app.frontend_url is not None
    page.goto(mixed_app.frontend_url.rstrip("/") + "/bound/")
    probe = page.locator("#bound-probe")
    expect(probe).to_have_css("color", RED_11["light"])

    def read() -> list[str]:
        return page.locator("#bound").evaluate(
            """(theme) => [
                getComputedStyle(theme.querySelector("#bound-probe")).backgroundColor,
                getComputedStyle(theme).colorScheme,
                getComputedStyle(theme).backgroundColor,
                [...theme.parentElement.classList].filter((name) =>
                    ["inherit", "light", "dark"].includes(name),
                ).join(" "),
                getComputedStyle(theme.parentElement).display,
            ]"""
        )

    # The appearance of the page, and no background of its own.
    assert read() == [
        SLATE_2["light"],
        "light",
        "rgba(0, 0, 0, 0)",
        "inherit",
        "contents",
    ]
    # A component with a color bound to the same state: red 9.
    chip = page.locator("#chip-bound")
    expect(chip).to_have_css("background-color", "rgb(229, 72, 77)")
    page.locator("#change").click()
    expect(probe).to_have_css("color", "rgb(61, 214, 140)")
    # Green 9, and step 8 of the focus ring that follows it.
    expect(chip).to_have_css("background-color", "rgb(48, 164, 108)")
    expect(chip).to_have_css("outline-color", "rgb(91, 185, 139)")
    assert read() == [SLATE_2["dark"], "dark", "rgb(17, 17, 19)", "dark", "contents"]


def test_color_scheme_is_the_accent_of_one_element(ui_app: AppHarness, page: Page):
    """A component with a color follows it, and the focus ring with it."""
    _goto_theme_page(ui_app, page)
    # Step 9 of the accent, then step 8 of the focus ring. The theme is
    # indigo, and its gray is slate: a gray component keeps the indigo focus.
    assert page.evaluate(
        """() => Object.fromEntries(
            [...document.querySelectorAll('[id^="chip-"]')].map((chip) => {
                const style = getComputedStyle(chip);
                return [chip.id, [style.backgroundColor, style.outlineColor]];
            }),
        )"""
    ) == {
        "chip-theme": ["rgb(62, 99, 221)", "rgb(141, 164, 239)"],
        "chip-red": ["rgb(229, 72, 77)", "rgb(235, 142, 144)"],
        "chip-gray": ["rgb(139, 141, 152)", "rgb(141, 164, 239)"],
    }


# What the page of the layout and typography components computes to, by id.
WAVE = {
    # The style a class adds when an app is compiled.
    "center": {
        "display": "flex",
        "align-items": "center",
        "justify-content": "center",
    },
    # The defaults of the fields of a stack: its direction and its spacing.
    "vstack": {"flex-direction": "column", "row-gap": "12px"},
    # A size per breakpoint, and the style of the app for the component.
    "heading": {"font-size": "14px", "text-transform": "uppercase"},
    # A link inside colored text has the color of the text, at full contrast.
    "link": {"color": "rgb(100, 23, 43)", "text-decoration-line": "underline"},
    # A flex container rendered as its child, a paragraph.
    "slot": {"display": "flex", "flex-direction": "column", "font-size": "20px"},
    "separator": {"display": "block", "height": "1px"},
}
WAVE_WIDE = {**WAVE, "heading": {"font-size": "35px", "text-transform": "uppercase"}}


def test_layout_and_typography_components_are_styled_and_navigate(
    ui_app: AppHarness, page: Page
):
    """The first wave of components works in a real app, in dev and prod."""
    assert ui_app.frontend_url is not None
    page.set_viewport_size({"width": 400, "height": 600})
    page.goto(ui_app.frontend_url.rstrip("/") + "/wave")
    expect(page.locator("#center")).to_have_css("display", "flex")
    assert _computed_styles(page, WAVE) == WAVE
    slot = page.locator("#slot")
    assert slot.evaluate("element => element.tagName") == "P"
    expect(slot).to_have_text("calm")

    # A prop follows the breakpoints of Radix Themes: md is 1024px.
    page.set_viewport_size({"width": 1280, "height": 600})
    expect(page.locator("#heading")).to_have_css("font-size", "35px")
    assert _computed_styles(page, WAVE_WIDE) == WAVE_WIDE

    # The link is the one of the router: the page is not loaded again. A
    # prerendered page is styled before it hydrates, and a click on the link
    # before React handles it is the browser's own: wait for React.
    page.wait_for_function(
        "Object.keys(document.querySelector('#link')).some("
        "(key) => key.startsWith('__reactProps'))"
    )
    page.evaluate("window.loadedOnce = true")
    page.locator("#link").click()
    styled = _styled_url(ui_app).rstrip("/")
    page.wait_for_url(lambda url: url.rstrip("/") == styled)
    assert page.evaluate("window.loadedOnce") is True


# What the page of the display and action components computes to, by id.
ACTIONS = {
    # The accent and the radius of one element: red 9, and a full radius.
    "save": {
        "background-color": "rgb(229, 72, 77)",
        "border-top-left-radius": "9999px",
    },
    # The padding of the class, over the one of its size, and the margins
    # that take the padding of a ghost button back.
    "add": {"padding-top": "6px", "margin-top": "-4px"},
    "card": {"padding-top": "16px", "position": "relative"},
    # An inset reaches the border of the rx.ui card around it, one pixel wide.
    "inset": {"margin-top": "-15px", "margin-left": "-15px"},
    "badge": {"color": "rgba(0, 113, 63, 0.87)"},
    "initials": {"width": "40px", "height": "40px"},
    "area": {"overflow-y": "auto", "scrollbar-width": "thin"},
    # What a surface table hands down to its header and to its last row.
    "th": {"background-color": "rgba(0, 0, 85, 0.024)", "font-weight": "700"},
    "td": {"box-shadow": "none"},
    "dt": {"color": "rgba(0, 7, 20, 0.624)"},
}


def test_display_and_action_components_work_in_an_app(ui_app: AppHarness, page: Page):
    """The second wave of components works in a real app, in dev and prod."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/actions")
    save = page.locator("#save")
    expect(save).to_have_css("background-color", "rgb(229, 72, 77)")
    assert _computed_styles(page, ACTIONS) == ACTIONS

    # A light and a dark classic button differ by more than their colors.
    assert page.evaluate(
        """() => ["classic-light", "classic-dark"].map((id) =>
            getComputedStyle(document.getElementById(id), "::after").borderTopWidth)"""
    ) == ["2px", "1px"]

    # The keyframes of a style are compiled, and play.
    assert page.evaluate(
        """() => ["#spinner > span", "#skeleton"].map((selector) => {
            const [animation] = document.querySelector(selector).getAnimations();
            return [animation.playState, animation.effect.getTiming().duration];
        })"""
    ) == [["running", 800], ["running", 1000]]

    # A broken image gives way to its fallback: UI SDK keeps it unseen.
    expect(page.locator("#broken img")).to_have_css("opacity", "0")
    expect(page.locator("#broken").get_by_text("CD")).to_be_visible()

    # Loading follows the state: the button is disabled under a spinner.
    # So do the letters of an avatar, sized by how many they are.
    bound = page.locator("#bound > span")
    expect(bound).to_have_text("A")
    expect(bound).to_have_css("font-size", "20px")
    assert save.is_enabled()
    save.click()
    expect(bound).to_have_text("AB")
    expect(bound).to_have_css("font-size", "18px")
    expect(save).to_be_disabled()
    # UI SDK's button says it is disabled with a presence attribute.
    expect(save).to_have_attribute("data-disabled", "")
    expect(save.locator("span > span > span")).to_have_count(8)
    page.locator("#done").click()
    expect(save).to_be_enabled()
    expect(save).to_have_text("Save")


# What the page of the form controls computes to, by id.
CONTROLS = {
    "name": {"height": "30px", "font-size": "14px"},
    "plan": {"height": "32px", "padding-left": "12px"},
    "notes": {"padding-top": "5px", "resize": "none"},
    "agree": {"width": "16px", "height": "20px"},
    "alerts": {"width": "35px", "height": "20px"},
    "view": {"height": "32px", "display": "inline-grid"},
}


def test_a_control_marked_invalid_rings_red(ui_app: AppHarness, page: Page):
    """An input, a text area and a select trigger with aria-invalid have a red border, and a red ring while focused."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/controls")
    expect(page.locator("#ready")).to_have_text("ready")
    border = """selectors => selectors.map(selector => {
      const el = document.querySelector(selector);
      const box = el.matches("input, textarea") ? el.parentElement : el;
      const style = getComputedStyle(box);
      return [style.boxShadow, style.outlineStyle, style.outlineColor];
    })"""
    boxes = ["#invalid-email", "#invalid-notes", "#invalid-plan"]
    red = "rgba(210, 0, 5, 0.443) 0px 0px 0px 1px inset"
    assert page.evaluate(border, boxes) == [[red, "none", "rgb(28, 32, 36)"]] * 3
    page.locator("#invalid-email").focus()
    assert page.evaluate(border, boxes[:1]) == [[red, "solid", "rgb(235, 142, 144)"]]


def test_form_controls_work_in_an_app(ui_app: AppHarness, page: Page):
    """The form controls work in a real app, in dev and prod."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/controls")
    expect(page.locator("#ready")).to_have_text("ready")
    name = page.locator("#name")
    expect(name).to_have_value("Ada")
    assert _computed_styles(page, CONTROLS) == CONTROLS

    # A text field bound to state follows what is typed, and the state it.
    name.press("End")
    name.press_sequentially(" L")
    expect(page.locator("#name-value")).to_have_text("Ada L")
    expect(name).to_have_value("Ada L")

    # The select opens a native popover, and its script chooses an option.
    plan = page.locator("#plan")
    expect(plan).to_have_text("Free")
    plan.click()
    page.get_by_role("option", name="Pro").click()
    expect(plan).to_have_text("Pro")
    expect(page.get_by_role("listbox")).to_be_hidden()

    # An empty value from state chooses nothing, and the choice reaches state.
    billing = page.locator("#billing")
    expect(billing).to_have_text("Billing")
    billing.click()
    page.get_by_role("option", name="Yearly").click()
    expect(page.locator("#billing-value")).to_have_text("Yearly")
    expect(billing).to_have_text("Yearly")

    # Native inputs: a click, and the keys of the browser.
    page.get_by_text("Alerts", exact=True).click()
    expect(page.locator("#alerts")).to_be_checked()
    page.get_by_text("S", exact=True).click()
    page.get_by_text("Gift").click()
    page.locator("#view").get_by_role("radio", name="List").click()
    page.locator("#volume").get_by_role("slider").press("ArrowRight")

    # The form hands over the value of every control that has a name.
    page.locator("#send").click()
    expect(page.locator("#submitted")).to_have_text(
        '{"name":"Ada L","plan":"Pro","notes":"None","agree":"on","alerts":"on",'
        '"letter":"b","toppings":"egg","size":"s","extras":"gift","volume":"31"}'
    )


def test_groups_without_a_name_in_a_list_are_chosen_apart(
    ui_app: AppHarness, page: Page
):
    """Each row of a list renders its own radio group, though none is given a name."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/controls")
    expect(page.locator("#ready")).to_have_text("ready")
    one, two = page.locator("#row-one"), page.locator("#row-two")
    alone = page.locator("#row-alone")
    one.get_by_role("radio", name="Yes").check()
    two.get_by_role("radio", name="No").check()
    one.get_by_text("Tea", exact=True).click()
    two.get_by_text("Milk", exact=True).click()
    one.locator("input[value=up]").check()
    two.locator("input[value=down]").check()
    one.get_by_text("Hot", exact=True).click()
    two.get_by_text("Iced", exact=True).click()
    one.locator("input[value=x]").check()
    two.locator("input[value=y]").check()
    alone.locator("input[value=up]").check()
    checked = (
        "row => [...row.querySelectorAll('input[type=radio]')]"
        ".map(input => [input.value, input.checked])"
    )
    assert [one.evaluate(checked), two.evaluate(checked), alone.evaluate(checked)] == [
        [
            ["Yes", True],
            ["No", False],
            ["tea", True],
            ["milk", False],
            ["up", True],
            ["down", False],
            ["hot", True],
            ["iced", False],
            ["x", True],
            ["y", False],
        ],
        [
            ["Yes", False],
            ["No", True],
            ["tea", False],
            ["milk", True],
            ["up", False],
            ["down", True],
            ["hot", False],
            ["iced", True],
            ["x", False],
            ["y", True],
        ],
        [["up", True], ["down", False]],
    ]


def _goto_primitives(harness: AppHarness, page: Page) -> None:
    """Open the page of the primitives, once it is hydrated.

    Args:
        harness: The running app.
        page: The page.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/primitives")
    expect(page.locator("#ready")).to_have_text("ready")


def test_primitive_defined_in_python_works(ui_app: AppHarness, page: Page):
    """UI SDK's star rating of "Compose Behaviors", defined in Python, in a real app.

    A press and the arrow keys change the value bound to state, with UI SDK's
    reason and source; one tab stop moves with the value; the slots of the
    page style the stars by their `data-slot`.
    """
    _goto_primitives(ui_app, page)
    group = page.get_by_role("radiogroup", name="Stars")
    radios = group.get_by_role("radio")
    expect(radios).to_have_count(5)
    assert [radio.get_attribute("aria-checked") for radio in radios.all()] == [
        "false",
        "true",
        "false",
        "false",
        "false",
    ]
    assert radios.evaluate_all(
        "stars => stars.map(star => [star.tabIndex, star.hasAttribute('data-filled'), "
        "getComputedStyle(star).fontSize])"
    ) == [
        [-1, True, "24px"],
        [0, True, "24px"],
        [-1, False, "24px"],
        [-1, False, "24px"],
        [-1, False, "24px"],
    ]
    page.get_by_role("radio", name="4 stars").click()
    expect(page.locator("#stars-value")).to_have_text("4")
    expect(page.locator("#stars-reason")).to_have_text("item-press mouse")
    expect(page.get_by_role("radio", name="4 stars")).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#stars-value")).to_have_text("3")
    expect(page.locator("#stars-reason")).to_have_text("list-navigation keyboard")
    expect(page.get_by_role("radio", name="3 stars")).to_have_attribute(
        "aria-checked", "true"
    )
    expect(page.get_by_role("radio", name="3 stars")).to_have_attribute("tabindex", "0")
    page.locator("#before").focus()
    page.keyboard.press("Tab")
    expect(page.get_by_role("radio", name="3 stars")).to_be_focused()


def test_knob_is_ui_sdks_slider(ui_app: AppHarness, page: Page):
    """A knob drawn by the app on UI SDK's slider: its keys, drag, commit and ARIA are UI SDK's.

    The value reads as the app's own JavaScript module formats it. A press
    does not move the value: a drag up turns it up from where it was, by the
    share of the knob's height it moves.
    """
    _goto_primitives(ui_app, page)
    gain = page.get_by_role("slider", name="Gain")
    expect(gain).to_have_attribute("aria-valuetext", "-36 dB")
    expect(gain).to_have_attribute("aria-orientation", "vertical")
    page.locator("#before").focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(gain).to_be_focused()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(page.locator("#gain")).to_have_text("42")
    expect(page.locator("#committed")).to_have_text("42")
    expect(page.locator("#gain-reason")).to_have_text("step-key keyboard")
    expect(gain).to_have_attribute("aria-valuetext", "-34.8 dB")
    expect(page.locator("#dial")).to_have_css("rotate", "-21.6deg")
    box = page.locator("#knob-control").bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y - box["height"] / 4, steps=4)
    expect(page.locator("#gain")).to_have_text("67")
    expect(page.locator("#gain-reason")).to_have_text("drag mouse")
    expect(page.locator("#committed")).to_have_text("42")
    page.mouse.up()
    expect(page.locator("#committed")).to_have_text("67")
    expect(page.locator("#dial")).to_have_css("rotate", "45.9deg")
    # The wheel steps it through the slider's api, and the page stays put.
    scroll = page.evaluate("window.scrollY")
    page.mouse.wheel(0, -100)
    expect(page.locator("#gain")).to_have_text("68")
    expect(page.locator("#gain-reason")).to_have_text("wheel mouse")
    expect(page.locator("#committed")).to_have_text("68")
    # Chromium sends a wheel turned with Shift as a horizontal one: up is a
    # negative deltaX, and deltaY is 0.
    page.locator("#knob-control").dispatch_event(
        "wheel", {"deltaX": -100, "deltaY": 0, "shiftKey": True, "cancelable": True}
    )
    expect(page.locator("#gain")).to_have_text("78")
    assert page.evaluate("window.scrollY") == scroll
    # The knob takes its own room, and shows where the focus is.
    assert page.locator('[data-slot="slider"]').bounding_box() == {
        "x": box["x"],
        "y": box["y"],
        "width": 64,
        "height": 64,
    }
    page.locator("#before").focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(gain).to_be_focused()
    expect(page.locator("#knob-control")).to_have_css("outline-style", "solid")

    # A double click resets it through the slider's api, so a disabled knob
    # stays where it is.
    page.locator("#knob-control").dblclick()
    expect(page.locator("#gain")).to_have_text("50")
    expect(page.locator("#gain-reason")).to_have_text("reset programmatic")
    # The controller commits nothing: the reset is saved on its change.
    expect(page.locator("#committed")).to_have_text("50")
    # A trigger's argument is Reflex's event data, read by its own keys: a
    # double click with Shift held resets it to the minimum.
    page.locator("#knob-control").dblclick(modifiers=["Shift"])
    expect(page.locator("#gain")).to_have_text("0")
    expect(page.locator("#committed")).to_have_text("0")
    page.locator("#knob-control").dblclick()
    expect(page.locator("#gain")).to_have_text("50")
    page.keyboard.press("ArrowUp")
    expect(page.locator("#gain")).to_have_text("51")
    page.get_by_role("button", name="Lock the knob").click()
    expect(gain).to_be_disabled()
    page.locator("#knob-control").dblclick()
    page.locator("#knob-control").dispatch_event(
        "wheel", {"deltaY": -100, "cancelable": True}
    )
    expect(page.locator("#gain")).to_have_text("51")


def test_ui_sdks_primitives_render_with_parts_of_the_apps_own(
    ui_app: AppHarness, page: Page
):
    """UI SDK's checkbox, toggle, number input and tabs, given bare parts, behave as UI SDK's.

    Each part is only an element; the role, the state, the keys and the
    changes are the primitive's.
    """
    _goto_primitives(ui_app, page)
    checkbox = page.get_by_role("checkbox", name="Agree")
    expect(checkbox).to_have_attribute("aria-checked", "false")
    expect(page.locator("#checkbox-mark")).to_have_count(0)
    checkbox.click()
    expect(checkbox).to_have_attribute("aria-checked", "true")
    expect(page.locator("#checkbox-mark")).to_have_text("✓")

    toggle = page.get_by_role("button", name="Bold")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    toggle.press("Enter")
    expect(toggle).to_have_attribute("aria-pressed", "false")

    # UI SDK's number input is a text field the keys step, not a spinbutton.
    count = page.get_by_role("textbox", name="Count")
    expect(count).to_have_value("5")
    page.get_by_role("button", name="More").click()
    expect(count).to_have_value("6")
    count.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(count).to_have_value("4")
    page.keyboard.press("End")
    expect(count).to_have_value("10")
    expect(page.get_by_role("button", name="More")).to_be_disabled()

    tablist = page.get_by_role("tablist", name="Pages")
    one, two = tablist.get_by_role("tab").all()
    expect(one).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tabpanel")).to_have_text("First")
    two.click()
    expect(two).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tabpanel")).to_have_text("Second")
    page.keyboard.press("ArrowLeft")
    expect(one).to_be_focused()
    expect(page.get_by_role("tabpanel")).to_have_text("First")

    # A primitive without a root slot: its root renders no element.
    open_dialog = page.get_by_role("button", name="Open dialog")
    expect(page.get_by_role("dialog")).to_have_count(0)
    open_dialog.click()
    dialog = page.get_by_role("dialog", name="Settings")
    expect(dialog).to_be_visible()
    # UI SDK says it on the trigger as data-open; a dialog's trigger has no
    # aria-expanded, and the page behind the modal is inert.
    expect(open_dialog).to_have_attribute("data-open", "")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(open_dialog).to_be_focused()

    # An action reaches state as an event, with the value of its item.
    page.get_by_role("button", name="Actions").click()
    page.get_by_role("menuitem", name="Paste").click()
    expect(page.locator("#sdk-action")).to_have_text("paste")
    expect(page.get_by_role("menu")).to_have_count(0)


def test_more_of_ui_sdks_primitives_render_with_parts_of_the_apps_own(
    ui_app: AppHarness, page: Page
):
    """UI SDK's listbox, accordion, popover and tooltip, given bare parts.

    Their selection, disclosure and popups are the primitives' own.
    """
    _goto_primitives(ui_app, page)
    colors = page.get_by_role("listbox", name="Colors")
    expect(colors.get_by_role("option", name="Green")).to_have_attribute(
        "aria-selected", "true"
    )
    colors.get_by_role("option", name="Blue").click()
    expect(colors.get_by_role("option", name="Blue")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(colors.get_by_role("option", name="Green")).to_have_attribute(
        "aria-selected", "false"
    )
    page.keyboard.press("ArrowUp")
    expect(colors.get_by_role("option", name="Green")).to_be_focused()

    shipping = page.get_by_role("button", name="Shipping")
    expect(shipping).to_have_attribute("aria-expanded", "false")
    shipping.click()
    expect(shipping).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_text("About Shipping")).to_be_visible()
    # UI SDK's accordion leaves the arrow keys alone, as the APG now does:
    # Tab reaches the next trigger, and Enter opens it.
    page.keyboard.press("ArrowDown")
    expect(shipping).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Returns")).to_have_attribute(
        "aria-expanded", "true"
    )

    filters = page.get_by_role("button", name="Filters")
    filters.click()
    expect(page.get_by_role("dialog", name="Filter by")).to_be_visible()
    expect(filters).to_have_attribute("aria-expanded", "true")
    page.get_by_role("button", name="Apply").click()
    expect(page.get_by_role("dialog", name="Filter by")).to_have_count(0)
    expect(filters).to_have_attribute("aria-expanded", "false")

    page.get_by_role("button", name="Save").hover()
    expect(page.get_by_role("tooltip")).to_have_text("Save the draft")
    expect(page.get_by_role("button", name="Save")).to_have_accessible_description(
        "Save the draft"
    )


def _goto_controls(harness: AppHarness, page: Page) -> None:
    """Open the page of the form controls, once it is hydrated.

    Args:
        harness: The running app.
        page: The page.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/controls")
    expect(page.locator("#ready")).to_have_text("ready")


def test_fields_in_a_list_are_told_apart(ui_app: AppHarness, page: Page):
    """Each row of a list renders its own field, though its control is given no id: its label and its message are its own."""
    _goto_controls(ui_app, page)
    form = page.locator("#rows-form")
    one, two = (form.locator(f"input[name=email-{row}]") for row in ("one", "two"))
    form.get_by_text("Email two", exact=True).click()
    expect(two).to_be_focused()
    form.get_by_text("Email one", exact=True).click()
    expect(one).to_be_focused()
    assert one.get_attribute("id") != two.get_attribute("id")
    one.fill("ada@reflex.dev")
    page.locator("#check").click()
    expect(form.get_by_text("Needed two", exact=True)).to_be_visible()
    expect(form.get_by_text("Needed one", exact=True)).to_be_hidden()


def test_field_of_a_control_bound_to_state_points_its_label_at_it(
    ui_app: AppHarness, page: Page
):
    """The label of a field whose control is bound to state gives it the focus, and typing reaches the state."""
    _goto_controls(ui_app, page)
    form = page.locator("#rows-form")
    nickname = form.locator("input[name=nickname]")
    form.get_by_text("Nickname", exact=True).click()
    expect(nickname).to_be_focused()
    nickname.press("End")
    nickname.press_sequentially("!")
    expect(page.locator("#name-value")).to_have_text("Ada!")


def test_accordion_items_in_a_list_open_alone(ui_app: AppHarness, page: Page):
    """Each item a list renders in one accordion opens alone, though none is given a value."""
    _goto_controls(ui_app, page)
    topics = page.locator("#topics")
    topics.get_by_role("button", name="Ships").click()
    expect(topics.get_by_role("button", name="Ships")).to_have_attribute(
        "aria-expanded", "true"
    )
    expect(topics.get_by_role("button", name="Returns")).to_have_attribute(
        "aria-expanded", "false"
    )


def test_menu_checkbox_items_in_a_list_are_checked_alone(
    ui_app: AppHarness, page: Page
):
    """Each checkbox item a list renders in one menu is checked alone, though none is given a value."""
    _goto_controls(ui_app, page)
    page.locator("#views").click(button="right")
    page.get_by_role("menuitemcheckbox", name="Grid").click()
    page.locator("#views").click(button="right")
    expect(page.get_by_role("menuitemcheckbox", name="Grid")).to_have_attribute(
        "aria-checked", "true"
    )
    expect(page.get_by_role("menuitemcheckbox", name="Rulers")).to_have_attribute(
        "aria-checked", "false"
    )


# What a panel computes to: its surface, shadow, room, width, and the corners
# on either side of it.
PANEL = """selector => {
  const style = getComputedStyle(document.querySelector(selector));
  return [style.backgroundColor, style.boxShadow !== "none", style.paddingLeft,
    style.width, style.borderTopLeftRadius, style.borderTopRightRadius];
}"""


def test_a_drawer_is_a_panel_at_its_edge(ui_app: AppHarness, page: Page):
    """A drawer's content is a panel of the theme: solid, with a shadow, as wide as it is from a side, rounded where it meets the page."""
    assert ui_app.frontend_url is not None
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto(ui_app.frontend_url.rstrip("/") + "/overlays")
    expect(page.locator("#ready")).to_have_text("ready")
    # The dialog that starts open closes first.
    page.locator("#start").click()
    expect(page.locator("#welcome")).to_be_hidden()
    page.get_by_role("button", name="Filters").click()
    expect(page.get_by_role("dialog", name="Filters")).to_be_visible()
    # Its title names it, and takes no room.
    title = page.locator("#filters-title").bounding_box()
    assert title is not None
    assert (title["width"], title["height"]) == (1, 1)
    # The theme of the app is large: the corner of a panel is 18px.
    assert page.evaluate(PANEL, "#filters") == [
        "rgb(255, 255, 255)",
        True,
        "16px",
        "400px",
        "18px",
        "0px",
    ]


def test_overlays_and_disclosure_work_in_an_app(ui_app: AppHarness, page: Page):
    """The overlays, the tabs and the accordion work in a real app, in dev and prod."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/overlays")
    expect(page.locator("#ready")).to_have_text("ready")

    # A dialog that starts open is over the page once the page is hydrated,
    # and each dialog of a list is opened by its own trigger.
    expect(page.get_by_role("dialog", name="Welcome")).to_be_visible()
    page.locator("#start").click()
    expect(page.locator("#welcome")).to_be_hidden()
    page.get_by_role("button", name="bob").click()
    expect(page.get_by_role("dialog")).to_have_text("Edit bobDone")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("button", name="bob")).to_be_focused()

    # The popovers of a list share the id they are rendered with: UI SDK tells
    # them apart, and each close button closes its own. The region of toasts
    # is a popover UI SDK keeps open.
    page.get_by_role("button", name="About dye").click()
    shown = page.locator(":popover-open:not([data-slot='toast-region'])")
    expect(shown).to_have_text("All about dyeGot it")
    shown.get_by_role("button", name="Got it").click()
    expect(page.locator(":popover-open:not([data-slot='toast-region'])")).to_have_count(
        0
    )

    # The panel of the selected tab alone is in the page, with the display an
    # app gives it: UI SDK unmounts the others, as Radix does.
    first, second = page.locator("#first-panel"), page.locator("#second-panel")
    expect(first).to_have_css("display", "flex")
    expect(second).to_have_count(0)
    page.get_by_role("tab", name="Second").click()
    expect(first).to_have_count(0)
    expect(second).to_have_css("display", "flex")
    page.keyboard.press("ArrowLeft")
    expect(first).to_be_visible()
    expect(page.get_by_role("tab", name="First")).to_be_focused()

    # UI SDK opens the items, and keeps the open item of an accordion that
    # does not collapse open.
    faq, account = page.locator("#faq"), page.locator("#account")
    faq.get_by_text("Shipping").click()
    faq.get_by_text("Returns").click()
    expect(faq.locator("[aria-expanded=true]")).to_have_count(2)
    expect(faq.get_by_text("Two days.")).to_be_visible()
    # The open item says it cannot be pressed, as in Radix: pressed, it stays.
    account.get_by_text("Plan").click(force=True)
    expect(account.get_by_text("Free.")).to_be_visible()
    account.get_by_text("Seats").click()
    expect(account.get_by_text("Five.")).to_be_visible()
    expect(account.locator("[aria-expanded=true]")).to_have_count(1)

    # The menus of a list share the ids they are rendered with: UI SDK tells
    # them apart, and places each sub-menu beside its item.
    page.get_by_role("button", name="Menu jet").click()
    menu = page.get_by_role("menu")
    expect(menu).to_have_count(1)
    expect(menu.get_by_role("menuitem").first).to_have_text("Open jet")
    page.get_by_role("menuitem", name="Share jet").hover()
    expect(page.get_by_role("menu")).to_have_count(2)
    expect(page.get_by_role("menuitem", name="Mail jet")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)

    # A context menu opens at the pointer, and its checkbox item is checked;
    # choosing it closes the menu, as in Radix.
    page.locator("#canvas").click(button="right")
    snap = page.get_by_role("menuitemcheckbox", name="Snap")
    expect(snap).to_have_attribute("aria-checked", "true")
    snap.click()
    expect(page.get_by_role("menu")).to_have_count(0)
    page.locator("#canvas").click(button="right")
    expect(snap).to_have_attribute("aria-checked", "false")
    page.keyboard.press("Escape")

    # A hover card opens under the pointer.
    page.get_by_role("link", name="Author").hover()
    expect(page.locator("[data-slot=hover-card-content][data-open]")).to_have_text(
        "Writes things"
    )


def test_collections_work_in_an_app(ui_app: AppHarness, page: Page):
    """The collections of UI SDK work in a real app: the keys, the focus, and the value reaching state."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/collections")
    expect(page.locator("#ready")).to_have_text("ready")

    # A combobox filters as the user types, highlights with the arrow keys
    # while the focus stays in the input, and hands its value and the reason
    # to state; the input shows the chosen label.
    fruit = page.get_by_role("combobox", name="Fruit")
    fruit.fill("ap")
    expect(
        page.get_by_role("listbox", name="Fruit").get_by_role("option")
    ).to_have_text(["Apple", "Apricot"])
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(fruit).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#fruit")).to_have_text("Apricot")
    expect(page.locator("#fruit-reason")).to_have_text("item-press")
    expect(fruit).to_have_value("Apricot")
    # What the input matched is marked in each option.
    fruit.fill("an")
    expect(page.locator("[data-slot=combobox-item-text] mark")).to_have_text(["an"])
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Clear").first.click()
    expect(page.locator("#fruit")).to_have_text("")
    expect(page.locator("#fruit-reason")).to_have_text("clear-press")

    # A combobox of several values shows a chip for each, which removes it.
    colors = page.get_by_role("combobox", name="Colors")
    colors.click()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#colors")).to_have_text("Red")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#colors")).to_have_text("Red,Green")
    page.keyboard.press("Escape")
    expect(page.locator("[data-slot=combobox-chip]")).to_have_text(["Red", "Green"])
    page.get_by_role("button", name="Remove").first.click()
    expect(page.locator("#colors")).to_have_text("Green")

    # An autocomplete takes any text, fills in a suggestion, and submits.
    search = page.get_by_role("combobox", name="Search", exact=True)
    search.fill("che")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#search")).to_have_text("Cherry")
    search.fill("kiwi")
    expect(page.locator("#search")).to_have_text("kiwi")
    page.keyboard.press("Enter")
    expect(page.locator("#submitted")).to_have_text("kiwi")

    # A command palette: the dialog opens with the focus in the search, the
    # first match is highlighted, Enter runs it and the dialog closes.
    page.get_by_role("button", name="Open palette").click()
    palette = page.get_by_role("dialog", name="Command palette")
    expect(palette).to_be_visible()
    command = palette.get_by_role("combobox", name="Search commands")
    expect(command).to_be_focused()
    command.fill("bil")
    expect(palette.get_by_role("option", name="Billing")).to_have_attribute(
        "data-highlighted", ""
    )
    page.keyboard.press("Enter")
    expect(page.locator("#ran")).to_have_text("billing")
    expect(page.get_by_role("dialog")).to_have_count(0)

    # A listbox is one tab stop: the focus lands on its selected option, the
    # arrow keys move it, Space toggles an option, and Shift selects a range.
    listbox = page.get_by_role("listbox", name="Topics")
    listbox.focus()
    expect(listbox.get_by_role("option", name="Mentions")).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(listbox.get_by_role("option", name="Comments")).to_be_focused()
    page.keyboard.press("Space")
    expect(page.locator("#topics")).to_have_text("Mentions,Comments")
    page.keyboard.press("Shift+ArrowDown")
    page.keyboard.press("Shift+ArrowDown")
    expect(page.locator("#topics")).to_have_text("Mentions,Comments,Reactions")
    expect(listbox.get_by_role("option", selected=True)).to_have_count(3)

    # A tree selects with a press.
    page.get_by_role("tree", name="Paths").get_by_role(
        "treeitem", name="README.md"
    ).click()
    expect(page.locator("#file")).to_have_text("README.md")
    # A tree of checkboxes opens a branch with ArrowRight, checks with Space,
    # and loads the children of a folder the first time it opens.
    tree = page.get_by_role("tree", name="Files")
    tree.get_by_role("treeitem", name="README.md").click()
    expect(tree.get_by_role("treeitem", selected=True)).to_have_count(0)
    page.keyboard.press("Home")
    expect(tree.get_by_role("treeitem", name="app")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(tree.get_by_role("treeitem", name="page.py")).to_be_visible()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Space")
    expect(page.locator("#checked")).to_have_text("app/page.py")
    expect(tree.get_by_role("treeitem", name="app")).to_have_attribute(
        "aria-checked", "true"
    )
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    expect(tree.get_by_role("treeitem", name="logo.svg")).to_be_visible()

    # Options load as the user types: from state, and from an API route of
    # the app through UI SDK's hook, page by page.
    city = page.get_by_role("combobox", name="City")
    city.fill("pr")
    expect(
        page.get_by_role("listbox", name="City").get_by_role("option")
    ).to_have_text(["Prague"])
    page.keyboard.press("Escape")
    movie = page.get_by_role("combobox", name="Movie")
    movie.fill("in")
    expect(
        page.get_by_role("listbox", name="Movie").get_by_role("option")
    ).to_have_text(["Inception", "Interstellar"])
    page.get_by_role("option", name="Interstellar").click()
    expect(page.locator("#movie")).to_have_text("interstellar")

    # A command list in a dark theme draws the dark panel.
    expect(page.locator("#light-command")).to_have_css(
        "background-color", "rgb(255, 255, 255)"
    )
    expect(page.locator("#dark-command")).to_have_css(
        "background-color", SLATE_2["dark"]
    )


def _panel_probe(page: Page) -> list[str]:
    """Read what the probe of the panel page takes from the theme of the app.

    Args:
        page: A page showing the panel page.

    Returns:
        The accent, the gray, the radius and the scaling, as computed values.
    """
    return page.locator("#panel-probe").evaluate(
        """(probe) => {
            const style = getComputedStyle(probe);
            return [style.backgroundColor, style.color, style.borderTopLeftRadius,
                    style.width];
        }"""
    )


def test_theme_panel_and_color_mode_controls_work_in_an_app(
    ui_app: AppHarness, page: Page
):
    """The color mode controls drive the app, and the panel its theme, in dev and prod."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/panel")
    expect(page.locator("#ready")).to_have_text("ready")
    html = page.locator("html")

    # The button toggles the color mode, the switch follows it, and the mode
    # outlives a reload.
    expect(html).to_have_class("light")
    expect(page.locator("#mode-switch")).not_to_be_checked()
    page.locator("#mode-button").click()
    expect(html).to_have_class("dark")
    expect(page.locator("#mode-switch")).to_be_checked()
    page.reload()
    expect(page.locator("#ready")).to_have_text("ready")
    expect(html).to_have_class("dark")
    page.locator("#mode-switch").click()
    expect(html).to_have_class("light")

    # The panel shows the theme of the app, and changes it.
    panel = page.locator("[data-rx-theme-panel=panel]")
    expect(
        panel.locator("input[data-rx-theme-option=accentColor][value=indigo]")
    ).to_be_checked()
    expect(
        panel.locator("input[data-rx-theme-option=radius][value=large]")
    ).to_be_checked()
    assert _panel_probe(page) == [
        "rgb(62, 99, 221)",
        "rgb(96, 100, 108)",
        "9px",
        "24px",
    ]
    panel.locator("input[data-rx-theme-option=accentColor][value=red]").click()
    panel.locator("input[data-rx-theme-option=radius][value=none]").click()
    panel.locator("input[data-rx-theme-option=scaling][value='90%']").click()
    assert _panel_probe(page) == [
        "rgb(229, 72, 77)",
        "rgb(101, 99, 109)",
        "0px",
        "21.5938px",
    ]
    panel.locator("input[data-rx-theme-option=appearance][value=dark]").click()
    expect(html).to_have_class("dark")
    assert _panel_probe(page)[:2] == ["rgb(229, 72, 77)", "rgb(181, 178, 188)"]

    # T shows and hides the panel.
    page.keyboard.press("t")
    expect(panel).to_have_attribute("inert", "")
    page.keyboard.press("t")
    expect(panel).not_to_have_attribute("inert", "")

    # They are UI SDK's shortcuts: a modal pauses them. While it is open the
    # page around it is inert, the panel too, so the panel is looked at once
    # it closes.
    page.get_by_role("button", name="Open settings").click()
    expect(page.get_by_role("dialog", name="Settings")).to_be_visible()
    page.keyboard.press("t")
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(panel).not_to_have_attribute("inert", "")
    page.keyboard.press("t")
    expect(panel).to_have_attribute("inert", "")


# Resolves once React has attached its props to the elements of the page, and
# then two frames later, once the root committed and its effects ran.
# Wait until React has hydrated the page, or give up after 15 seconds: the
# first element of the body that is not a script is React's once it has. A
# page whose server render React rejects is rendered again in the browser,
# which reports why as an error.
SETTLED = """async () => {
    const deadline = Date.now() + 15000;
    const hydrated = () => {
        const first = document.querySelector("body > :not(script)");
        return first && Object.keys(first).some(
            (key) => key.startsWith("__reactProps$"));
    };
    while (!hydrated()) {
        if (Date.now() > deadline) {
            const first = document.querySelector("body > :not(script)");
            throw new Error(
                `not hydrated after 15 s: ${first ? first.outerHTML.slice(0, 200) : "no element"}`);
        }
        await new Promise((resolve) => setTimeout(resolve, 50));
    }
    await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)));
}"""


def _console_problems(harness: AppHarness, page: Page, route: str) -> list[str]:
    """Load a page of the app and collect what it reports as a problem.

    Args:
        harness: The running harness.
        page: The page to navigate.
        route: The route of the page.

    Returns:
        Every console warning and error, and every uncaught exception, the
        page reported while it loaded and hydrated.
    """
    assert harness.frontend_url is not None
    problems: list[str] = []
    page.on(
        "console",
        lambda message: (
            problems.append(
                f"console {message.type}: {message.text} at {message.location['url']}"
            )
            if message.type in ("warning", "error")
            else None
        ),
    )
    page.on("pageerror", lambda error: problems.append(f"error: {error}"))
    page.route(f"**{SWEEP_SCRIPTS}*", _serve_sweep_script)
    # The image of the broken avatar is missing in dev and in prod alike.
    page.route(f"**{MISSING_IMAGE}", lambda route: route.fulfill(status=404))
    page.goto(harness.frontend_url.rstrip("/") + route)
    page.wait_for_load_state("networkidle")
    page.evaluate(SETTLED)
    return problems


@pytest.mark.parametrize(
    "route",
    [
        "/",
        "/wave",
        "/actions",
        "/controls",
        "/overlays",
        "/panel",
        "/inputs",
        "/collections",
        "/navigation",
        "/navigation-feedback",
        "/navigation-bars",
        "/navigation-menus",
        "/navigation-layout",
        "/navigation-timelines",
        "/dates",
        "/literal",
        "/styled",
        "/theme",
        "/sweep",
        "/primitives",
    ],
)
def test_pages_report_no_problem(ui_app: AppHarness, page: Page, route: str):
    """No page logs a warning or an error: in dev, React reports what it rejects.

    The parity contracts check the same of the production build, where React
    strips its warnings, so an attribute React does not know passes there.
    The broken avatar's image is the one failure a page means.

    Args:
        ui_app: The running harness.
        page: The page to navigate.
        route: The route of the page.
    """
    assert ui_app.frontend_url is not None
    image = ui_app.frontend_url.rstrip("/") + MISSING_IMAGE
    assert _console_problems(ui_app, page, route) == (
        [
            (
                "console error: Failed to load resource: the server responded "
                f"with a status of 404 (Not Found) at {image}"
            )
        ]
        if route == "/actions"
        else []
    )


@pytest.mark.parametrize("route", ["/mixed", "/bound"])
def test_pages_beside_radix_themes_report_no_problem(
    mixed_app: AppHarness, page: Page, route: str
):
    """No page of the app beside Radix Themes logs a warning or an error.

    Args:
        mixed_app: The running harness.
        page: The page to navigate.
        route: The route of the page.
    """
    assert _console_problems(mixed_app, page, route) == []


def _goto_navigation(harness: AppHarness, page: Page) -> None:
    """Open the page of the navigation, layout and feedback components.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation")
    expect(page.locator("#ready")).to_have_text("ready")


def test_collapsible_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK opens the panel from the keyboard, and the state follows it, in both modes."""
    _goto_navigation(ui_app, page)
    trigger, panel = page.locator("#order-trigger"), page.locator("#order-panel")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(panel).to_have_count(0)
    trigger.focus()
    page.keyboard.press("Enter")
    expect(panel).to_have_text("Linen shirt")
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(trigger).to_be_focused()
    page.keyboard.press("Space")
    expect(panel).to_have_count(0)
    expect(page.locator("#nav-changes")).to_have_text("shown True, shown False")
    # The card follows the color mode: its line is gray-a6 of each appearance.
    order = page.locator("#order")
    expect(order).to_have_css("border-top-color", "rgba(0, 0, 47, 0.15)")
    page.locator("#nav-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(order).to_have_css("border-top-color", "rgba(214, 235, 253, 0.19)")


def _goto_timelines(harness: AppHarness, page: Page) -> None:
    """Open the page of the timeline and the waterfall.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation-timelines")
    expect(page.locator("#ready")).to_have_text("ready")


def test_timeline_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK gives a timeline one tab stop, the current step first, and the arrow keys."""
    _goto_timelines(ui_app, page)
    order = page.get_by_role("list", name="Order")
    events = order.get_by_role("listitem")
    expect(events).to_have_count(3)
    expect(events.nth(1)).to_have_attribute("aria-current", "step")
    page.locator("#timelines-toggle").focus()
    page.keyboard.press("Tab")
    expect(events.nth(1)).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(events.nth(2)).to_be_focused()
    page.keyboard.press("Home")
    expect(events.nth(0)).to_be_focused()
    # The complete step's marker is filled with the accent, the line after the
    # last step is not drawn.
    marker = events.nth(0).locator("[data-slot=timeline-marker]")
    expect(marker).to_have_css("background-color", "rgb(62, 99, 221)")
    expect(events.nth(2).locator("[data-slot=timeline-connector]")).to_have_css(
        "display", "none"
    )
    # A horizontal timeline that does not loop stops at its end.
    roadmap = page.get_by_role("list", name="Roadmap").get_by_role("listitem")
    roadmap.nth(0).focus()
    page.keyboard.press("ArrowRight")
    expect(roadmap.nth(1)).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(roadmap.nth(1)).to_be_focused()
    # An upcoming step's marker follows the color mode.
    upcoming = events.nth(2).locator("[data-slot=timeline-marker]")
    expect(upcoming).to_have_css("background-color", "rgb(255, 255, 255)")
    page.locator("#timelines-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(upcoming).to_have_css("background-color", "rgb(17, 17, 19)")


def test_waterfall_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK expands and selects the spans of a waterfall from the keyboard, and state follows."""
    _goto_timelines(ui_app, page)
    trace = page.get_by_role("treegrid", name="Checkout trace")
    rows = trace.locator("[data-slot=waterfall-row]")
    checkout, auth = rows.nth(0), rows.nth(1)
    expect(auth).to_be_hidden()
    page.locator("#timelines-toggle").focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(checkout).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(checkout).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#trace-expanded")).to_have_text("checkout")
    expect(checkout.locator("[data-slot=waterfall-indicator]")).to_have_css(
        "transform", "matrix(0, 1, -1, 0, 0, 0)"
    )
    page.keyboard.press("ArrowDown")
    expect(auth).to_be_focused()
    page.keyboard.press("Enter")
    expect(auth).to_have_attribute("aria-selected", "true")
    expect(page.locator("#trace-selected")).to_have_text("auth")
    # The bar of a span is placed on the axis by what its row says, to the
    # pixel the browser rounds a length to, and lines up with the axis.
    placed, share = auth.locator("[data-slot=waterfall-bar]").evaluate(
        """(bar) => [
            parseFloat(getComputedStyle(bar, '::before').insetInlineStart),
            bar.getBoundingClientRect().width
                * parseFloat(getComputedStyle(bar).getPropertyValue('--waterfall-start'))
                / 100,
        ]"""
    )
    assert round(placed, 1) == round(share, 1)
    axis = trace.locator("[data-slot=waterfall-axis]").bounding_box()
    bar = auth.locator("[data-slot=waterfall-bar]").bounding_box()
    assert axis is not None
    assert bar is not None
    assert (bar["x"], bar["width"]) == (axis["x"], axis["width"])
    # The selected row follows the color mode.
    expect(auth).to_have_css("background-color", "rgba(0, 71, 241, 0.07)")
    page.locator("#timelines-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(auth).to_have_css("background-color", "rgba(47, 98, 255, 0.235)")


def _goto_navigation_layout(harness: AppHarness, page: Page) -> None:
    """Open the page of the resizable group, the carousel and the image cropper.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation-layout")
    expect(page.locator("#ready")).to_have_text("ready")


def test_resizable_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK moves a handle with the arrow keys, and the layout reaches the state."""
    _goto_navigation_layout(ui_app, page)
    handle = page.get_by_role("separator", name="Resize files")
    expect(handle).to_have_attribute("aria-valuenow", "40")
    handle.focus()
    page.keyboard.press("ArrowRight")
    expect(handle).to_have_attribute("aria-valuenow", "50")
    expect(handle).to_be_focused()
    expect(page.locator("#layout-committed")).to_have_text("50, 50")
    page.keyboard.press("Home")
    expect(handle).to_have_attribute("aria-valuenow", "20")
    expect(page.locator("#layout-committed")).to_have_text("20, 80")
    # The focused handle is drawn in the accent color, and the card follows
    # the color mode.
    expect(handle).to_have_css("background-color", "rgb(62, 99, 221)")
    group = page.locator("#ide")
    expect(group).to_have_css("border-top-color", "rgba(0, 0, 47, 0.15)")
    page.locator("#layout-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(group).to_have_css("border-top-color", "rgba(214, 235, 253, 0.19)")


def test_carousel_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK pages the slides with its buttons, its dots and the arrow keys, and the page reaches the state."""
    _goto_navigation_layout(ui_app, page)
    previous, following = page.locator("#previous-slide"), page.locator("#next-slide")
    expect(previous).to_have_attribute("aria-label", "Previous slide")
    expect(previous).to_have_attribute("aria-disabled", "true")
    following.click()
    expect(page.locator("#carousel-page")).to_have_text("2")
    expect(page.get_by_role("tab", name="Forest")).to_have_attribute(
        "aria-selected", "true"
    )
    page.locator("#slides").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#carousel-page")).to_have_text("3")
    expect(following).to_have_attribute("aria-disabled", "true")
    page.get_by_role("tab", name="Dunes").click()
    expect(page.locator("#carousel-page")).to_have_text("1")
    # The dot of the page shown is the accent color, the others gray.
    expect(page.get_by_role("tab", name="Dunes")).to_have_css(
        "background-color", "rgb(62, 99, 221)"
    )


def test_image_cropper_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK moves the selection with the arrow keys, and crops an image for a handler."""
    _goto_navigation_layout(ui_app, page)
    selection = page.locator("#selection")
    expect(page.locator("#cropper")).not_to_have_attribute("data-loading", "")
    selection.focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#crop")).to_have_text("102 100 200 200")
    page.keyboard.press("Shift+ArrowDown")
    expect(page.locator("#crop")).to_have_text("102 120 200 200")
    expect(selection).to_be_focused()
    page.locator("#crop-button").click()
    avatar = page.locator("#avatar")
    expect(avatar).to_have_js_property("naturalWidth", 64)
    expect(avatar).to_have_js_property("naturalHeight", 64)
    # A handler of the backend crops the image as the page does.
    page.locator("#backend-crop-button").click()
    expect(avatar).to_have_js_property("naturalWidth", 32)
    expect(avatar).to_have_js_property("naturalHeight", 32)


def _goto_menus(harness: AppHarness, page: Page) -> None:
    """Open the page of the menubar and the trigger menu.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation-menus")
    expect(page.locator("#ready")).to_have_text("ready")


def test_menubar_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK moves between the menus with the keys, and the state follows the items."""
    _goto_menus(ui_app, page)
    bar = page.get_by_role("menubar", name="Application")
    file, view = page.locator("#file-trigger"), page.locator("#view-trigger")
    expect(bar).to_have_attribute("data-orientation", "horizontal")
    # One tab stop, on the first trigger; the arrow keys move between them.
    page.locator("#menus-toggle").focus()
    page.keyboard.press("Tab")
    expect(file).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(view).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(file).to_be_focused()
    # ArrowDown opens the menu at its first item, which shows its shortcut.
    page.keyboard.press("ArrowDown")
    menu = page.get_by_role("menu")
    expect(menu).to_have_count(1)
    new = page.get_by_role("menuitem", name="New")
    expect(new).to_be_focused()
    expect(new).to_have_attribute("aria-keyshortcuts", "Control+N")
    shortcut = new.locator("[data-slot=menu-shortcut]")
    expect(shortcut).to_have_text("\u2066Ctrl+N\u2069")
    expect(shortcut).to_have_css("padding-left", "16px")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(file).to_be_focused()
    expect(page.locator("#menus-chosen")).to_have_text("open")
    # With a menu open, ArrowRight moves to the next menu; its items reach state.
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    ruler = page.get_by_role("menuitemcheckbox", name="Ruler")
    expect(ruler).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#menus-ruler")).to_have_text("true")
    expect(ruler).to_have_attribute("aria-checked", "true")
    page.get_by_role("menuitemradio", name="Dark").click()
    expect(page.locator("#menus-appearance")).to_have_text("dark")
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(view).to_be_focused()
    # A disabled trigger stays focusable and opens nothing.
    help_ = page.locator("#help-trigger")
    page.keyboard.press("End")
    expect(help_).to_be_focused()
    expect(help_).to_have_attribute("aria-disabled", "true")
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menu")).to_have_count(0)
    # The bar follows the color mode: its edge is gray-a5 of each appearance.
    expect(bar).to_have_css("box-shadow", "rgba(0, 9, 50, 0.12) 0px 0px 0px 1px inset")
    page.locator("#menus-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(bar).to_have_css(
        "box-shadow", "rgba(217, 237, 254, 0.145) 0px 0px 0px 1px inset"
    )


def test_trigger_menu_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK opens the suggestions at a typed trigger and inserts the choice."""
    _goto_menus(ui_app, page)
    field = page.get_by_role("textbox", name="Message")
    field.click()
    page.keyboard.type("Hi @ni")
    listbox = page.get_by_role("listbox")
    option = listbox.get_by_role("option")
    expect(option).to_have_text(["Nina Moreau"])
    # The items UI SDK lists from the data have the look of a menu's: the
    # first is highlighted, in the accent color.
    expect(option).to_have_attribute("data-highlighted", "")
    expect(option).to_have_css("background-color", "rgb(62, 99, 221)")
    expect(field).to_be_focused()
    page.keyboard.press("Enter")
    expect(field).to_have_value("Hi @Nina Moreau ")
    expect(page.locator("#menus-chosen")).to_have_text("@nina")
    expect(page.get_by_role("listbox")).to_have_count(0)
    # A query that matches nothing keeps the list open on its empty part.
    page.keyboard.type("@zz")
    expect(page.locator("[data-slot=trigger-menu-empty]")).to_have_text("No one found")
    page.keyboard.press("Escape")
    expect(page.locator("#menus-message")).to_have_text("Hi @Nina Moreau @zz")
    # UI SDK renders grouped data itself: each group under its label, a line
    # between them, in the look of a menu.
    page.keyboard.type(" #")
    listbox = page.get_by_role("listbox")
    labels = listbox.locator("[data-slot=trigger-menu-group-label]")
    expect(labels).to_have_text(["Teams", "Rooms"])
    expect(labels.first).to_have_css("color", "rgba(0, 7, 27, 0.498)")
    separator = listbox.locator("[data-slot=trigger-menu-separator]")
    expect(separator).to_have_count(1)
    expect(separator).to_have_css("height", "1px")
    options = listbox.get_by_role("option")
    expect(options).to_have_text(["design", "growth", "general"])
    expect(options.first).to_have_attribute("data-highlighted", "")
    expect(options.first).to_have_css("background-color", "rgb(62, 99, 221)")
    page.keyboard.press("ArrowDown")
    expect(options.nth(1)).to_have_attribute("data-highlighted", "")
    expect(options.first).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    page.keyboard.press("Enter")
    expect(page.locator("#menus-chosen")).to_have_text("@nina, @growth")
    expect(field).to_be_focused()


def _goto_bars(harness: AppHarness, page: Page) -> None:
    """Open the page of the navigation menu, the toolbar and the pagination.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation-bars")
    expect(page.locator("#ready")).to_have_text("ready")


def test_navigation_menu_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK opens a panel in the viewport from the keyboard, and the state follows it."""
    _goto_bars(ui_app, page)
    products, viewport = page.locator("#products"), page.locator("#nav-viewport")
    expect(products).to_have_attribute("aria-expanded", "false")
    products.focus()
    page.keyboard.press("Enter")
    expect(products).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#nav-section")).to_have_text("products")
    expect(viewport.get_by_role("link", name="Analytics")).to_be_visible()
    # The arrow keys move between the triggers, and Escape closes the panel.
    page.keyboard.press("ArrowRight")
    expect(page.locator("#learn")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#nav-section")).to_have_text("none")
    expect(products).to_have_attribute("aria-expanded", "false")
    # The current page's link says so, in the accent color.
    blog = page.locator("#blog")
    expect(blog).to_have_attribute("aria-current", "page")
    expect(blog).to_have_css("color", "rgba(0, 43, 183, 0.773)")


def test_toolbar_works_in_an_app(ui_app: AppHarness, page: Page):
    """The toolbar is one tab stop, its arrow keys reach every item, and its items reach state."""
    _goto_bars(ui_app, page)
    editor = page.get_by_role("toolbar", name="Editor")
    expect(editor).to_have_attribute("aria-orientation", "horizontal")
    page.locator("#blog").focus()
    page.keyboard.press("Tab")
    expect(page.locator("#bold")).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Space")
    expect(page.locator("#pressed")).to_have_text("bold,italic")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#find")).to_be_focused()
    page.keyboard.type("ui")
    expect(page.locator("#query")).to_have_text("ui")
    # The disabled button stays reachable, and says so.
    page.keyboard.press("ArrowRight")
    share = page.locator("#share")
    expect(share).to_be_focused()
    expect(share).to_have_attribute("aria-disabled", "true")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#bold")).to_be_focused()
    expect(page.locator("#bars-separator")).to_have_attribute(
        "aria-orientation", "vertical"
    )


def test_pagination_works_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK works out the range of pages, and the page reaches state, in both modes."""
    _goto_bars(ui_app, page)
    pages = page.locator("#pages")
    expect(pages.get_by_role("listitem")).to_have_text([
        "",
        "1",
        "2",
        "3",
        "4",
        "5",
        "…",
        "20",
        "",
    ])
    current = pages.locator("[aria-current=page]")
    expect(current).to_have_text("3")
    pages.get_by_role("button", name="Next page").click()
    expect(page.locator("#page")).to_have_text("4")
    expect(current).to_have_text("4")
    pages.get_by_role("button", name="20").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#page")).to_have_text("20")
    expect(pages.get_by_role("button", name="Next page")).to_have_attribute(
        "aria-disabled", "true"
    )
    # The current page is the accent's soft fill, in each appearance.
    expect(current).to_have_css("background-color", "rgba(0, 71, 241, 0.07)")
    page.locator("#bars-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(current).to_have_css("background-color", "rgba(47, 98, 255, 0.235)")


def _goto_feedback(harness: AppHarness, page: Page) -> None:
    """Open the page of the toasts, the shortcuts and the preferences.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/navigation-feedback")
    expect(page.locator("#ready")).to_have_text("ready")


def test_toast_works_in_an_app(ui_app: AppHarness, page: Page):
    """A toast shown from an event handler is UI SDK's: F6, Escape and its action reach state."""
    _goto_feedback(ui_app, page)
    log = page.locator("#feedback-log")
    toasts = page.locator("[data-slot=toast]")
    page.locator("#archive").click()
    expect(toasts).to_have_count(1)
    expect(toasts.locator("[data-slot=toast-title]")).to_have_text("Message archived")
    expect(toasts.locator("[data-slot=toast-description]")).to_have_text(
        "From the inbox"
    )
    expect(page.get_by_role("region", name="Notifications", exact=True)).to_be_visible()
    # F6 moves the focus to the newest toast, and Escape dismisses it.
    page.keyboard.press("F6")
    expect(toasts).to_be_focused()
    page.keyboard.press("Escape")
    expect(toasts).to_have_count(0)
    expect(log).to_have_text("dismissed escape-key")
    # The action runs its handler, then the toast closes.
    page.locator("#archive").click()
    page.get_by_role("button", name="Undo").click()
    expect(toasts).to_have_count(0)
    expect(log).to_have_text("dismissed escape-key, undo, dismissed action")
    # A toast a backend handler shows has its type, and the icon of that type.
    page.locator("#notify").click()
    expect(toasts).to_have_attribute("data-type", "success")
    expect(toasts.locator("[data-slot=toast-title]")).to_have_text("From the server")
    expect(toasts.locator("svg.lucide-circle-check")).to_be_visible()
    expect(toasts.locator("svg.lucide-circle-x")).to_be_hidden()
    # The panel follows the color mode.
    expect(toasts).to_have_css("background-color", "rgb(255, 255, 255)")
    page.locator("#feedback-toggle").click()
    expect(page.locator("html")).to_have_class("dark")
    expect(toasts).to_have_css("background-color", "rgb(24, 25, 27)")
    toasts.get_by_role("button", name="Close").click()
    expect(toasts).to_have_count(0)


def test_shortcuts_work_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK runs the handler of a shortcut, and writes its keys for the platform."""
    _goto_feedback(ui_app, page)
    hint = page.locator("#save-hint")
    expect(hint).to_have_text("\u2066Ctrl+S\u2069")
    expect(hint).to_have_attribute("aria-keyshortcuts", "Control+S")
    page.keyboard.press("Control+s")
    page.keyboard.press("n")
    expect(page.locator("#feedback-log")).to_have_text("saved, new")


def test_preferences_work_in_an_app(ui_app: AppHarness, page: Page):
    """UI SDK puts a preference on its attribute, saves it, and applies it again on load."""
    _goto_feedback(ui_app, page)
    preference = page.locator("#view-preference")
    expect(preference).to_have_attribute("data-view", "list")
    page.locator("#grid").click()
    expect(preference).to_have_attribute("data-view", "grid")
    expect(page.locator("#feedback-view")).to_have_text("grid")
    page.reload()
    expect(page.locator("#ready")).to_have_text("ready")
    expect(preference).to_have_attribute("data-view", "grid")
    expect(page.locator("#feedback-view")).to_have_text("grid")
    # An option bound to state creates the preference again when it changes:
    # with nothing saved, the new default shows.
    density = page.locator("#density-preference")
    expect(density).to_have_attribute("data-density", "cozy")
    page.locator("#compact").click()
    expect(density).to_have_attribute("data-density", "compact")


def test_color_scheme_preference_is_the_color_mode(ui_app: AppHarness, page: Page):
    """The color scheme a preference shows is Reflex's color mode, both ways.

    Setting the scheme sets the color mode; toggling the color mode moves the
    scheme; the handler hears both.
    """
    _goto_feedback(ui_app, page)
    html = page.locator("html")
    page.locator("#dark-scheme").click()
    expect(html).to_have_class("dark")
    expect(html).to_have_attribute("data-color-scheme", "dark")
    expect(page.locator("#feedback-scheme")).to_have_text("dark")
    page.locator("#feedback-toggle").click()
    expect(html).to_have_class("light")
    expect(html).to_have_attribute("data-color-scheme", "light")
    expect(page.locator("#feedback-scheme")).to_have_text("light")
    assert page.evaluate("localStorage.getItem('theme')") == "light"


def test_dates_and_times_work_in_an_app(ui_app: AppHarness, page: Page):
    """The calendar, the date picker and the date and time inputs work in a real app.

    UI SDK moves the focus with the keys and picks the dates; each value
    reaches state as the ``datetime.date`` or ``datetime.time`` its handler
    takes, and state's dates come back to the components as ISO strings.
    """
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/dates")
    expect(page.locator("#ready")).to_have_text("ready")

    # The selected date of state holds the tab stop; the arrow keys move the
    # focus, Enter picks the day, and the handler gets a date and the reason.
    calendar = page.locator("#calendar")
    selected = calendar.get_by_role("gridcell", name="Friday, October 16, 2026")
    expect(selected).to_have_attribute("aria-selected", "true")
    expect(selected).to_have_attribute("tabindex", "0")
    selected.focus()
    page.keyboard.press("ArrowRight")
    saturday = calendar.get_by_role("gridcell", name="Saturday, October 17, 2026")
    expect(saturday).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#day")).to_have_text("date 2026-10-17")
    expect(page.locator("#reason")).to_have_text("item-press")
    expect(saturday).to_have_attribute("aria-selected", "true")
    # Today is the one the calendar is given.
    expect(calendar.locator("[aria-current=date]")).to_have_attribute(
        "data-value", "2026-10-20"
    )
    # Next turns the month state holds; Page Down turns it again and keeps
    # the focus on the same day of the month while state catches up.
    calendar.get_by_role("button", name="Next month").click()
    expect(page.locator("#month")).to_have_text("2026-11")
    expect(calendar.get_by_role("heading")).to_have_text("November 2026")
    calendar.get_by_role("gridcell", name="Sunday, November 1, 2026").click()
    expect(page.locator("#day")).to_have_text("date 2026-11-01")
    page.keyboard.press("PageDown")
    expect(page.locator("#month")).to_have_text("2026-12")
    expect(
        calendar.get_by_role("gridcell", name="Tuesday, December 1, 2026")
    ).to_be_focused()

    # A month bound to state turns when state does.
    page.locator("#december").click()
    expect(page.locator("#shown").get_by_role("heading")).to_have_text("December 2026")

    # A range from two presses, in a calendar whose weeks start on Monday and
    # whose days a function renders.
    stay = page.locator("#stay")
    expect(stay.get_by_role("columnheader").first).to_have_accessible_name("Monday")
    stay.get_by_role("gridcell", name="Monday, October 12, 2026").click()
    stay.get_by_role("gridcell", name="Thursday, October 15, 2026").click()
    expect(page.locator("#stay-value")).to_have_text("2026-10-12,2026-10-15")
    expect(stay.locator("[data-range-middle]")).to_have_count(2)
    expect(stay.get_by_test_id("stay-day")).to_have_count(35)

    # Two months side by side, named in German.
    expect(page.locator("#german").get_by_role("heading")).to_have_text(
        "Oktober\u2013November 2026"  # codespell:ignore
    )
    expect(page.locator("#german").get_by_role("grid")).to_have_count(2)

    # A typed date is committed on Enter, in the format the hint describes.
    due = page.locator("#due")
    expect(page.locator("#due-hint")).to_have_text("MM/DD/YYYY")
    field = due.get_by_role("textbox", name="Due date")
    field.fill("10/18/2026")
    field.press("Enter")
    expect(page.locator("#due-value")).to_have_text("date 2026-10-18")
    # The trigger opens the calendar on the chosen day; a picked day closes
    # it, fills the input, and gives the focus back to the trigger.
    trigger = due.locator("[data-slot=date-picker-trigger]")
    trigger.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    expect(
        dialog.get_by_role("gridcell", name="Sunday, October 18, 2026")
    ).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(dialog).to_be_hidden()
    expect(page.locator("#due-value")).to_have_text("date 2026-10-19")
    expect(field).to_have_value("10/19/2026")
    expect(trigger).to_be_focused()
    # Escape closes it as it opened, and Clear empties the value.
    trigger.click()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    due.get_by_role("button", name="Clear date").click()
    expect(page.locator("#due-value")).to_have_text("NoneType None")
    expect(field).to_be_focused()

    # A range picker given no parts has an input for each end.
    expect(page.locator("#trip").get_by_role("textbox")).to_have_count(2)

    # A date typed a part at a time, then stepped with the arrow keys.
    born = page.get_by_role("group", name="Birthday")
    born.get_by_role("spinbutton", name="month").click()
    page.keyboard.type("11022026")
    expect(page.locator("#born-value")).to_have_text("date 2026-11-02")
    born.get_by_role("spinbutton", name="day").press("ArrowUp")
    expect(page.locator("#born-value")).to_have_text("date 2026-11-03")

    # A time of state shows on a 24-hour clock, and comes back as a time.
    alarm = page.get_by_role("group", name="Alarm")
    hour = alarm.get_by_role("spinbutton", name="hour")
    expect(hour).to_have_value("09")
    # Two steps in quick succession, while state is slow to answer: the value
    # state sends back is recognized as one the input reported.
    hour.press("ArrowUp")
    hour.press("ArrowUp")
    expect(page.locator("#alarm-value")).to_have_text("time 11:30:00")
    expect(hour).to_have_value("11")
    hour.press("Tab")
    expect(alarm.get_by_role("spinbutton", name="minute")).to_be_focused()


def test_dates_and_times_follow_the_theme(ui_app: AppHarness, page: Page):
    """The days are the theme's colors, in light and in dark, and the inputs are text fields."""
    assert ui_app.frontend_url is not None
    page.goto(ui_app.frontend_url.rstrip("/") + "/dates")
    expect(page.locator("#ready")).to_have_text("ready")

    def day(calendar: str, date: str) -> dict[str, str]:
        """Read the colors and the size of a day.

        Args:
            calendar: The id of its calendar.
            date: Its ISO date.

        Returns:
            Its computed color, background, width and height.
        """
        return page.locator(f"#{calendar} [data-value='{date}']").evaluate(
            "(day) => { const style = getComputedStyle(day);"
            " return { color: style.color, background: style.backgroundColor,"
            " width: style.width, height: style.height }; }"
        )

    def box(selector: str) -> dict[str, str]:
        """Read the colors, the height and the border of an input's box.

        Args:
            selector: Where the box is.

        Returns:
            Its computed color, background, height and box shadow.
        """
        return page.locator(selector).evaluate(
            "(box) => { const style = getComputedStyle(box);"
            " return { color: style.color, background: style.backgroundColor,"
            " height: style.height, shadow: style.boxShadow }; }"
        )

    # The selected day is solid in the accent, the others gray text, both
    # 32px squares, in light and in dark.
    assert [
        day("calendar", "2026-10-16"),
        day("calendar", "2026-10-15"),
        day("dark-calendar", "2026-10-16"),
        day("dark-calendar", "2026-10-15"),
    ] == [
        {
            "color": "rgb(255, 255, 255)",
            "background": "rgb(62, 99, 221)",
            "width": "32px",
            "height": "32px",
        },
        {
            "color": "rgb(28, 32, 36)",
            "background": "rgba(0, 0, 0, 0)",
            "width": "32px",
            "height": "32px",
        },
        {
            "color": "rgb(255, 255, 255)",
            "background": "rgb(62, 99, 221)",
            "width": "32px",
            "height": "32px",
        },
        {
            "color": "rgb(237, 238, 240)",
            "background": "rgba(0, 0, 0, 0)",
            "width": "32px",
            "height": "32px",
        },
    ]
    # Today, once selected, is the selected day's colors.
    page.locator("#calendar [data-value='2026-10-20']").click()
    expect(page.locator("#day")).to_have_text("date 2026-10-20")
    page.mouse.move(0, 0)
    assert day("calendar", "2026-10-20") == {
        "color": "rgb(255, 255, 255)",
        "background": "rgb(62, 99, 221)",
        "width": "32px",
        "height": "32px",
    }
    # The date input is the box of a text field, in light and in dark.
    assert [
        box("#born"),
        box("#dark-input"),
        box("#due [data-slot=date-picker-input]"),
    ] == [
        {
            "color": "rgb(28, 32, 36)",
            "background": "rgba(255, 255, 255, 0.85)",
            "height": "32px",
            "shadow": "rgba(0, 0, 47, 0.15) 0px 0px 0px 1px inset",
        },
        {
            "color": "rgb(237, 238, 240)",
            "background": "rgba(0, 0, 0, 0.25)",
            "height": "32px",
            "shadow": "rgba(214, 235, 253, 0.19) 0px 0px 0px 1px inset",
        },
        # The input of a date picker fills its field, inside the border.
        {
            "color": "rgb(28, 32, 36)",
            "background": "rgba(0, 0, 0, 0)",
            "height": "30px",
            "shadow": "none",
        },
    ]


def test_toast_shows_without_a_region_on_its_page(ui_app: AppHarness, page: Page):
    """A toast shows in the region the app is given, though no page places one.

    The pages that show a toast give the app its default region, which wraps
    every page: it is still there after navigating.
    """
    _goto_feedback(ui_app, page)
    _goto_navigation(ui_app, page)
    page.locator("#nav-notify").click()
    toasts = page.locator("[data-slot=toast]")
    expect(toasts).to_have_count(1)
    expect(toasts.locator("[data-slot=toast-title]")).to_have_text("Order placed")
    # One region for the app, at the top end: rx.toast's is at the bottom end.
    region = page.locator("[data-slot=toast-region]")
    expect(region).to_have_count(1)
    expect(region).to_have_attribute("data-side", "top")
    expect(region).to_have_attribute("data-align", "end")


def _goto_inputs(harness: AppHarness, page: Page) -> None:
    """Open the page of the form inputs.

    Args:
        harness: The running harness.
        page: The page to navigate.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url.rstrip("/") + "/inputs")
    expect(page.locator("#ready")).to_have_text("ready")


def test_color_picker_keys_and_presets_reach_state(ui_app: AppHarness, page: Page):
    """The keys move the area's thumb, a preset and a typed color set the value, in state."""
    _goto_inputs(ui_app, page)
    value = page.locator("#color_picker-value")
    committed = page.locator("#color_picker-committed")
    expect(value).to_have_text("#0ea5e9")
    # The helpers of rx.ui.color follow the value in the browser.
    expect(page.locator("#color_picker-hsl")).to_have_text("hsl(199 89% 48%)")
    expect(page.locator("#color_picker-contrast")).to_have_text("2.77")

    # A key moves the thumb a step and commits, like the end of a drag.
    thumb = page.locator("#color_picker-brand [data-slot='color-picker-area-thumb']")
    thumb.focus()
    page.keyboard.press("ArrowDown")
    expect(value).to_have_text("#0ea3e6")
    expect(committed).to_have_text("#0ea3e6")
    expect(thumb).to_be_focused()

    # The presets are one tab stop, and the arrow keys move between them.
    presets = page.locator("#color_picker-brand").get_by_role("option")
    presets.first.click()
    expect(value).to_have_text("#ef4444")
    expect(presets.first).to_have_attribute("data-selected", "")
    page.keyboard.press("ArrowRight")
    expect(presets.nth(1)).to_be_focused()
    page.keyboard.press("Enter")
    expect(value).to_have_text("#22c55e")
    expect(committed).to_have_text("#22c55e")

    # The input reads any CSS color on Enter.
    text = page.get_by_label("Color", exact=True)
    text.fill("rebeccapurple")
    text.press("Enter")
    expect(value).to_have_text("#663399")
    expect(page.locator("#color_picker-hsl")).to_have_text("hsl(270 50% 40%)")


def test_color_picker_channel_input_edits_one_channel(ui_app: AppHarness, page: Page):
    """A channel input sets its channel on Enter, and the hidden input holds the value."""
    _goto_inputs(ui_app, page)
    red = page.get_by_label("Red", exact=True)
    expect(red).to_have_value("51")
    red.fill("255")
    red.press("Enter")
    expect(page.get_by_label("Form color", exact=True)).to_have_value("#ff6699")
    expect(page.locator("input[name='color_picker_form']")).to_have_value("#ff6699")


def test_color_picker_looks_follow_the_color_mode(ui_app: AppHarness, page: Page):
    """The thumbs are rings of white in both modes; a soft input takes the dark accent."""
    _goto_inputs(ui_app, page)
    thumb = page.locator("#color_picker-brand [data-slot='color-picker-area-thumb']")
    soft = page.locator("#color_picker-form [data-slot='color-picker-input']")

    def looks() -> list[str]:
        """Read how the thumb and the soft input are drawn.

        Returns:
            The border color and the width of the thumb, then the height and the
            fill of the input.
        """
        return [
            thumb.evaluate("e => getComputedStyle(e).borderTopColor"),
            thumb.evaluate("e => getComputedStyle(e).width"),
            soft.evaluate("e => getComputedStyle(e).height"),
            soft.evaluate("e => getComputedStyle(e).backgroundColor"),
        ]

    light = looks()
    page.locator("#inputs-dark").click()
    expect(page.locator("html")).to_have_class("dark")
    dark = looks()
    assert (light, dark) == (
        ["rgb(255, 255, 255)", "16px", "40px", "rgba(0, 71, 241, 0.07)"],
        ["rgb(255, 255, 255)", "16px", "40px", "rgba(47, 98, 255, 0.235)"],
    )


def test_file_input_checks_lists_and_uploads_files(
    ui_app: AppHarness, page: Page, tmp_path: Path
):
    """A file input checks the files, lists the accepted ones and hands them to an upload.

    The handlers get a description of each file, the list removes one with
    Delete, and ``rx.upload_files`` uploads what the input holds.
    """
    _goto_inputs(ui_app, page)
    accepted = tmp_path / "notes.txt"
    accepted.write_text("hello")
    turned_down = tmp_path / "photo.png"
    turned_down.write_bytes(b"x" * 10)
    page.locator("#file_input-root input[type=file]").set_input_files([
        str(accepted),
        str(turned_down),
    ])
    expect(page.locator("#file_input-names")).to_have_text("notes.txt:5:text/plain")
    expect(page.locator("#file_input-rejected")).to_have_text("photo.png:file-type")
    expect(page.locator("#file_input-selected")).to_have_text("notes.txt")
    item = page.locator("#file_input [data-slot=file-input-item]")
    expect(item).to_have_count(1)
    expect(item.get_by_role("button")).to_have_accessible_name("Remove notes.txt")

    page.locator("#file_input-upload").click()
    expect(page.locator("#file_input-uploaded")).to_have_text("notes.txt:5")

    item.focus()
    page.keyboard.press("Delete")
    expect(item).to_have_count(0)
    expect(page.locator("#file_input-names")).to_have_text("")
    expect(page.locator("#file_input-selected")).to_have_text("")


def test_file_input_trigger_is_reached_with_the_keyboard_and_follows_the_color_mode(
    ui_app: AppHarness, page: Page
):
    """The trigger is a button in the tab order, and the drop zone is drawn from the tokens in either mode."""
    _goto_inputs(ui_app, page)
    trigger = page.locator("#file_input [data-slot=file-input-trigger]")
    trigger.focus()
    expect(trigger).to_be_focused()
    expect(trigger).to_have_attribute("type", "button")
    dropzone = page.locator("#file_input [data-slot=file-input-dropzone]")
    light = dropzone.evaluate("(element) => getComputedStyle(element).backgroundColor")
    page.locator("#inputs-dark").click()
    expect(dropzone).not_to_have_css("background-color", light)


def test_token_input_edits_text_and_tokens(ui_app: AppHarness, page: Page):
    """Typing reaches the state, Enter submits, and the cross removes a token as one piece."""
    _goto_inputs(ui_app, page)
    editor = page.get_by_role("textbox", name="Message")
    token = page.locator("#token_input [data-slot=token-input-token]")
    expect(token).to_have_text("Ada")
    editor.click()
    page.keyboard.press("End")
    page.keyboard.type("!")
    ada = '{"type":"mention","value":"ada","label":"Ada","id":"ada","status":null}'
    expect(page.locator("#token_input-value")).to_have_text(f'["Ask ",{ada}," now!"]')
    page.keyboard.press("Enter")
    expect(page.locator("#token_input-submitted")).to_have_text(
        f'["Ask ",{ada}," now!"]'
    )
    token.locator("[data-slot=token-input-token-remove]").click()
    expect(token).to_have_count(0)
    expect(page.locator("#token_input-value")).to_have_text('["Ask now!"]')
    expect(editor).to_be_focused()


def test_token_input_shows_its_placeholder_and_follows_the_color_mode(
    ui_app: AppHarness, page: Page
):
    """An empty editor draws its placeholder, and its box is drawn from the tokens in either mode."""
    _goto_inputs(ui_app, page)
    empty = page.locator("#token_input-empty")
    expect(empty).to_have_attribute("data-empty", "")
    assert (
        empty.evaluate("(element) => getComputedStyle(element, '::before').content")
        == '"Nothing yet"'
    )
    light = empty.evaluate("(element) => getComputedStyle(element).backgroundColor")
    page.locator("#inputs-dark").click()
    expect(empty).not_to_have_css("background-color", light)


def test_meter_shows_its_value_from_state(ui_app: AppHarness, page: Page):
    """A meter names itself by its label, says its value, and follows state."""
    _goto_inputs(ui_app, page)
    storage = page.get_by_role("meter", name="Storage used")
    expect(storage).to_have_attribute("aria-valuetext", "68%")
    expect(page.locator("#meter-storage [data-slot='meter-value']")).to_have_text("68%")
    page.locator("#meter-fill").click()
    expect(storage).to_have_attribute("aria-valuenow", "90")
    expect(
        page.locator("#meter-storage [data-slot='meter-indicator']")
    ).to_have_attribute("style", "inset-inline-start: 0px; width: 90%;")
    files = page.get_by_role("meter", name="Files")
    expect(files).to_have_attribute("aria-valuetext", "3 of 12 files")
    expect(page.locator("#meter-files [data-slot='meter-value']")).to_have_text("3")


def test_meter_track_follows_the_color_mode(ui_app: AppHarness, page: Page):
    """The track and the fill take the colors of the light and the dark appearance."""
    _goto_inputs(ui_app, page)
    track = "#meter-storage [data-slot='meter-track']"
    indicator = "#meter-storage [data-slot='meter-indicator']"
    read = (
        "(selectors) => selectors.map((selector) => "
        "getComputedStyle(document.querySelector(selector)).backgroundColor)"
    )
    light = page.evaluate(read, [track, indicator])
    page.locator("#inputs-dark").click()
    dark = page.evaluate(read, [track, indicator])
    assert (light, dark) == (
        ["rgba(0, 0, 51, 0.06)", "rgb(62, 99, 221)"],
        ["rgba(221, 234, 248, 0.08)", "rgb(62, 99, 221)"],
    )


def test_rating_picks_a_score_with_the_pointer_and_the_keys(
    ui_app: AppHarness, page: Page
):
    """A press, the arrow keys and Space change the score in state; a read-only one is an image."""
    _goto_inputs(ui_app, page)
    rating = page.locator("#rating-score")
    rating.get_by_role("radio", name="4 stars").click()
    expect(page.locator("#rating-value")).to_have_text("4")
    expect(rating.get_by_role("radio", name="4 stars")).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#rating-value")).to_have_text("3")
    expect(rating.get_by_role("radio", name="3 stars")).to_be_focused()
    # A deselectable rating clears on Space on its checked star.
    page.keyboard.press("Space")
    expect(page.locator("#rating-value")).to_have_text("null")
    expect(page.get_by_role("img", name="3.5 of 5")).to_be_visible()


def test_rating_fills_its_stars_up_to_the_score(ui_app: AppHarness, page: Page):
    """The fill of each star is cut where the score ends, in light and dark alike."""
    _goto_inputs(ui_app, page)
    fills = page.locator("#rating-average [data-slot='rating-item']").evaluate_all(
        '(items) => items.map((item) => getComputedStyle(item.querySelector("svg:last-of-type")).clipPath)'
    )
    assert fills == [
        "inset(0px 0% 0px 0px)",
        "inset(0px 0% 0px 0px)",
        "inset(0px 0% 0px 0px)",
        "inset(0px 50% 0px 0px)",
        "inset(0px 100% 0px 0px)",
    ]
    # The whole star under the fill, and the fill, of the first star.
    read = (
        "(item) => [...item.querySelectorAll('svg')].map("
        "(svg) => getComputedStyle(svg).color)"
    )
    star = page.locator("#rating-average [data-slot='rating-item']").first
    light = star.evaluate(read)
    page.locator("#inputs-dark").click()
    dark = star.evaluate(read)
    assert (light, dark) == (
        ["rgba(0, 0, 47, 0.15)", "rgb(62, 99, 221)"],
        ["rgba(214, 235, 253, 0.19)", "rgb(62, 99, 221)"],
    )


def test_toggle_presses_with_the_pointer_and_the_keys(ui_app: AppHarness, page: Page):
    """A toggle and a group hand what is pressed to state; the arrow keys move between toggles."""
    _goto_inputs(ui_app, page)
    pin = page.locator("#toggle-pin")
    expect(pin).to_have_attribute("aria-pressed", "false")
    pin.click()
    expect(page.locator("#toggle-pinned")).to_have_text("true")
    expect(pin).to_have_attribute("aria-pressed", "true")
    pin.press("Space")
    expect(page.locator("#toggle-pinned")).to_have_text("false")

    group = page.locator("#toggle-group")
    group.get_by_role("button", name="italic").click()
    expect(page.locator("#toggle-formats")).to_have_text('["bold","italic"]')
    # The group is one tab stop: the arrow keys move the focus, Space presses.
    page.keyboard.press("ArrowRight")
    expect(group.get_by_role("button", name="underline")).to_be_focused()
    page.keyboard.press("Space")
    expect(page.locator("#toggle-formats")).to_have_text(
        '["bold","italic","underline"]'
    )
    page.keyboard.press("Home")
    expect(group.get_by_role("button", name="bold")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#toggle-formats")).to_have_text('["italic","underline"]')


def test_a_refused_press_of_a_client_state_toggle_shows_the_real_value_at_once(
    ui_app: AppHarness, page: Page
):
    """Client state is back by the next render, so nothing holds the press its handler refused."""
    _goto_inputs(ui_app, page)
    locked = page.locator("#toggle-locked")
    expect(locked).to_have_attribute("aria-pressed", "false")
    locked.click()
    # Well inside the 5 seconds a value of the backend state is held for.
    page.wait_for_timeout(300)
    expect(locked).to_have_attribute("aria-pressed", "false", timeout=200)


def test_toggle_is_gray_at_rest_and_accent_when_pressed(ui_app: AppHarness, page: Page):
    """A pressed toggle takes the accent color, in light and dark alike."""
    _goto_inputs(ui_app, page)
    probe = {"toggle-pin": {"color": ""}}
    page.mouse.move(0, 0)
    rest = _computed_styles(page, probe)
    page.locator("#toggle-pin").click()
    page.mouse.move(0, 0)
    pressed = _computed_styles(page, probe)
    page.locator("#inputs-dark").click()
    dark = _computed_styles(page, probe)
    assert (rest, pressed, dark) == (
        {"toggle-pin": {"color": "rgba(0, 7, 20, 0.624)"}},
        {"toggle-pin": {"color": "rgba(0, 43, 183, 0.773)"}},
        {"toggle-pin": {"color": "rgb(158, 177, 255)"}},
    )


def test_number_input_steps_with_keys_and_buttons(ui_app: AppHarness, page: Page):
    """The keys and the step buttons change the number, which reaches the state."""
    _goto_inputs(ui_app, page)
    count = page.locator("#number_input-count")
    expect(count).to_have_value("3")
    count.press("ArrowUp")
    expect(page.locator("#number_input-value")).to_have_text("4")
    expect(page.locator("#number_input-committed")).to_have_text("4")
    section = page.locator("#number_input")
    section.get_by_role("button", name="Increase").first.click()
    expect(count).to_have_value("5")
    expect(page.locator("#number_input-value")).to_have_text("5")
    # A typed number is clamped and formatted when it is committed.
    count.fill("1200")
    count.press("Enter")
    expect(count).to_have_value("1,000")
    expect(page.locator("#number_input-committed")).to_have_text("1000")
    count.press("Home")
    expect(page.locator("#number_input-value")).to_have_text("0")
    expect(section.get_by_role("button", name="Decrease").first).to_have_attribute(
        "data-disabled", ""
    )
    # Typed fast, every key reaches the input and the state.
    count.press("Control+a")
    count.press_sequentially("987", delay=0)
    expect(page.locator("#number_input-value")).to_have_text("987")
    expect(count).to_have_value("987")
    # A percent is a fraction, shown in the format.
    percent = page.locator("#number_input-percent")
    expect(percent).to_have_value("50%")
    percent.press("ArrowUp")
    expect(percent).to_have_value("51%")


def test_number_input_box_looks_like_a_text_field(ui_app: AppHarness, page: Page):
    """The box takes the focus ring of a text field, in light and dark."""
    _goto_inputs(ui_app, page)
    count = page.locator("#number_input-count")
    group = page.locator("#number_input [data-slot='number-input-group']").first
    count.focus()
    assert group.evaluate(
        "(e) => { const s = getComputedStyle(e); return [s.outlineStyle, s.outlineWidth, s.height] }"
    ) == ["solid", "2px", "32px"]
    light = group.evaluate("(e) => getComputedStyle(e).backgroundColor")
    page.locator("#inputs-dark").click()
    page.wait_for_function(
        "([e, light]) => getComputedStyle(e).backgroundColor !== light",
        arg=[group.element_handle(), light],
    )
    scrub = page.locator("#number_input-scrub")
    assert scrub.evaluate(
        "(e) => { const s = getComputedStyle(e); return [s.cursor, s.alignSelf] }"
    ) == ["ew-resize", "center"]


def test_otp_input_fills_its_slots_from_one_input(ui_app: AppHarness, page: Page):
    """Typed fast, every accepted character reaches a slot and the state.

    A character the pattern refuses is dropped, the active slot is ringed
    and draws the caret, and a full code is committed.
    """
    _goto_inputs(ui_app, page)
    code = page.locator("#otp_input-code")
    slots = page.locator("#otp_input [data-slot='otp-input-slot']")
    code.focus()
    first = slots.nth(0)
    expect(first).to_have_attribute("data-fake-caret", "")
    assert first.evaluate(
        "(e) => [getComputedStyle(e).outlineStyle, getComputedStyle(e, '::after').animationName !== 'none']"
    ) == ["solid", True]
    code.press_sequentially("12a3456", delay=0)
    expect(page.locator("#otp_input-value")).to_have_text("123456")
    expect(page.locator("#otp_input-complete")).to_have_text("123456")
    assert slots.evaluate_all(
        "(slots) => slots.slice(0, 6).map((s) => s.textContent)"
    ) == [
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
    ]
    expect(page.locator("#otp_input [data-slot='otp-input']").first).to_have_attribute(
        "data-complete", ""
    )
    code.press("Backspace")
    expect(page.locator("#otp_input-value")).to_have_text("12345")
    # A regular expression of the source given: hexadecimal digits.
    hex_code = page.locator("#otp_input-hex")
    hex_code.press_sequentially("1ZF9B")
    expect(hex_code).to_have_value("1F9B")


def test_password_input_keeps_every_key_and_shows_on_toggle(
    ui_app: AppHarness, page: Page
):
    """Typed fast into a field bound to state, no key is lost; the toggle shows it."""
    _goto_inputs(ui_app, page)
    field = page.locator("#password_input-field")
    field.press_sequentially("hunter2!", delay=0)
    expect(page.locator("#password_input-value")).to_have_text("hunter2!")
    expect(field).to_have_value("hunter2!")
    expect(field).to_have_attribute("type", "password")
    toggle = page.locator("#password_input").get_by_role("button", name="Show password")
    eyes = toggle.locator("svg")
    assert [
        eye.evaluate("(e) => getComputedStyle(e).display") for eye in eyes.all()
    ] == ["block", "none"]
    toggle.click()
    expect(field).to_have_attribute("type", "text")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#password_input-shown")).to_have_text("true")
    # A press with the pointer leaves the focus in the input.
    expect(field).to_be_focused()
    assert [
        eye.evaluate("(e) => getComputedStyle(e).display") for eye in eyes.all()
    ] == ["none", "block"]
    # The keyboard reaches the toggle after the input, and Space presses it.
    field.press("Tab")
    expect(toggle).to_be_focused()
    toggle.press("Space")
    expect(field).to_have_attribute("type", "password")
    # Submitting hides the password, which the form hands over.
    toggle.press("Space")
    page.locator("#password_input-submit").click()
    expect(page.locator("#password_input-submitted")).to_have_text(
        '{"password": "hunter2!"}'
    )
    expect(field).to_have_attribute("type", "password")
    expect(page.locator("#password_input-shown")).to_have_text("false")


def test_button_submits_its_form_unless_a_trigger_renders_it(
    ui_app: AppHarness, page: Page
):
    """A button submits its form as a native one does; a trigger's and a typed one do not."""
    _goto_inputs(ui_app, page)
    submitted = page.locator("#button-submitted")
    page.locator("#button-open").click()
    expect(page.locator("[data-slot='dialog-content']")).to_be_visible()
    page.locator("#button-close").click()
    expect(page.locator("[data-slot='dialog-content']")).to_be_hidden()
    page.locator("#button-plain").click()
    expect(submitted).to_have_text("")
    page.locator("#button-send").focus()
    page.keyboard.press("Enter")
    expect(submitted).to_have_text('{"who": "ada"}')


def test_button_disabled_but_focusable_and_a_disabled_link(
    ui_app: AppHarness, page: Page
):
    """A disabled button can keep the focus and runs nothing; a disabled link stays a link that cannot navigate."""
    _goto_inputs(ui_app, page)
    off = page.locator("#button-off")
    off.focus()
    expect(off).to_be_focused()
    expect(off).to_have_attribute("aria-disabled", "true")
    off.press("Enter")
    off.press("Space")
    off.click(force=True)
    expect(page.locator("#button-clicks")).to_have_text("0")
    link = page.locator("#button-link")
    expect(link).to_have_attribute("href", "/wave")
    expect(link).to_have_attribute("data-slot", "button")
    here = page.url
    link.click(force=True)
    expect(page).to_have_url(here)


def test_label_names_and_reaches_its_control(ui_app: AppHarness, page: Page):
    """A label names a slider's thumb and focuses it; one around a switch toggles it."""
    _goto_inputs(ui_app, page)
    page.locator("#label-volume-label").click()
    thumb = page.get_by_role("slider", name="Volume")
    expect(thumb).to_be_focused()
    thumb.press("ArrowRight")
    expect(thumb).to_have_value("41")
    updates = page.locator("#label-updates")
    expect(updates).not_to_be_checked()
    page.get_by_text("Updates", exact=True).click()
    expect(updates).to_be_checked()
    style = page.locator("#label-volume-label").evaluate(
        "e => { const s = getComputedStyle(e); return [s.fontWeight, s.fontSize]; }"
    )
    assert style == ["500", "14px"]


def test_text_area_bound_to_state_follows_typing(ui_app: AppHarness, page: Page):
    """A text area bound to state keeps what is typed, and the state follows it."""
    _goto_inputs(ui_app, page)
    notes = page.locator("#text_area-notes")
    expect(notes).to_have_attribute("data-slot", "textarea")
    notes.focus()
    notes.press("End")
    notes.press_sequentially(" there")
    expect(page.locator("#text_area-text")).to_have_text("Hi there")
    expect(notes).to_have_value("Hi there")


def test_text_area_grows_and_submits_on_its_shortcut(ui_app: AppHarness, page: Page):
    """Shift+Enter starts a line and the text area grows; Enter hands the value to on_submit."""
    _goto_inputs(ui_app, page)
    chat = page.locator("#text_area-chat")
    before = chat.evaluate("e => e.offsetHeight")
    chat.press_sequentially("one")
    chat.press("Shift+Enter")
    chat.press_sequentially("two")
    chat.press("Shift+Enter")
    chat.press_sequentially("three")
    assert chat.evaluate("e => e.offsetHeight") > before
    chat.press("Enter")
    expect(page.locator("#text_area-sent")).to_have_text("one\ntwo\nthree")
    expect(chat).to_have_value("one\ntwo\nthree")


def test_segmented_control_fits_a_narrow_screen(ui_app: AppHarness, page: Page):
    """Five items fit a 375px screen: the control is no wider than its container."""
    page.set_viewport_size({"width": 375, "height": 800})
    _goto_controls(ui_app, page)
    control, box = page.locator("#periods"), page.locator("#periods-box")
    assert control.evaluate("e => e.getBoundingClientRect().right") <= box.evaluate(
        "e => e.getBoundingClientRect().right"
    )


def test_segmented_control_radio_is_the_target_and_text_is_written_once(
    ui_app: AppHarness, page: Page
):
    """A radio button found by its role and name is checked by a real click, and an item's text is one element."""
    _goto_controls(ui_app, page)
    view = page.locator("#view")
    expect(view.get_by_text("List", exact=True)).to_have_count(1)
    expect(page.locator("#periods").get_by_text("7 days", exact=True)).to_have_count(1)
    view.get_by_role("radio", name="List").check()
    expect(view.get_by_role("radio", name="List")).to_be_checked()
    expect(view.get_by_role("radio", name="Grid")).not_to_be_checked()
    periods = page.locator("#periods")
    periods.get_by_role("radio", name="30 days").click()
    expect(periods.get_by_role("radio", name="30 days")).to_be_checked()


def test_group_roots_are_named_and_their_items_are_labels(
    ui_app: AppHarness, page: Page
):
    """``aria_label`` names a group, an item's text checks it, and the root lays the items in a row."""
    _goto_controls(ui_app, page)
    shipping = page.get_by_role("radiogroup", name="Shipping speed")
    expect(shipping).to_have_attribute("id", "shipping")
    expect(page.get_by_role("group", name="Notifications")).to_have_attribute(
        "id", "notify"
    )
    express = shipping.get_by_role("radio", name="Express")
    expect(express).not_to_be_checked()
    shipping.get_by_text("Express", exact=True).click()
    expect(express).to_be_checked()
    expect(shipping.get_by_role("radio", name="Standard")).not_to_be_checked()
    expect(shipping).to_have_css("flex-direction", "row")
    expect(shipping).to_have_css("column-gap", "16px")
