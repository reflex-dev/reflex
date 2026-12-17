"""Summarize what the OTLP receiver recorded.

usage: python -I summarize.py <rundir> [--spans-detail NAME_SUBSTR] [--logs-all]
"""

import collections
import json
import sys
from pathlib import Path

d = Path(sys.argv[1])
args = sys.argv[2:]
detail = args[args.index("--spans-detail") + 1] if "--spans-detail" in args else None


def lines(name):
    p = d / f"{name}.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def attrs(kvs):
    out = {}
    for kv in kvs or []:
        v = kv.get("value", {})
        out[kv["key"]] = next(iter(v.values()), None) if v else None
    return out


def hexid(v):
    """Protobuf payloads decode ids as base64; the browser's JSON sends hex."""
    import base64

    if v and len(v) in (12, 24) and not all(c in "0123456789abcdef" for c in v):
        return base64.b64decode(v).hex()
    return v


def svc(rs):
    return attrs(rs.get("resource", {}).get("attributes")).get("service.name")


print("== TRACES ==")
spans = collections.Counter()
details = []
for rec in lines("traces"):
    for rs in rec["body"].get("resourceSpans", []):
        s = svc(rs)
        for ss in rs.get("scopeSpans", []):
            scope = ss.get("scope", {}).get("name")
            for sp in ss.get("spans", []):
                st = sp.get("status", {}).get("code", "UNSET")
                spans[(s, scope, sp["name"], sp.get("kind"), st)] += 1
                if detail and detail in sp["name"]:
                    details.append(
                        {
                            "svc": s,
                            "name": sp["name"],
                            "kind": sp.get("kind"),
                            "status": sp.get("status"),
                            "attrs": attrs(sp.get("attributes")),
                            "events": [
                                {"name": e["name"], "attrs": attrs(e.get("attributes"))}
                                for e in sp.get("events", [])
                            ],
                            "links": len(sp.get("links", [])),
                            "parent": bool(sp.get("parentSpanId")),
                            "traceId": hexid(sp.get("traceId")),
                            "spanId": hexid(sp.get("spanId")),
                            "parentSpanId": hexid(sp.get("parentSpanId")),
                        }
                    )
for k, v in sorted(spans.items(), key=str):
    print(v, k)
for x in details:
    print(json.dumps(x)[:1500])

print("== METRICS ==")
ms = collections.Counter()
for rec in lines("metrics"):
    for rm in rec["body"].get("resourceMetrics", []):
        s = svc(rm)
        for sm in rm.get("scopeMetrics", []):
            for m in sm.get("metrics", []):
                ms[(s, sm.get("scope", {}).get("name"), m["name"])] += 1
for k, v in sorted(ms.items(), key=str):
    print(v, k)

print("== LOGS ==")
for rec in lines("logs"):
    for rl in rec["body"].get("resourceLogs", []):
        s = svc(rl)
        for sl in rl.get("scopeLogs", []):
            scope = sl.get("scope", {}).get("name")
            for lr in sl.get("logRecords", []):
                a = attrs(lr.get("attributes"))
                body = lr.get("body", {})
                body = next(iter(body.values()), None) if body else None
                print(
                    f"{rec['t']:.2f}",
                    s,
                    scope,
                    lr.get("severityText"),
                    lr.get("eventName"),
                    "trace" if lr.get("traceId") else "-",
                    repr(body)[:160],
                    {k: v for k, v in a.items() if not k.startswith("code.")}
                    if "--logs-all" in args
                    else "",
                )
