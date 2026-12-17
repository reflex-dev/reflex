import re, sys
p = sys.argv[1]
s = open(p).read()
s = re.sub(r'cmd = Path\(f"/proc/\{pid\}/cmdline"\)\.read_bytes\(\)\.replace\(b"\\0", b" "\)\.decode\(\)',
           'cmd = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout.strip()  # macOS: no /proc', s)
s = re.sub(r'ppid = Path\(f"/proc/\{i\[\'pid\'\]\}/stat"\)\.read_text\(\)\.split\(\)\[3\]',
           'ppid = subprocess.run(["ps", "-o", "ppid=", "-p", i["pid"]], capture_output=True, text=True).stdout.strip()', s)
s = re.sub(r'pcmd = Path\(f"/proc/\{ppid\}/cmdline"\)\.read_bytes\(\)\.replace\(b"\\0", b" "\)\.decode\(\)',
           'pcmd = subprocess.run(["ps", "-o", "command=", "-p", ppid], capture_output=True, text=True).stdout.strip()', s)
open(p, "w").write(s)
print(p, s.count("/proc/"))
