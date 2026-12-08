import re, subprocess, sys, json
REPO="/home/user/reflex"
pkgs = {"reflex":"CHANGELOG.md"}
out = subprocess.run(["git","-C",REPO,"ls-tree","--name-only","v0.12.0a2","packages/"],capture_output=True,text=True).stdout.split()
for p in out:
    pkgs[p.split("/")[-1]] = f"{p}/CHANGELOG.md"
prev_heads = {}
entries=[]
for name, path in pkgs.items():
    r = subprocess.run(["git","-C",REPO,"show",f"v0.12.0a2:{path}"],capture_output=True,text=True)
    if r.returncode: continue
    lines = r.stdout.splitlines()
    heads = [i for i,l in enumerate(lines) if l.startswith("## ")]
    if not heads: continue
    # take entries whose heading date is 2026-12-04 or later (this train)
    sect=None
    for i,l in enumerate(lines):
        if l.startswith("## "):
            m = re.search(r"\((\d{4}-\d{2}-\d{2})\)", l)
            sect = l[3:] if (m and m.group(1) >= "2026-12-04") else None
            if sect is None and i>heads[0]: break
            continue
        if sect is None: continue
        if l.startswith("### "): kind=l[4:]; continue
        if l.startswith("- "):
            prs = re.findall(r"/(?:issues|pull)/(\d+)\)", l)
            entries.append({"pkg":name,"ver":sect,"kind":kind,"prs":prs,"text":l[2:]})
        elif entries and l.startswith("  ") and entries[-1]["pkg"]==name:
            entries[-1]["text"] += " " + l.strip()
            entries[-1]["prs"] += re.findall(r"/(?:issues|pull)/(\d+)\)", l)
json.dump(entries, open("entries.json","w"), indent=1)
from collections import Counter
print(len(entries), Counter(e["pkg"] for e in entries))
