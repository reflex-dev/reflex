"""Stand-in for /usr/bin/time -v (absent here): wall time, user/sys CPU and peak RSS of the child tree.

usage: python3 -I timev.py <out.txt> -- <cmd...>   (stdout/stderr of cmd are inherited; exit code is passed through)
ru_maxrss of RUSAGE_CHILDREN = the largest peak RSS of any waited-for descendant (the CLI python process for compile).
"""
import resource
import subprocess
import sys
import time

out = sys.argv[1]
cmd = sys.argv[sys.argv.index("--") + 1 :]
t0 = time.monotonic()
rc = subprocess.call(cmd)
wall = time.monotonic() - t0
ru = resource.getrusage(resource.RUSAGE_CHILDREN)
with open(out, "w") as f:
    f.write(f"cmd: {' '.join(cmd)}\nexit: {rc}\nwall_s: {wall:.2f}\nuser_s: {ru.ru_utime:.2f}\nsys_s: {ru.ru_stime:.2f}\nmaxrss_MB: {ru.ru_maxrss / 1024:.1f}\n")
sys.exit(rc)
