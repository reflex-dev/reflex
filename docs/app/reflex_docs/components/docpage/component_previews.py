"""Drawn previews of the library components, themed through CSS variables."""

from functools import cache
from html import escape

import reflex as rx

RECTS = {
    "b": ("panel", "hair"),
    "s": ("ink", ""),
    "m": ("muted", ""),
    "g": ("grey", ""),
    "o": ("panel", "mid"),
    "d": ("", "mid"),
    "e": ("on-ink", ""),
}
FILLS = {"f": "ink", "h": "mid", "q": "grey", "p": "muted", "E": "on-ink"}
STROKES = {
    "l": ("hair", 1),
    "i": ("ink", 1.5),
    "k": ("mid", 1.5),
    "a": ("on-ink", 1.6),
    "A": ("mid", 1.6),
    "I": ("ink", 3),
    "K": ("grey", 3),
    "J": ("ink", 7),
    "j": ("grey", 7),
    "D": ("ink", 1.5),
}
DASHES = {"d": "3 3", "D": "4 4"}
TEXTS = {
    "t": ("secondary", 12, 400, ""),
    "T": ("ink", 12, 450, ""),
    "B": ("ink", 12, 700, ""),
    "w": ("on-ink", 12, 450, ""),
    "c": ("ink", 11, 400, ' font-family="var(--font-jetbrains)"'),
    "Z": ("ink", 24, 450, ' letter-spacing="-.03em"'),
    "z": ("ink", 20, 650, ""),
    "y": ("ink", 20, 400, ' font-style="italic"'),
}
ANCHORS = {"c": ' text-anchor="middle"', "r": ' text-anchor="end"'}

# Distance from the middle of a line of text to its baseline, in em.
BASELINE_SHIFT = 0.36

HTML_TAG = "b,56,41,84,30,8;c,98,56,<{}>,c"

# Marks on a 196 by 112 canvas, separated by semicolons. The first letter picks
# a style from the tables above. The rest is "x,y,width,height,radius" for a
# rectangle, "path data" for a path, and "x,middle,words[,c or r]" for a text,
# which starts at x unless it is centered on it (c) or ends there (r).
DRAWINGS = {
    "Avatar": "s,35,37,38,38,19;g,79,37,38,38,19;b,123,37,38,38,19;w,54,56,AK,c;T,98,56,MR,c;t,142,56,+3,c",
    "Badge": "s,30,46,42,20,10;w,51,56,New,c;b,78,46,44,20,10;T,100,56,Beta,c;g,128,46,38,20,10;T,147,56,v2,c",
    "Callout": "b,26,37,144,38,9;i,M44 48A8 8 0 1 1 44 64A8 8 0 1 1 44 48M44 55.5V60M44 52V52.2;T,60,56,Update available",
    "Code Block": 'b,26,20,144,72,9;c,38,38,def index():;c,38,56,  return rx.text(;c,38,74,    "Hello")',
    "Data List": "t,30,32,Status;T,166,32,Active,r;l,M30 44H166;t,30,56,Plan;T,166,56,Team,r;l,M30 68H166;t,30,80,Seats;T,166,80,12,r",
    "Icon": "i,M54 45L57.4 52L65 53L59.5 58.3L60.8 66L54 62.3L47.2 66L48.5 58.3L43 53L50.6 52ZM98 66C86 58 87 47 93 47C96 47 98 50 98 51C98 50 100 47 103 47C109 47 110 58 98 66ZM135 61V54A7 7 0 0 1 149 54V61L151 63H133ZM140 67H144",
    "List": "s,50,34,4,4,2;T,62,36,Connect data;s,50,54,4,4,2;T,62,56,Build an app;s,50,74,4,4,2;T,62,76,Deploy",
    "Moment": "i,M48 47A9 9 0 1 1 48 65A9 9 0 1 1 48 47M48 51V56L51.5 58;T,66,56,3 minutes ago",
    "Progress": "T,30,43,Uploading;t,166,43,64%,r;g,30,59,136,6,3;s,30,59,87,6,3",
    "Scroll Area": "b,38,20,120,72,9;g,50,34,80,5,2.5;g,50,47,62,5,2.5;g,50,60,80,5,2.5;g,50,73,48,5,2.5;m,146,28,4,56,2;s,146,28,4,24,2",
    "Spinner": "K,M98 42A14 14 0 1 1 98 70A14 14 0 1 1 98 42;I,M98 42A14 14 0 0 1 112 56",
    "Accordion": "b,28,18,140,76,9;T,40,33,What is Reflex?;i,M149 35L153 31L157 35;g,40,46,104,4,2;g,40,55,76,4,2;l,M28 68H168;t,40,81,Is it free?;k,M149 79L153 83L157 79",
    "Segmented Control": "g,30,41,136,30,15;b,33,44,64,24,12;T,65,56,Day,c;T,131,56,Week,c",
    "Tabs": "T,32,40,Account;t,92,40,Team;t,136,40,Billing;l,M28 52H172;i,M32 52H77;g,32,66,116,5,2.5;g,32,78,80,5,2.5",
    "Auto Scroll": "b,38,16,120,66,9;g,50,30,60,5,2.5;g,50,42,84,5,2.5;g,50,54,46,5,2.5;s,87,71,22,22,11;a,M98 77V87M94 83L98 87L102 83",
    "Cond": "k,M72 56H84Q90 56 90 50V44Q90 38 96 38H110M72 56H84Q90 56 90 62V68Q90 74 96 74H110;b,30,45,42,22,11;T,51,56,if,c;s,110,27,54,22,11;w,137,38,True,c;b,110,63,54,22,11;t,137,74,False,c",
    "Foreach": "k,M72 56H108M90 56V36Q90 30 96 30H108M90 56V76Q90 82 96 82H108;s,28,45,44,22,11;w,50,56,each,c;b,108,20,58,20,6;b,108,46,58,20,6;b,108,72,58,20,6;g,116,28,36,4,2;g,116,54,36,4,2;g,116,80,36,4,2",
    "Match": "b,36,18,124,22,7;t,47,29,case 1;s,36,45,124,22,7;w,47,56,case 2;a,M143 56L146 59L151.5 53;b,36,72,124,22,7;t,47,83,case 3",
    "Button": "s,45,40,106,32,16;w,98,56,Save changes,c",
    "Checkbox": "s,46,35,16,16,4;a,M50 43L53 46L58.5 40;T,72,43,Email updates;o,46,61,16,16,4;t,72,69,Weekly digest",
    "Form": "b,34,14,128,84,10;T,46,29,Sign up;m,46,41,104,18,5;s,46,68,54,20,10;w,73,78,Submit,c",
    "Input": "b,28,40,140,32,8;t,40,56,Enter your email",
    "Radio Group": "o,58,35,16,16,8;s,62.5,39.5,7,7,3.5;T,84,43,Monthly;o,58,61,16,16,8;t,84,69,Yearly",
    "Select": "b,28,40,140,32,8;T,40,56,Last 30 days;k,M148 54L152 58L156 54",
    "Slider": "g,30,54,136,4,2;s,30,54,80,4,2;o,102,48,16,16,8",
    "Switch": "s,52,45,38,22,11;e,71,48,16,16,8;g,106,45,38,22,11;b,109,48,16,16,8",
    "Text Area": "b,28,20,140,72,9;t,40,36,Write a message;k,M154 86L162 78M159 86L162 83",
    "Upload": "d,30,18,136,76,10;i,M98 52V34M91 41L98 34L105 41;t,98,72,Drop files here,c",
    "Aspect Ratio": "b,44,26,108,60,6;k,M54 42V36H60M142 70V76H136;T,98,56,16:9,c",
    "Box": "d,46,20,104,72,8;b,58,32,80,48,6",
    "Card": "b,44,16,108,80,10;m,52,24,92,34,6;g,52,68,60,5,2.5;g,52,80,40,5,2.5",
    "Center": "d,34,20,128,72,8;s,82,43,32,26,6",
    "Container": "d,28,20,140,72,8;b,52,20,92,72,0;g,64,36,68,5,2.5;g,64,49,54,5,2.5;g,64,62,68,5,2.5;g,64,75,36,5,2.5",
    "Flex": "d,28,32,140,48,8;s,36,40,34,32,5;g,76,40,34,32,5;g,116,40,44,32,5",
    "Fragment": "I,M84 42L70 56L84 70M112 42L126 56L112 70",
    "Grid": "s,40,24,36,30,5;g,80,24,36,30,5;g,120,24,36,30,5;g,40,58,36,30,5;g,80,58,36,30,5;g,120,58,36,30,5",
    "Inset": "b,44,16,108,80,10;q,M44.5 58V26A9.5 9.5 0 0 1 54 16.5H142A9.5 9.5 0 0 1 151.5 26V58Z;g,54,68,64,5,2.5;g,54,80,44,5,2.5",
    "Section": "b,34,14,128,24,5;s,34,43,128,26,5;b,34,74,128,24,5",
    "Separator": "g,46,30,84,5,2.5;g,46,41,56,5,2.5;i,M46 56H150;g,46,66,84,5,2.5;g,46,77,56,5,2.5",
    "Spacer": "s,32,43,28,26,5;s,136,43,28,26,5;k,M70 56H126M74 52L70 56L74 60M122 52L126 56L122 60",
    "Stack": "s,54,20,88,20,5;g,54,46,88,20,5;g,54,72,88,20,5",
    "Audio": "b,26,38,144,36,18;s,32,44,24,24,12;E,M41.5 51.5L49 56L41.5 60.5Z;i,M66 53V59M72 49V63M78 52V60M84 46V66M90 50V62;k,M96 53V59M102 48V64M108 52V60M114 50V62M120 54V58;t,160,56,1:24,r",
    "Image": "b,44,18,108,76,9;i,M54 84L82 52L104 76L118 62L140 84M126 32A7 7 0 1 1 126 46A7 7 0 1 1 126 32",
    "Video": "s,40,18,116,76,9;e,83,39,30,30,15;f,M94 47.5L104.5 54L94 60.5Z;A,M52 83H144;a,M52 83H88",
    "Clipboard": "b,34,40,128,32,16;c,48,56,reflex run;i,M142 53H151V62H142ZM139 58V50H147",
    "HTML Embed": "b,34,18,128,76,9;l,M34 34H162;k,M42 26H42.5M48 26H48.5M54 26H54.5;i,M86 54L76 64L86 74M110 54L120 64L110 74M102 52L94 76",
    "Memo": "d,64,20,92,48,8;b,40,40,92,48,8;c,86,64,@rx.memo,c",
    "Script": "b,34,18,128,76,9;c,46,34,<script>;g,58,48,72,5,2.5;g,58,60,48,5,2.5;c,46,78,</script>",
    "Skeleton": "g,38,38,36,36,18;g,86,43,74,8,4;m,86,60,50,8,4",
    "Theme": "b,40,32,54,48,9;s,102,32,54,48,9;T,67,56,Aa,c;w,129,56,Aa,c",
    "Alert Dialog": "b,28,20,140,72,10;T,40,38,Delete project?;t,106,74,Cancel,r;s,114,63,46,22,11;w,137,74,Delete,c",
    "Context Menu": "f,M36 24L36 40L40 36.5L43 43L45.5 42L42.7 35.5L48 35Z;b,56,16,100,80,9;m,60,20,92,23,6;T,70,32,Copy;t,70,56,Rename;t,70,80,Archive",
    "Dialog": "b,28,16,140,80,10;T,40,32,Edit profile;k,M150 29L156 35M156 29L150 35;m,40,45,116,18,5;s,114,71,42,18,9;w,135,80,Save,c",
    "Drawer": "m,28,16,140,80,8;g,40,30,44,5,2.5;g,40,42,30,5,2.5;b,100,16,68,80,8;g,111,30,42,5,2.5;g,111,42,30,5,2.5;g,111,54,36,5,2.5;s,111,74,34,13,6.5",
    "Dropdown Menu": "b,52,12,92,26,13;T,92,25,Options,c;k,M122 23.5L125.5 27L129 23.5;b,52,44,92,54,8;T,64,58,Edit;t,64,83,Duplicate;l,M52 71H144",
    "Hover Card": "T,98,26,@reflex,c;i,M76 36H120;b,36,46,124,50,9;s,46,58,26,26,13;w,59,71,R,c;g,82,62,64,5,2.5;g,82,75,44,5,2.5",
    "Popover": "s,66,14,64,24,12;w,98,26,Filter,c;b,38,46,120,52,9;T,50,60,Status;s,126,54,22,12,6;e,138,56,8,8,4;t,50,84,Owner;g,126,78,22,12,6;b,128,80,8,8,4",
    "Toast": "b,28,38,140,36,9;s,39,48,16,16,8;a,M43.5 56.5L46 59L50.5 53.5;T,64,56,Changes saved",
    "Tooltip": "s,56,24,84,26,7;w,98,37,Add to list,c;f,M93 49.5H103L98 55Z;b,84,62,28,28,14;i,M98 71V81M93 76H103",
    "Data Editor": "b,28,20,140,72,7;l,M28 38H168M28 56H168M28 74H168M54 20V92M111 20V92;t,82,29,A,c;t,139,29,B,c;t,41,47,1,c;t,41,65,2,c;t,41,83,3,c;T,62,47,128;T,119,47,96;T,62,65,204;T,119,65,71;i,M54 38H111V56H54Z",
    "Data Table": "b,28,14,140,66,9;t,39,25,Name;t,157,25,Due,r;l,M28 36H168M28 58H168;T,39,47,Alder;t,157,47,3 days,r;T,39,69,Birch;t,157,69,1 day,r;k,M84 87L80 91L84 95M112 87L116 91L112 95;T,98,91,1,c",
    "Table": "b,28,20,140,72,9;l,M28 44H168M28 68H168;T,39,32,Alder;t,157,32,3 days,r;T,39,56,Birch;t,157,56,1 day,r;T,39,80,Cedar;t,157,80,On time,r",
    "Blockquote": "I,M42 36V76;T,56,47,Write Python.;t,56,65,Ship web apps.",
    "Code": "b,50,43,96,26,7;c,98,56,rx.State,c",
    "Em": "y,98,56,emphasis,c",
    "Heading": "Z,98,56,Heading,c",
    "Kbd": "b,46,40,32,32,8;T,62,56,⌘,c;b,82,40,32,32,8;T,98,56,⇧,c;b,118,40,32,32,8;T,134,56,K,c",
    "Link": "T,90,55,Read the docs,c;i,M50 65H129M137 59L144 52M139 52H144V57",
    "Markdown": "b,24,20,148,72,9;l,M104 20V92;c,34,37,# Title;c,34,56,**bold**;c,34,75,- item;T,114,37,Title;B,114,56,bold;s,114,73,4,4,2;T,123,75,item",
    "Quote": "Z,98,56,“Hello”,c",
    "Strong": "z,98,56,strong,c",
    "Text": "t,98,47,Plain text for,c;t,98,65,your interface,c",
    "HTML HTML": HTML_TAG.format("html"),
    "HTML Text": HTML_TAG.format("p"),
    "HTML Layout": HTML_TAG.format("main"),
    "HTML Forms": HTML_TAG.format("form"),
    "HTML Media": HTML_TAG.format("img"),
    "HTML Tables": HTML_TAG.format("table"),
    "HTML SVG": HTML_TAG.format("svg"),
    "Area Chart": "q,M30 90V70L64 56L98 62L132 36L166 26V90Z;i,M30 70L64 56L98 62L132 36L166 26;l,M30 90H166",
    "Bar Chart": "g,42,62,16,28,3;g,66,46,16,44,3;g,90,54,16,36,3;s,114,28,16,62,3;g,138,38,16,52,3",
    "Composed Chart": "g,42,64,16,26,3;g,66,54,16,36,3;g,90,60,16,30,3;g,114,44,16,46,3;g,138,50,16,40,3;i,M50 50L74 38L98 44L122 26L146 32",
    "Error Bar": "k,M56 40V76M50 40H62M50 76H62M98 28V60M92 28H104M92 60H104M140 34V80M134 34H146M134 80H146;s,51,53,10,10,5;s,93,39,10,10,5;s,135,52,10,10,5",
    "Funnel Chart": "f,M36 22H160L144 43H52Z;h,M54 46H142L128 66H68Z;q,M70 69H126L115 90H81Z",
    "Line Chart": "l,M30 90H166M30 56H166M30 22H166;k,M30 80L64 72L98 74L132 58L166 50;i,M30 68L64 52L98 58L132 34L166 26",
    "Pie Chart": "q,M98 22A34 34 0 1 1 98 90A34 34 0 1 1 98 22Z;h,M98 56H132A34 34 0 0 1 98 90Z;f,M98 56V22A34 34 0 0 1 132 56Z",
    "Radar Chart": "q,M98 30L124 49.5L112 77L83 78L72 49.5Z;l,M98 20L134.1 46.3L120.3 88.7H75.7L61.9 46.3ZM98 39L116 52.1L109.2 73.4H86.8L80 52.1ZM98 58V20M98 58L134.1 46.3M98 58L120.3 88.7M98 58L75.7 88.7M98 58L61.9 46.3;i,M98 30L124 49.5L112 77L83 78L72 49.5Z",
    "Radial Bar Chart": "j,M98 24A32 32 0 1 1 98 88A32 32 0 1 1 98 24M98 37A19 19 0 1 1 98 75A19 19 0 1 1 98 37;J,M98 24A32 32 0 1 1 66 56M98 37A19 19 0 0 1 98 75",
    "Sankey Chart": "q,M40 24C98 24 98 24 156 24V46C98 46 98 48 40 48Z;p,M40 48C98 48 98 66 156 66V74C98 74 98 58 40 58Z;q,M40 68C98 68 98 74 156 74V90C98 90 98 86 40 86Z;s,35,24,6,34,2;s,35,68,6,18,2;s,155,24,6,22,2;s,155,66,6,24,2",
    "Scatter Chart": "l,M34 20V90H166;s,50,68,8,8,4;g,64,52,8,8,4;s,78,60,8,8,4;g,90,38,8,8,4;s,102,46,8,8,4;s,118,30,8,8,4;g,128,48,8,8,4;s,146,24,8,8,4",
    "Treemap": "s,30,20,62,72,5;g,96,20,70,40,5;g,96,64,40,28,5;m,140,64,26,28,5",
    "Axis": "i,M42 20V86H166;k,M36 34H42M36 51H42M36 68H42M68 86V92M94 86V92M120 86V92M146 86V92",
    "Brush": "k,M30 56L56 42L82 50L108 30L134 38L166 24;b,30,70,136,20,4;g,70,70,52,20,0;s,67,70,5,20,2.5;s,120,70,5,20,2.5",
    "Cartesian Grid": "k,M34 22H162V90H34ZM34 39H162M34 56H162M34 73H162M66 22V90M98 22V90M130 22V90",
    "Label": "k,M30 82L64 66L98 52L132 64L166 46;s,93,47,10,10,5;b,78,17,40,22,11;T,98,28,128,c",
    "Legend": "s,54,37,10,10,3;T,74,42,This year;g,54,65,10,10,3;t,74,70,Last year",
    "Reference": "k,M30 82L64 68L98 74L132 40L166 28;D,M30 54H166;T,30,43,Target",
    "Chart Tooltip": "l,M84 18V92;k,M30 76L57 62L84 66L111 78L166 74;s,79,61,10,10,5;b,94,20,60,42,8;t,104,33,May;T,104,49,1284",
    "Plotly": "l,M32 18V92H166;g,42,56,26,26,13;s,74,30,38,38,19;g,120,56,20,20,10;h,M142 26A8 8 0 1 1 142 42A8 8 0 1 1 142 26Z",
    "Pyplot": "b,34,20,128,72,0;l,M34 56H162;i,M34 56C44 24 56 24 66 56C76 88 88 88 98 56C108 24 120 24 130 56C140 88 152 88 162 56",
}
FALLBACK = "b,44,26,108,60,9;g,56,40,60,5,2.5;g,56,53,84,5,2.5;g,56,66,44,5,2.5"


def _normalize(name: str) -> str:
    """Reduce a component name to its lowercase letters and digits.

    Args:
        name: Component name in any spelling, such as data_table or Data Table.

    Returns:
        The comparable name.
    """
    return "".join(char for char in name.lower() if char.isalnum())


KINDS = {_normalize(kind): kind for kind in DRAWINGS}


def preview_kind(name: str, section: str) -> str | None:
    """Find the drawing of a component.

    Args:
        name: Component name in any spelling.
        section: Library category, which tells apart names used twice.

    Returns:
        A key of DRAWINGS, or None when the component has no drawing.
    """
    key = _normalize(name)
    match _normalize(section):
        case "html":
            key = f"html{key}"
        case "general" if key == "tooltip":
            key = "charttooltip"
    return KINDS.get(key)


def _color(name: str) -> str:
    """Resolve a palette color to the variable set in docs-previews.css.

    Args:
        name: Palette color, or an empty string for no paint.

    Returns:
        A value for the fill and stroke attributes.
    """
    return f"var(--preview-{name})" if name else "none"


def _shape(style: str, values: str) -> str:
    """Draw a rectangle or a path.

    Args:
        style: Key of RECTS, FILLS or STROKES.
        values: Geometry of the mark.

    Returns:
        SVG markup.
    """
    dash = f' stroke-dasharray="{DASHES[style]}"' if style in DASHES else ""
    if style in RECTS:
        x, y, width, height, radius = values.split(",")
        fill, stroke = map(_color, RECTS[style])
        return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}" stroke="{stroke}"{dash}/>'
    if style in FILLS:
        return f'<path d="{values}" fill="{_color(FILLS[style])}"/>'
    color, width = STROKES[style]
    return f'<path d="{values}" stroke="{_color(color)}" stroke-width="{width}"{dash}/>'


def _text(style: str, values: str) -> str:
    """Draw a line of text.

    Args:
        style: Key of TEXTS.
        values: Position, words and optional alignment.

    Returns:
        SVG markup.
    """
    x, middle, words, *align = values.split(",")
    color, size, weight, extra = TEXTS[style]
    baseline = round(float(middle) + size * BASELINE_SHIFT, 2)
    anchor = ANCHORS[align[0]] if align else ""
    words = escape(words, quote=False).replace(" ", "\N{NO-BREAK SPACE}")
    return f'<text x="{x}" y="{baseline}" fill="{_color(color)}" font-size="{size}" font-weight="{weight}"{extra}{anchor}>{words}</text>'


@cache
def preview_svg(kind: str | None) -> str:
    """Draw a component, with its words above its shapes.

    Args:
        kind: Key of DRAWINGS, or None for the neutral fallback.

    Returns:
        SVG markup that follows the page theme.
    """
    drawing = DRAWINGS[kind] if kind else FALLBACK
    marks = [mark.split(",", 1) for mark in drawing.split(";")]
    shapes = [_shape(*mark) for mark in marks if mark[0] not in TEXTS]
    texts = [_text(*mark) for mark in marks if mark[0] in TEXTS]
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 196 112" fill="none">{"".join(shapes + texts)}</svg>'


def component_preview(name: str, section: str) -> rx.Component:
    """Draw a decorative preview that fills its container.

    Args:
        name: Component name in any spelling.
        section: Library category of the component.

    Returns:
        The drawing on its neutral stage.
    """
    return rx.html(
        preview_svg(preview_kind(name, section)),
        aria_hidden=True,
        class_name="docs-preview",
    )
