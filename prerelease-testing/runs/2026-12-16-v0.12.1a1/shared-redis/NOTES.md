# shared-redis — #8224 #8138 #8105 #8085; re-verify STATE-48, EVT-04, SESS-05 (0.12.1a1, 2026-12-16)

Work dir: `$SB/apps/shared-redis/`. Ports 3180-3199 / 8180-8199 (fixture Redis 8199, app Redis 8198).
Venvs: `$SB/envs/new` (0.12.1a1), `$SB/envs/prev` (0.12.0), `$SB/envs/driver` (playwright).

## 1. #8224 linked SharedState substates — browser, 3 contexts

App: `sharedapp/` (Room = rx.SharedState with list/backend var/computed vars, RoomSub = substate with
note/counter/computed var, Priv = private rx.State with async computed vars reading RoomSub/Room; forms drive
every handler: link, unlink, set_title, set_backend, add_item, yield_then (different vars before/after yield),
mod_then_unlink, unlink_then_mod, bg_add (background task), set_note, inc, set_secret, set_note_via_priv).
Driver: `drive_shared.py <url> <outdir> <label>` — clients A, B (linked to a room), C (private, later links a
second room). Every client records all ws frames; at the end every received frame is grepped for the other clients'
private markers (`X-PRIVTITLE`, `X-PRIVNOTE`, `X-SECRET`, `X-PRIVBACKEND`, `X-PRIVITEM`, `X-AFTER-UNLINK`) and for
the backend var name. 113 checks.

Rerun (dev, disk manager):
```
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $W/sharedapp $W/logs/dev-new-disk.log http://localhost:3180/ 400 -- run --frontend-port 3180 --backend-port 8180 --loglevel debug
$SB/envs/driver/bin/python drive_shared.py http://localhost:3180/ out/dev-new-disk dev-new-disk
```
(prev: copy of the app in `sharedapp-prev/`, `EXPECT_VENV=prev`, `$SB/envs/prev`.)

| run | result |
|---|---|
| new, dev, disk | **113/113**, 0 leaks, 0 frames to B for an event of A that changes no shared var |
| prev 0.12.0, dev, disk | 81/113: link does not show the room's substate, substate edits do not sync, pre-yield change lost, A's write after `_unlink()` lands in the ROOM and reaches B (`A-AFTER-UNLINK` in 4 of B's frames = privacy leak on 0.12.0), switch R1->R2 leaves substate private, 1 idle fan-out frame |

Note: other linked clients receive the shared changes of an event when the event ends (both versions), not at each
`yield`; the driver's first version expected the intermediate value on B. Not a finding.
