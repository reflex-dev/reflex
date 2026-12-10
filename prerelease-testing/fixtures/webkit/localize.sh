#!/usr/bin/env bash
# localize.sh S LAN MACHOST : copy harness/ into the Mac scratch dir S (absolute path) and fill in its placeholders:
#   @S@ -> S, @LAN@ -> the Mac's LAN address (ipconfig getifaddr en0), @MACHOST@ -> its Bonjour name (scutil --get LocalHostName).local
# Then create $S/new/.venv (release under test) and $S/prev/.venv (previous final), $S/secret.txt, the apps and the
# directories up.sh expects (see README.md).
set -eu
S=$1; LAN=$2; MACHOST=$3
FX=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$S"/{apps,logs,redis,caddy}
cp -R "$FX"/harness/. "$S"/
grep -rl '@S@\|@LAN@\|@MACHOST@' "$S" --include='*.py' --include='*.sh' --include='*.html' --include=Caddyfile | while read -r f; do
  sed -i.bak -e "s#@S@#$S#g" -e "s#@LAN@#$LAN#g" -e "s#@MACHOST@#$MACHOST#g" "$f" && rm -f "$f.bak"
done
mv "$S"/Caddyfile "$S"/caddy/Caddyfile
chmod +x "$S"/*.sh
echo "harness in $S (LAN $LAN, host $MACHOST)"
