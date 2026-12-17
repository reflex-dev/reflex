#!/usr/bin/env bash
# usage: init_race.sh <venv> <appdir> <runpgid> <tries> <tag>
# Hammers the dev frontend with requests (makes vite print) while running `reflex init` repeatedly.
V=$1; A=$2; PG=$3; N=$4; TAG=$5
( while kill -0 $PG 2>/dev/null; do curl -s -o /dev/null --max-time 2 --noproxy '*' localhost:3340/ ; curl -s -o /dev/null --max-time 2 --noproxy '*' localhost:3340/long1; done ) &
HP=$!
for i in $(seq 1 $N); do
  (cd $A && REFLEX_TELEMETRY_ENABLED=false timeout 300 $V/bin/reflex init > /dev/null 2>&1 < /dev/null); echo "$TAG init#$i rc=$?"
  kill -0 $PG 2>/dev/null || { echo "$TAG RUN DIED after init#$i"; break; }
done
kill $HP 2>/dev/null; wait $HP 2>/dev/null
kill -0 $PG 2>/dev/null && echo "$TAG run alive"
