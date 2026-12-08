"""Summarize an rb_drive.py result json (tabs per step, Redis key classes, console, bad requests)."""
import json, sys, collections
R = json.load(open(sys.argv[1]))
phases = sys.argv[2:] or None
def short(s):
    d = {k: (v[:8] if k == 'tok' and isinstance(v, str) else v) for k, v in s.items() if k not in ('ss_token', 'note', 'uploaded', 'dlen')}
    d['ss'] = {k.replace('reflex:ws://localhost:3740/_event:', 'new:'): v[:8] for k, v in s.get('ss_token', {}).items()}
    d['up'] = s.get('uploaded'); return d
def rsum(rs):
    c = collections.Counter()
    for r in rs:
        k = r['key']; kind = 'sockrec' if k.startswith('token_manager') else 'state'
        fmt = 'a2tok' if '.' in k.split('_')[0] and len(k.split('_')[0]) > 60 else ('uuid' if '-' in k[:36] else 'other')
        if kind == 'sockrec': fmt = 'a2tok' if '.' in k[28:] else 'uuid'
        c[(kind, fmt)] += 1
    return dict(c)
print('setup redis', rsum(R['setup']['redis']))
for ph in R['phases']:
    if phases and ph['label'] not in phases: continue
    print('=== ', ph['label'], 'switch', ph['switch_s'])
    for k in ('stale_5s', 'stale_30s', 'stale_after_inc', 'after_reload', 'after_interact'):
        print(k); [print('   ', short(s)) for s in ph[k]]
    print('click_err', ph.get('click_err'), 'upload_err', ph.get('upload_err'))
    print('redis_before_reload', rsum(ph['redis_before_reload'])); print('redis_end', rsum(ph['redis_end']))
    cons = [c for c in ph['console_A'] + ph['console_B'] if 'ERR_CONNECTION_REFUSED' not in c]
    print('console (minus conn refused):', len(ph['console_A'] + ph['console_B']) - len(cons), 'refused;'); [print('   ', c[:400]) for c in cons]
    print('bad', ph['bad_requests'], 'session_posts', ph['session_posts'], 'ws_opened', ph['ws_opened'])
