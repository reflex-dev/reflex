"""Serve an exported Reflex frontend from <dir> on 127.0.0.1:<port> (file, path.html, path/index.html, else __spa-fallback.html).
Usage: python -I static_serve.py <dir> <port>"""
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()


class H(SimpleHTTPRequestHandler):
    def send_head(self):
        p = self.path.split("?", 1)[0].split("#", 1)[0]
        f = ROOT / p.lstrip("/")
        if not f.is_file():
            for cand in (Path(str(f).rstrip("/") + ".html"), f / "index.html", ROOT / "__spa-fallback.html"):
                if cand.is_file():
                    self.path = "/" + str(cand.relative_to(ROOT))
                    break
        return super().send_head()


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), partial(H, directory=str(ROOT))).serve_forever()
