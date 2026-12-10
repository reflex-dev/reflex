import httpx, socket, json, time, os, subprocess
BE = "http://localhost:8971"
H = "reflex___state____state.upx___upx___s."
def session():
    r = httpx.post(BE + "/_reflex/session", json={}, headers={"Origin": BE})
    r.raise_for_status()
    ck = "; ".join(f"{k}={v}" for k, v in r.cookies.items())
    return r.json()["client_token"], ck
def hdrs(tok, ck, handler):
    return {"reflex-client-token": tok, "reflex-event-handler": H + handler, "cookie": ck, "Origin": BE}
def post(handler, files=None, data=None, tok_ck=None, **kw):
    tok, ck = tok_ck or session()
    r = httpx.post(BE + "/_upload", headers={**hdrs(tok, ck, handler), **kw.pop("headers", {})}, files=files, data=data, timeout=60, **kw)
    return r.status_code, r.text[:300]
def raw(handler, body_iter, boundary="XB", tok_ck=None, content_type=True, hold=0, extra=b""):
    """Send a chunked-transfer request over a raw socket; body_iter yields bytes. Returns (socket)"""
    tok, ck = tok_ck or session()
    s = socket.create_connection(("localhost", 8971))
    h = f"POST /_upload HTTP/1.1\r\nHost: localhost:8971\r\nOrigin: {BE}\r\nreflex-client-token: {tok}\r\nreflex-event-handler: {H}{handler}\r\nCookie: {ck}\r\nTransfer-Encoding: chunked\r\n"
    if content_type: h += f"Content-Type: multipart/form-data; boundary={boundary}\r\n"
    s.sendall(h.encode() + extra + b"\r\n")
    for b in body_iter:
        if b: s.sendall(b"%x\r\n" % len(b) + b + b"\r\n")
    return s
def end(s, timeout=20):
    s.sendall(b"0\r\n\r\n"); s.settimeout(timeout)
    try: return s.recv(65536).decode(errors="replace")[:400]
    except Exception as e: return f"recv: {e!r}"
def part(name, filename, data=b"", ctype="application/octet-stream", b="XB"):
    fn = f'; filename="{filename}"' if filename is not None else ""
    return f'--{b}\r\nContent-Disposition: form-data; name="{name}"{fn}\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n"
def pid():
    out = subprocess.check_output("ps -eo pid,ppid,cmd | grep 'backend-port 8971' | grep -v grep", shell=True).decode().split("\n")
    rows = [l.split()[:2] for l in out if l.strip()]
    pids = {r[0] for r in rows}
    return int([r[0] for r in rows if r[1] in pids][0])
def rss(p): 
    return int(open(f"/proc/{p}/status").read().split("VmRSS:")[1].split()[0]) // 1024
def nfd(p): return len(os.listdir(f"/proc/{p}/fd"))
