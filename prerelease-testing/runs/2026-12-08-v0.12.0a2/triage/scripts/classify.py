import json
E=json.load(open('coverage.json'))
CLS = {
 'T': {'7865','7930','7979','8091','7923','8128','8163','7936','7700','7893','7942','7966','7967'},
 'W': {'7895','7962'},
 'I': {'7853'},
 'D': {'8038','8080'},
 'WF': {'8099','8111','8112','8113','8114','8116','8118','8119','8149','8107'},
}
def cls(e):
    if e['hits']: return 'C'
    for k,v in CLS.items():
        if set(e['prs']) & v: return k
    if e['kind'].startswith('Perf'): return 'P'
    return 'R'
for e in E: e['cls']=cls(e)
json.dump(E,open('coverage.json','w'),indent=1)
from collections import Counter
print(Counter(e['cls'] for e in E))
sweep=[e for e in E if e['cls'] in ('R','P')]
with open('sweep_entries.md','w') as f:
    for e in sweep:
        f.write(f"- [{e['pkg']} {e['kind']}] #{', #'.join(e['prs'])}: {e['text'].split(' ([#')[0]}\n")
print(len(sweep))
