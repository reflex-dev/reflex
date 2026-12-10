"""Static host for an exported frontend: path, path.html, path/index.html, else 404.html (status 404)."""
import http.server, os, sys
ROOT, PORT = sys.argv[1], int(sys.argv[2])
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=ROOT, **k)
    def send_head(self):
        p = self.path.split("?")[0].split("#")[0].rstrip("/") or "/index"
        for c in (p, p + ".html", p + "/index.html"):
            f = os.path.join(ROOT, c.lstrip("/"))
            if os.path.isfile(f):
                self.path = c; return super().send_head()
        self.path = "/404.html"; f = super().send_head(); return f
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
