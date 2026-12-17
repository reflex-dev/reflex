"""Dump the first websocket frames the app's client exchanges (to learn the handshake for raw probes)."""
from drv import *
with sync_playwright() as p:
    b = launch(p); pg = b.new_page(); rec = Rec(); rec.attach(pg)
    pg.goto(BASE + "/lock"); wait_hydrated(pg)
    for w in rec.ws[:14]:
        print(w)
    b.close()
