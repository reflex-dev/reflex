import sys, json
d = json.load(open(sys.argv[1]))
for k, v in d.items():
    print("==", k)
    for kk, vv in v.items():
        print("  ", kk, json.dumps(vv, ensure_ascii=False)[:900])
