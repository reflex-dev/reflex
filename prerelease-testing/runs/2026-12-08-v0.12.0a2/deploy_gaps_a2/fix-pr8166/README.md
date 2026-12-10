# PR #8166 verification (session reconnect loop across replicas with different keys)
Setup: reflex checkout at the PR commit (backends: `reflex run --env prod --backend-only`, GRANIAN_WORKERS=1, one Redis),
rep1 KEYA on :8462, rep2 KEYB on :8463, `drivers/rr_proxy.py` on :3460 serving `reflex export --frontend-only`
built from main's state.js (before) or the PR's (after). Driver: `drivers/d_storm.py http://localhost:3460/ 8 --reloads K`.
- before (main frontend), --reloads 1: session_posts 712, ws_opened 788, after_inc 0, console empty. Whole proxy log: 877 POSTs / 878 WS opens.
- after (PR frontend), --reloads 1/2/3: session_posts 2, ws_opened 1, after_inc 1, one console error each (`after-*.json`). Whole proxy log: 18 POSTs / 15 WS opens.
- `d6_flap.py ... 8 3` after: reloads reset (expected with different keys), no lost clicks (`after-flap.txt`).
- `restart.sh <ring1> <ring2>` states, d6_flap 6 rounds + 3 fresh contexts: old one-step state B,A + A -> resets, ~2 POSTs per load;
  new three-step mid-rollout states A,B + A, B,A + A,B, B + B,A -> 0 problems each.
