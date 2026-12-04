"""browser_call_timeout from rxconfig (QA_BCT=3 env read by rxconfig.py): default-timeout call must fail at 3 s."""

import sys

from qa_lib import Session

s = Session(sys.argv[1])
s.open("/")
n = s.b_count()
s.b("await_script", {"code": "new Promise(() => {})", "t": "default"})
print("bct_default:", s.b_result(n, timeout=20))
s.close()
