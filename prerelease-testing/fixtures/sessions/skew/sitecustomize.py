import os, time
_offset = float(os.environ.get("QA_SKEW") or 0)
if _offset:
    _real = time.time
    time.time = lambda: _real() + _offset
