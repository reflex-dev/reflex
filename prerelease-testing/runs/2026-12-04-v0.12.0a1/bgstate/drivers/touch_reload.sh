#!/bin/bash
# Trigger a dev backend hot reload by appending a comment to the app module, then wait for the backend to answer again.
# env: APP=<app dir>
echo "# touch $(date +%s%N)" >> "$APP/bgapp/bgapp.py"
sleep 4
for i in $(seq 1 30); do curl -s --noproxy '*' -o /dev/null -w '%{http_code}' localhost:8300/ping | grep -q 200 && break; sleep 1; done
sleep 3
echo "reloaded"
