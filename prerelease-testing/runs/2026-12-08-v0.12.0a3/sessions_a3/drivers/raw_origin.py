"""Send POST /_reflex/session {"session_token": ...} with an arbitrary raw Origin header (bytes), print the status line.

usage: python raw_origin.py <host> <port> <probe-name>
probes: ansi | nel | cr | lf | crlf | long | quotes | utf8 | tab
"""

import socket
import sys

HOST, PORT, NAME = sys.argv[1], int(sys.argv[2]), sys.argv[3]
PROBES = {
    "ansi": b"http://evil.example\x1b[2J\x1b[31mFAKE-RED\x1b[0m",
    "nel": b"http://evil.example\x85Warning: injected after NEL",
    "cr": b"http://evil.example\rWarning: injected after CR",
    "lf": b"http://evil.example\nWarning: injected after LF",
    "crlf": b"http://evil.example\r\nX-Injected: 1",
    "long": b"http://" + b"a" * 300 + b".example",
    "quotes": b"http://a'b\"c\\d.example",
    "utf8": "http://evil.example Warning: injected after LSEP".encode(),
    "tab": b"http://evil.example\tWarning: tab",
}
body = b'{"session_token":"qa-garbage"}'
req = (
    b"POST /_reflex/session HTTP/1.1\r\nHost: " + f"{HOST}:{PORT}".encode()
    + b"\r\nContent-Type: application/json\r\nOrigin: " + PROBES[NAME]
    + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body
)
s = socket.create_connection((HOST, PORT), timeout=10)
s.sendall(req)
data = b""
try:
    while chunk := s.recv(65536):
        data += chunk
except OSError:
    pass
s.close()
head, _, rest = data.partition(b"\r\n\r\n")
print(NAME, repr(PROBES[NAME][:60]), "->", head.split(b"\r\n")[0].decode("latin-1") if head else "(no response)", rest[:120])
