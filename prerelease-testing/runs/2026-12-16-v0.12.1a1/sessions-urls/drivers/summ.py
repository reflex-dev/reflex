"""One line per button of a d_urls.py JSON. usage: summ.py f.json"""
import json, sys
for f in sys.argv[1:]:
    print("==", f.split("/")[-1])
    for k, v in json.load(open(f)).items():
        print(f"{k:19} bu={v.get('bu')} ev={[e[:100] for e in v['event']]} dl={[(x['url'], x.get('bytes', x.get('failure'))) for x in v['downloads']]} after={v.get('url_after')} up={[u[:60] for u in v['upload_resp']]} seen={v.get('seen', '')[:110]} con={[c[:120] for c in v['console']]} bad={v['bad']} {v.get('driver_error', '')[:120]}")
