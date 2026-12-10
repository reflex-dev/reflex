import json, sys
for line in open(sys.argv[1]):
    if line.startswith('{'):
        d = json.loads(line); print('\n###', d['scenario'], 't', d['t']); print(' before', d['before']); print(' after ', d['after']); print(' token_changed', d['token_changed'])
        for k, v in d['result'].items(): print('  ', k, v)
        for k, v in d['traffic'].items(): print('   traffic', k, v['posts'], 'ws', v['ws'], sorted(set(c[:110] for c in v['console'] if 'Disconnect' not in c)))
    elif not line.startswith((' ', 'TOTALS', '}', '"')): print(line.strip()[:300])
