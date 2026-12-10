from lib import *
import sys, httpx
p = pid(); print("pid", p, "rss", rss(p), "fds", nfd(p), "nofile", [l for l in open(f"/proc/{p}/limits") if "open files" in l][0].split()[3:5])
which = sys.argv[1]
if which == "disc":
    # T2: disconnect mid chunked upload
    s = raw("slow_chunks", [part("files", "big.bin", b"x" * 65536)[:-2]] + [b"y" * 65536] * 20)
    time.sleep(1); s.close(); print("closed socket mid-body"); time.sleep(4)
    s = raw("doc_chunks", [part("files", "big.bin", b"x" * 65536)[:-2]] + [b"y" * 65536] * 20)
    time.sleep(1); s.close(); print("closed socket mid-body (doc)"); time.sleep(4)
if which == "fds":
    N = int(sys.argv[2])
    def gen():
        for i in range(N):
            yield part("files", f"f{i}.txt", b"")
    t = time.time(); s = raw("doc_chunks", gen()); print("sent", N, "parts in", round(time.time() - t, 2), "s, bytes ~", N * 110)
    time.sleep(3); print("fds now", nfd(p))
    # other users while the upload is held open
    for i in range(3):
        try:
            r = httpx.post(BE + "/_reflex/session", json={}, headers={"Origin": BE}, timeout=10); print("session", r.status_code)
            print("other user's buffered upload:", post("buf", files=[("files", ("a.txt", b"z" * 2_000_000))]))
        except Exception as e: print("other user:", repr(e)[:200])
    s.close(); time.sleep(2); print("closed; handler log follows") #[:120].replace("\r\n", " | ")); time.sleep(2); print("fds after", nfd(p))
if which == "hdr":
    MB = int(sys.argv[2])
    def gen():
        yield b'--XB\r\nContent-Disposition: form-data; name="files"; filename="a.txt"\r\nX-Pad: '
        for i in range(MB): yield b"a" * (1 << 20)
    r0 = rss(p); s = raw("slow_chunks", gen()); time.sleep(3); print("rss before", r0, "after", MB, "MB header:", rss(p)); s.close(); time.sleep(3); print("rss after close", rss(p))
if which == "field":
    MB = int(sys.argv[2])
    def gen():
        yield b'--XB\r\nContent-Disposition: form-data; name="junk"\r\n\r\n'
        for i in range(MB): yield b"a" * (1 << 20)
    r0 = rss(p); s = raw(sys.argv[3], gen()); time.sleep(3); print("rss before", r0, "after", MB, "MB field:", rss(p)); print(end(s)[:100]); time.sleep(2); print("rss after", rss(p))
