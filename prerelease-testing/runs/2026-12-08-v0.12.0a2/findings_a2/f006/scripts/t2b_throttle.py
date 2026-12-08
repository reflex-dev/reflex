"""Throttled-out calls share the stream of the last dispatch while it is open (#7761)."""

import sys
import time

from qa_lib import Session, dump

s = Session(sys.argv[1])
p = s.open("/")
p.wait_for_function("!!(window.__trig && window.__trig.on_throttle)")
time.sleep(1.0)
dump(p.evaluate("""
async () => {
  const rs = [];
  for (let i = 0; i < 4; i++) rs.push(window.__trig.on_throttle(['fr', 'ger', 'ja', 'fi'][i]));
  const vals = await Promise.all(rs.map((r) => Promise.resolve(r)));
  await new Promise((r) => setTimeout(r, 100));
  const late = window.__trig.on_throttle('fi');  // window still open, last dispatch settled
  const lateVal = await late;
  await new Promise((r) => setTimeout(r, 600));
  const after = await window.__trig.on_throttle('ja');  // window closed: goes through
  return {same_0_1: rs[0] === rs[1], same_0_3: rs[0] === rs[3], vals: vals.map((v) => JSON.stringify(v)), late_settled_value: JSON.stringify(lateVal), after_window: JSON.stringify(after)};
}
"""))
s.close()
