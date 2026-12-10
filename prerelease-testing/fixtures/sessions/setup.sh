#!/usr/bin/env bash
# setup.sh : stage the sessions / proxy gate into $W ($SB/apps/sessions) for every label in $LABELS. Idempotent.
#   SB=<scratch> LABELS="new prev" bash setup.sh
# Venvs: $SB/envs/<label> must hold reflex + redis; with SPEC_<label> set (e.g. SPEC_new='reflex==0.13.0') a missing one is
# built from PyPI. Also builds $SB/envs/rr (aiohttp, for rr_proxy.py) and $SB/envs/driver (playwright) when missing, a
# self-signed cert, per-label copies of the apps, Redis on 8799, then the static exports and proxy configs of each label.
# Needs nginx (1.24 was used), caddy (2.6.2), redis-server, openssl, uv, Chromium at /opt/pw-browsers/chromium, and root
# (nginx and Caddy listen on 127.0.0.42:443 / 127.0.0.43:443).
set -u
FX=$(cd "$(dirname "$0")" && pwd)
: "${SB:?set SB to the scratch root}"; W=${W:-$SB/apps/sessions}; LABELS=${LABELS:-new}
mkdir -p $W/{certs,static,logs,out,nginx/logs,nginx/tmp,caddy/data,run}
cp -r $FX/lib.sh $FX/bin $FX/drivers $FX/app $FX/fixapp $FX/evil $FX/skew $W/
for l in $LABELS; do s=SPEC_$l
  [ -x $SB/envs/$l/bin/reflex ] || [ -z "${!s:-}" ] || { uv --no-config venv -q --python 3.12 $SB/envs/$l && uv --no-config pip install -q --python $SB/envs/$l/bin/python "${!s}" redis; }
  [ -x $SB/envs/$l/bin/reflex ] || { echo "no venv $SB/envs/$l (set SPEC_$l)"; exit 1; }
done
[ -x $SB/envs/rr/bin/python ] || { uv --no-config venv -q --python 3.12 $SB/envs/rr && uv --no-config pip install -q --python $SB/envs/rr/bin/python aiohttp; }
[ -x $SB/envs/driver/bin/python ] || { uv --no-config venv -q --python 3.12 $SB/envs/driver && uv --no-config pip install -q --python $SB/envs/driver/bin/python playwright httpx; }
source $W/lib.sh
echo hello > $W/hello.txt
[ -f $W/certs/cert.pem ] || (cd $W/certs && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 30 \
  -subj /CN=qa -addext "subjectAltName=IP:$IP,IP:$IP2,DNS:localhost,DNS:app.qa.test,DNS:api.qa.test" 2>/dev/null)
for v in $LABELS; do
  for d in sp be exp dev rep1 rep2; do [ -d $W/${d}_$v ] || cp -r $W/app $W/${d}_$v; done
  [ -d $W/fix_$v ] || cp -r $W/fixapp $W/fix_$v
  echo "label $v: venv ${VENV[$v]} ($(${VENV[$v]}/bin/python -I -c 'import reflex, importlib.metadata as m; print(m.version("reflex"))')), redis db ${RDB[$v]}, Caddyfile from ${GREF[$v]}"
done
redis-cli -p 8799 ping > /dev/null 2>&1 || redis-server --port 8799 --bind 127.0.0.1 --save '' --appendonly no --daemonize yes > /dev/null
git -C $REPO fetch -q --tags origin 2>/dev/null
for v in $LABELS; do bash $W/drivers/export.sh $v | grep -E "FAIL|done|^ok" | tr '\n' ' '; echo; bash $W/drivers/setup_px.sh $v | tail -1; done
