#!/usr/bin/env bash
# pg.sh start|stop : the Postgres reflex-workflow needs, on 127.0.0.1:$QA_PG_PORT (8847), user qa, database qa (trust
# auth, dummy local credentials). With docker running it uses postgres:17-alpine; otherwise a local initdb / postgres
# (data in $W/pgdata; the socket directory is disabled because a scratch path is too long for a Unix socket).
set -u; . "$(dirname "$0")/lib.sh"
case ${1:?start|stop} in
start)
  if docker info > /dev/null 2>&1; then
    docker run -d --name qa-otel-pg -e POSTGRES_PASSWORD=qa -e POSTGRES_USER=qa -e POSTGRES_DB=qa -p 127.0.0.1:$QA_PG_PORT:5432 postgres:17-alpine
  else
    mkdir -p $W; [ -d $W/pgdata ] || initdb -U qa --auth=trust -D $W/pgdata > $W/pg-init.log
    "${PY3:-python3}" -c 'import os,sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' postgres -D $W/pgdata -p $QA_PG_PORT -k '' -h 127.0.0.1 > $W/pg.log 2>&1 < /dev/null &
    echo $! > $W/pg.pid
    for i in $(seq 1 30); do pg_isready -h 127.0.0.1 -p $QA_PG_PORT > /dev/null 2>&1 && break; sleep 0.5; done
    createdb -h 127.0.0.1 -p $QA_PG_PORT -U qa qa 2> /dev/null || true
  fi
  pg_isready -h 127.0.0.1 -p $QA_PG_PORT 2>/dev/null || echo "check: nothing answers on $QA_PG_PORT yet (docker may still be starting)";;
stop)
  docker rm -f qa-otel-pg > /dev/null 2>&1
  [ -s $W/pg.pid ] && kill -TERM -- -$(cat $W/pg.pid) 2>/dev/null; rm -f $W/pg.pid; echo stopped;;
esac
