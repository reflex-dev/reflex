"""Case tables shared by the app (rendered in the browser) and the driver (Python reference)."""

# (x, y) for x % y
MOD_INT = [(-7, 3), (7, -3), (-7, -3), (7, 3), (0, -3), (6, -3), (-1, 1000000000)]
MOD_FLOAT = [(-7.5, 2.0), (7.5, -2.0), (-0.5, 0.25), (5.25, -1.5), (-7.0, 3.0)]
# (a, b) list pairs compared with < <= > >=
LIST_INT = [
    ([1, 10, 0], [1, 9, 0]),
    ([1, 2], [1, 2, 0]),
    ([1, 2, 3], [1, 2]),
    ([], [0]),
    ([2], [10]),
    ([-1], [-10]),
    ([1, 2], [1, 2]),
]
LIST_NESTED = [
    ([[1, 2], [3]], [[1, 3]]),
    ([[1, 10]], [[1, 9]]),
    ([[1], [2, 3]], [[1], [2]]),
]
LIST_STR = [
    (["a", "B"], ["a", "b"]),
    (["b"], ["a", "z"]),
    (["10"], ["9"]),
]
# strings for title() / capitalize()
STRS = [
    "jean-luc",
    "ǆemal",  # dz digraph: title-case is U+01C5
    "o'neil's dog",
    "1st place",
    "hello WORLD",
    "",
    "ΣΑΣ",  # SIGMA ALPHA SIGMA -> final sigma on lower
    "ßa x",  # sharp s
    "élan vital",
    "x-ray_tube 2nd",
    "  lead space",
]
OPT_VALUES = [None, "  Hello World  ", ""]
