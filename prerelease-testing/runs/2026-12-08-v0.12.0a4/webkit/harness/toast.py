"""Screenshot the plain-HTTP LAN iframe right after its first upload fails: python3 toast.py <safari|firefox>."""
import sys, time
from drv import Browser
kind = sys.argv[1]
b = Browser(kind, "toast")
try:
    b.get("http://127.0.0.1:9400/embed12lan.html")
    for i in range(40):
        time.sleep(0.25)
        try:
            b.top(); b.frame(0); st = b.state(); b.top()
        except Exception:
            continue
        if st.get("toast"):
            break
    print(kind, st)
    print(b.shot("toast_I2"))
finally:
    b.quit()
