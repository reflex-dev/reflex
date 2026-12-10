import sys, socket, time, httpx, uuid
port = int(sys.argv[1]); new = sys.argv[2] == "new"
BE = f"http://localhost:{port}"; H = "reflex___state____state.upx___upx___s."
if new:
    r = httpx.post(BE + "/_reflex/session", json={}, headers={"Origin": BE}); tok = r.json()["client_token"]; ck = "; ".join(f"{k}={v}" for k, v in r.cookies.items())
else:
    tok, ck = str(uuid.uuid4()), "x=y"
def part(name, filename, data=b""):
    return f'--XB\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n"
body = part("files", "a.bin", b"z" * 1000) + b"--XB--\r\n"
def req(handler):
    s = socket.create_connection(("localhost", port))
    s.sendall(f"POST /_upload HTTP/1.1\r\nHost: localhost:{port}\r\nOrigin: {BE}\r\nreflex-client-token: {tok}\r\nreflex-event-handler: {H}{handler}\r\nCookie: {ck}\r\nContent-Type: multipart/form-data; boundary=XB\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
    return s
s = req("slow_buf"); time.sleep(1); s.close(); print("slow_buf sent; socket closed after 1s"); time.sleep(4)
s = req("peek"); s.settimeout(5); print("peek ->", s.recv(100)[:15])
