"""Find duplicate-token decisions in a filtered `redis-cli monitor` log and time them against the old record's DEL.

usage: python race_from_monitor.py <monitor.txt>
A connect that EXISTS-checks token T and then SETs a different token on the same redis connection took the
duplicate-tab branch. Prints, per connect: when the old owner's DEL of T happened relative to that EXISTS.
"""

import re
import sys

LINE = re.compile(r'^(\d+\.\d+) \[\d+ ([\d.:]+)\] "(\w+)" "token_manager_socket_record_([0-9a-f.-]+)"')
ops = []
for raw in open(sys.argv[1], errors="replace"):
    m = LINE.match(raw)
    if m:
        ops.append((float(m[1]), m[2], m[3], m[4]))
for i, (t, conn, cmd, tok) in enumerate(ops):
    if cmd != "EXISTS":
        continue
    nxt = next((o for o in ops[i + 1:] if o[1] == conn and o[2] == "SET"), None)
    prev_del = [o for o in ops[:i] if o[2] == "DEL" and o[3] == tok and t - o[0] < 5]
    later_del = next((o for o in ops[i + 1:] if o[2] == "DEL" and o[3] == tok and o[1] != conn), None)
    dup = nxt is not None and nxt[3] != tok
    if dup:
        d = f"old owner DEL {later_del[0] - t:+.3f}s after the EXISTS (conn {later_del[1]})" if later_del else "no DEL"
        print(f"{t:.3f} conn {conn}: DUPLICATE -> new token {nxt[3][:12]} for {tok[:12]}; {d}")
    else:
        d = f"previous DEL {t - prev_del[-1][0]:.3f}s before (conn {prev_del[-1][1]})" if prev_del else "first connect"
        print(f"{t:.3f} conn {conn}: kept {tok[:12]}; {d}")
