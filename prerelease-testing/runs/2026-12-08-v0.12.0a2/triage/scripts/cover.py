import json, re, subprocess, os
E=json.load(open("entries.json"))
roots=["/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1","/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2"]
texts={}
for root in roots:
    for dp,dn,fn in os.walk(root):
        for f in fn:
            if f.endswith((".md",".txt",".py",".sh",".json")):
                p=os.path.join(dp,f)
                try:
                    if os.path.getsize(p)<3_000_000: texts[p]=open(p,errors="ignore").read()
                except Exception: pass
rows=[]
for i,e in enumerate(E):
    hits=set()
    for pr in e["prs"]:
        pat=re.compile(r"#%s\b"%pr)
        for p,t in texts.items():
            if pat.search(t): hits.add(os.path.relpath(p,"/home/user/reflex-testing/prerelease-testing/runs"))
    e["hits"]=sorted(hits)
    rows.append(e)
json.dump(rows,open("coverage.json","w"),indent=1)
nohit=[e for e in rows if not e["hits"]]
print("entries",len(rows),"with no PR mention in run dirs:",len(nohit))
for e in nohit:
    print(f'- [{e["pkg"]} {e["ver"].split()[0]} {e["kind"]}] {",".join(e["prs"]) or "noPR"}: {e["text"][:170]}')
