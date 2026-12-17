"""Dump the frames of one n_relay click (EventCallback round trip)."""
from drv import *
with sync_playwright() as p:
    b = launch(p); pg = b.new_page(); rec = Rec(); rec.attach(pg)
    pg.goto(BASE + "/click"); wait_hydrated(pg)
    n = len(rec.ws); pg.click("#n_relay"); pg.wait_for_timeout(1200)
    for w in rec.ws[n:]:
        print(w[1], w[2], w[3][:1500] if len(w) > 3 else "")
    b.close()
