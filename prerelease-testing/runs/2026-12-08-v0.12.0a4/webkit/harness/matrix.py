"""Run the session matrix in one browser: python3 matrix.py <safari|firefox> <group,...> [only-ids]."""

import json
import sys
import time

from drv import S, Browser, log_slice, mark, summarize

L = "192.168.1.244"
TESTS = [
    # id, group, app, url, framed
    ("P1", "http", "sqa_dev", "http://localhost:3311/?auto=2", False),
    ("P2", "http", "sqa_dev", "http://127.0.0.1:3311/?auto=2", False),
    ("P3", "http", "sqa_dev", f"http://{L}:3311/?auto=2", False),
    ("P4", "http", "sqa_prod", "http://localhost:8312/?auto=2", False),
    ("P5", "http", "sqa_prod", "http://127.0.0.1:8312/?auto=2", False),
    ("P6", "http", "sqa_prod", f"http://{L}:8312/?auto=2", False),
    ("P7", "http", "sqa_old", "http://localhost:8313/?auto=2", False),
    ("P8", "http", "sqa_old", f"http://{L}:8313/?auto=2", False),
    ("I1", "iframe", "sqa_prod", "http://127.0.0.1:9400/embed12.html", True),
    ("I2", "iframe", "sqa_prod", "http://127.0.0.1:9400/embed12lan.html", True),
    ("I3", "iframe", "sqa_old", "http://127.0.0.1:9400/embed11.html", True),
    ("I4", "iframe", "sqa_old", "http://127.0.0.1:9400/embed11lan.html", True),
    ("H1", "https", "sqa_tls12", "https://localhost/?auto=2", False),
    ("H2", "https", "sqa_tls12", "https://127.0.0.1:9443/x12.html", True),
    ("H3", "https", "sqa_tls12", "https://localhost:9443/s12.html", True),
    ("X1", "xfh", "sqa_xfh", f"https://{L}/?auto=2", False),
    ("X2", "xfh", "sqa_xfh", "https://127.0.0.1:9443/xxfh.html", True),
    ("X3", "xfh", "sqa_xfh", f"https://{L}:9443/sxfh.html", True),
    ("N1", "noapi", "sqa_tlsna", "https://127.0.0.1/?auto=2", False),
    ("N2", "noapi", "sqa_tlsna", "https://localhost:9443/xna.html", True),
    ("N3", "noapi", "sqa_tlsna", "https://127.0.0.1:9443/sna.html", True),
    ("C1", "noapi", "sqa_cmp", "https://qa-mac.local/?auto=2", False),
    ("C2", "noapi", "sqa_cmp", "https://127.0.0.1:9443/xcmp.html", True),
    ("C3", "noapi", "sqa_cmp", "https://qa-mac.local:9443/scmp.html", True),
]


def run(kind, groups, only=None, suffix=""):
    out = []
    for tid, group, app, url, framed in TESTS:
        if group not in groups or (only and tid not in only):
            continue
        b = Browser(kind, f"{tid}{suffix}")
        tag = f"{kind} {tid}{suffix}"
        if not framed:
            url += f"&beacon={kind[:2]}-{tid}"
        mark(app, f"{tag} START")
        t0 = time.time()
        try:
            b.get(url)
            st = b.wait_done(framed=framed, timeout=75)
            shot = b.shot(f"{tid}{suffix}")
            ck = b.cookies()
        finally:
            b.quit()
        time.sleep(1)
        mark(app, f"{tag} END")
        srv = summarize(log_slice(app, f"{tag} START", f"{tag} END"))
        ok = st.get("count") == "3" and st.get("uploads") == "3" and not st.get("toast")
        res = {"id": tid + suffix, "browser": kind, "app": app, "url": url, "pass": ok, "page": st, "cookies": ck, "server": srv, "secs": round(time.time() - t0)}
        out.append(res)
        print(json.dumps(res), flush=True)
    return out


if __name__ == "__main__":
    kind, groups = sys.argv[1], sys.argv[2].split(",")
    only = sys.argv[3].split(",") if len(sys.argv) > 3 and sys.argv[3] else None
    suffix = sys.argv[4] if len(sys.argv) > 4 else ""
    res = run(kind, groups, only, suffix)
    with open(f"{S}/results_{kind}_{'_'.join(groups)}{suffix}.jsonl", "a") as f:
        for r in res:
            f.write(json.dumps(r) + "\n")
