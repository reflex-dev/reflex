"""Normalize an exported frontend tree for comparison: strip vite content hashes from file names and from references.

usage: python3 -I norm_tree.py <tree_a> <tree_b>   -> prints files that differ after normalization (gz skipped).
"""
import pathlib
import re
import sys

H = re.compile(rb"-[A-Za-z0-9_-]{8}(\.(?:js|css))")


def load(root):
    root = pathlib.Path(root)
    out = {}
    for p in root.rglob("*"):
        if p.is_file() and p.suffix != ".gz":
            name = H.sub(rb"-HASH\1", str(p.relative_to(root)).encode()).decode()
            out[name] = H.sub(rb"-HASH\1", p.read_bytes())
    return out


a, b = load(sys.argv[1]), load(sys.argv[2])
print("files", len(a), len(b))
print("only in a", sorted(set(a) - set(b))[:10])
print("only in b", sorted(set(b) - set(a))[:10])
diff = sorted(k for k in set(a) & set(b) if a[k] != b[k])
print("differ after normalization", len(diff), diff[:20])
