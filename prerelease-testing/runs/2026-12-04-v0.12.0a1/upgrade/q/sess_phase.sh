# phase script for drive_sess.py. Env: MODE=redis|disk, A=<appdir>, P=<port>, LOGP=<log prefix>
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; U=$SB/apps/upgrade/up
envs() { if [ "$MODE" = redis ]; then echo "REFLEX_REDIS_URL=redis://localhost:8519 GRANIAN_WORKERS=2"; else echo "REFLEX_STATE_MANAGER_MODE=disk"; fi; }
case $1 in
  start_base) env $(envs) REFLEX_API_URL=http://localhost:$P $U/bin/run_app.sh $A $SB/envs/prev $P $P ${LOGP}-base.server.log --env prod ;;
  stop_base|stop_up) $U/bin/stop_app.sh $A $P ;;
  start_up) env $(envs) REFLEX_API_URL=http://localhost:$P $U/bin/run_app.sh $A $SB/envs/new $P $P ${LOGP}-up.server.log --env prod ;;
esac
