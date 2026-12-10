import ntpath, random, itertools, sys
from pathlib import PureWindowsPath, PurePosixPath
from reflex_components_core.core._upload import _sanitize_upload_filename as s, _WINDOWS_RESERVED_NAMES as R

atoms = ["..", ".", "/", "\\", ":", "C:", "c", "CON", "NUL", "nul.txt", " ", ". ", ".. ", "a", "b.txt", "\x00", "\x1f", "?", "*", "//", "\\\\?\\", "\\\\.\\", "GLOBALROOT", "$DATA", "::", "~", "COM1", "LPT\xb9", "aux ", " aux", "con.", "..:", ":..", "%2e", "．．", "／", "＼", "\u2215", "\u2216", "\u202e", "\ufeff", "x"*300, "conin$", "CON\xa0", "NUL\t", "COM10", "\u00a0", "\u3000"]
bad = []
base = "C:\\app\\uploaded_files"
def check(raw):
    o = s(raw)
    w = PureWindowsPath(o); 
    probs = []
    if w.drive or w.root or w.is_absolute(): probs.append("anchor")
    if ".." in w.parts or "." in o.split("/"): probs.append("dots")
    j = ntpath.normpath(ntpath.join(base, o))
    if not (j == base or j.startswith(base + "\\")): probs.append("escape:" + j)
    if any(PureWindowsPath(x).is_reserved() for x in o.split("/")): probs.append("reserved")
    if ":" in o or any(ord(c) < 32 for c in o): probs.append("chars")
    pj = PurePosixPath("/app/up") / o
    import posixpath
    if not posixpath.normpath(str(pj)).startswith("/app/up/"): probs.append("posix-escape")
    for seg in o.split("/"):
        if seg == "" : probs.append("emptyseg")
        # trailing dot/space segments resolve differently on win32
        if seg.rstrip(". ") != seg: probs.append("trail")
        if seg.strip() != seg: probs.append("lead/trail-space")
    if probs: bad.append((raw, o, probs))
random.seed(1)
for n in range(1,4):
    for combo in itertools.product(atoms, repeat=n):
        if n==3 and random.random()>0.5: continue
        check("".join(combo))
for _ in range(300000):
    check("".join(random.choice(atoms) for _ in range(random.randint(1,8))))
from collections import Counter
c = Counter(p.split(":")[0] for _,_,ps in bad for p in ps)
print(c)
seen=set()
for raw,o,ps in bad:
    k = tuple(sorted(p.split(":")[0] for p in ps))
    if k in seen or len(raw)>80: continue
    seen.add(k); print(repr(raw), "->", repr(o), ps)
