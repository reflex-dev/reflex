from lib import *
import sys
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8971
for size in (100, 3_000_000):
    body = part("files", "a.bin", b"z" * size) + b"--XB--\r\n"
    s = raw("slow_buf", [body]); s.sendall(b"0\r\n\r\n"); time.sleep(1); s.close(); print("sent", size, "and closed after 1s (handler sleeps 3s)")
    time.sleep(4)
