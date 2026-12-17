"""String-op corpus shared by the app (Var side) and the driver (Python side).

Each case: (id, input, op) where op(s, H) returns a str-like (str or StringVar).
H abstracts the few places Python and Var spellings differ.
"""

PYWS = "\t\n\v\f\r\x1c\x1d\x1e\x1f \x85\xa0 " + "".join(chr(c) for c in range(0x2000, 0x200B)) + "    　"

TITLE_INPUTS = [
    "hello world", "HELLO WORLD", "ǆemal ǉubljana", "ﬁsh ﬂour", "ßa ßb",
    "they're bill's friends", "hello-world 3rd x2y", "ǅ ǈ ǋ", "Ǳ ǲ ǳ",
    "ᾳσ ᾀ", "ΣΑΣ ΟΔΟΣ", "İstanbul", "ŉ", "a1b2c3", "",
    "  leading", "ⓐⓑ ⓒ", "ǰ", "ﬀ ﬃ ﬆ", "ⅷ ⅰ", "\U00010428\U00010429 \U0001042a",
    "o'neil", "ﬓ", "և", "ა ბ", "ǆ1ǆ", "MᴀcDonald", "ﬁ-ﬁ", "Σ", "aΣ",
    "aΣb", "a.Σ", "Ꭰᏸ", "école ÉCOLE", "i̇x", "ẞß",
]
STRIP_INPUTS = [
    PYWS + "a" + PYWS, "﻿a﻿", "​a᠎", "\x85a\x85", "\x1ca\x1f", "  a b  ", "", "   ",
    "xxaxyx", "\U0001F600a\U0001F600", "　全角　", "\t\n a \r\n", " nbsp ",
]
REPL_NEW = ["y", "$", "$$5", "[$&]", "$`", "$'", "$1", "$<n>", "", "$0", "$$$", "\\1", "\U0001F600"]


class PyH:
    @staticmethod
    def b(x):
        return str(bool(x))

    @staticmethod
    def splitjoin(s, sep):
        return "|".join(s.split(sep))

    @staticmethod
    def rev(s):
        return s[::-1]

    @staticmethod
    def length(s):
        return str(len(s))


def cases():
    out = []
    for i, s in enumerate(TITLE_INPUTS):
        out.append((f"title{i}", s, lambda s, H: s.title()))
        out.append((f"cap{i}", s, lambda s, H: s.capitalize()))
        out.append((f"upper{i}", s, lambda s, H: s.upper()))
        out.append((f"lower{i}", s, lambda s, H: s.lower()))
        out.append((f"len{i}", s, lambda s, H: H.length(s)))
        out.append((f"rev{i}", s, lambda s, H: H.rev(s)))
    for i, s in enumerate(STRIP_INPUTS):
        out.append((f"strip{i}", s, lambda s, H: s.strip()))
        out.append((f"lstrip{i}", s, lambda s, H: s.lstrip()))
        out.append((f"rstrip{i}", s, lambda s, H: s.rstrip()))
        out.append((f"stripxy{i}", s, lambda s, H: s.strip("xy")))
        out.append((f"stripemoji{i}", s, lambda s, H: s.strip("\U0001F600")))
        out.append((f"stripempty{i}", s, lambda s, H: s.strip("")))
        out.append((f"lstripx{i}", s, lambda s, H: s.lstrip("x")))
        out.append((f"rstripx{i}", s, lambda s, H: s.rstrip("x")))
    for i, n in enumerate(REPL_NEW):
        out.append((f"repl{i}", "a {p} b {p} c", lambda s, H, n=n: s.replace("{p}", n)))
    out += [
        ("repl_emptysearch", "abc", lambda s, H: s.replace("", "-")),
        ("repl_emptysearch_dollar", "abc", lambda s, H: s.replace("", "$&")),
        ("repl_dollarsearch", "a$b$c", lambda s, H: s.replace("$", "$$")),
        ("repl_dot", "a.b.c", lambda s, H: s.replace(".", "$'")),
        ("repl_nomatch", "abc", lambda s, H: s.replace("z", "$&")),
        ("repl_chain", "a-b", lambda s, H: s.replace("-", "$&").replace("$", "$$").upper()),
        ("repl_emoji", "\U0001F600x\U0001F600", lambda s, H: s.replace("\U0001F600", "$`")),
        ("split_space", "a b  c", lambda s, H: H.splitjoin(s, " ")),
        ("split_comma", "a,b,,c", lambda s, H: H.splitjoin(s, ",")),
        ("contains_empty", "abc", lambda s, H: H.b("" in s) if isinstance(s, str) else H.b(s.contains(""))),
        ("startswith", "abc", lambda s, H: H.b(s.startswith("ab"))),
        ("endswith_empty", "abc", lambda s, H: H.b(s.endswith(""))),
        ("strip_title", "  \x1chello world\x85 ", lambda s, H: s.strip().title()),
        ("title_strip_replace", " ﬁsh $ ", lambda s, H: s.strip().title().replace("$", "$&")),
    ]
    return out
