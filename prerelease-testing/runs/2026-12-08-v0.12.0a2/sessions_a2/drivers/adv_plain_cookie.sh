#!/usr/bin/env bash
# usage: adv_plain_cookie.sh <backend base> <page origin http://...>  -- which session the backend reads for each cookie/Origin combo
B=$1; O=$2; OS=${O/http:/https:}
C=reflex_session_4327e90fea3a
H=$(curl -s --noproxy '*' -D - -o /dev/null -X POST $B/_reflex/session -H 'Content-Type: application/json' -H "Origin: $O" -d '{}')
echo "Set-Cookie lines for Origin $O:"; echo "$H" | grep -i '^set-cookie' | sed 's/=[^;]*;/=<v>;/'
P=$(echo "$H" | grep -i "^set-cookie: $C=" | sed "s/^[Ss]et-[Cc]ookie: $C=\([^;]*\).*/\1/")
S=$(echo "$H" | grep -i "^set-cookie: __Host-$C=" | sed "s/^[Ss]et-[Cc]ookie: __Host-$C=\([^;]*\).*/\1/")
HS=$(curl -s --noproxy '*' -D - -o /dev/null -X POST $B/_reflex/session -H 'Content-Type: application/json' -H "Origin: $OS" -d '{}')
echo "Set-Cookie lines for Origin $OS:"; echo "$HS" | grep -i '^set-cookie' | sed 's/=[^;]*;/=<v>;/'
HN=$(curl -s --noproxy '*' -D - -o /dev/null -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}')
echo "Set-Cookie lines without Origin:"; echo "$HN" | grep -i '^set-cookie' | sed 's/=[^;]*;/=<v>;/'
who() { curl -s --noproxy '*' -X POST "$B/api/ctxinfo" "$@" | sed 's/"scope_session":[^}]*//'; }
echo "plain + Origin http:                     $(who -H "Origin: $O" -H "Cookie: $C=$P")"
echo "plain + Origin https:                    $(who -H "Origin: $OS" -H "Cookie: $C=$P")"
echo "plain + no Origin:                       $(who -H "Cookie: $C=$P")"
echo "plain + Origin null:                     $(who -H "Origin: null" -H "Cookie: $C=$P")"
echo "plain + Origin HTTP:// (upper):          $(who -H "Origin: ${O/http:/HTTP:}" -H "Cookie: $C=$P")"
echo "plain + Origin https + XFP http:         $(who -H "Origin: $OS" -H "X-Forwarded-Proto: http" -H "Cookie: $C=$P")"
echo "plain + Origin http://evil.example:      $(who -H "Origin: http://evil.example" -H "Cookie: $C=$P")"
echo "plain twice (dup) + Origin http:         $(who -H "Origin: $O" -H "Cookie: $C=$P; $C=$P")"
echo "garbage Secure + valid plain, Origin http: $(who -H "Origin: $O" -H "Cookie: __Host-$C=garbage; $C=$P")"
echo "valid Secure + other plain, Origin http:   $(who -H "Origin: $O" -H "Cookie: __Host-$C=$S; $C=$P")"
echo "plain value as __Host- (Origin https):     $(who -H "Origin: $OS" -H "Cookie: __Host-$C=$P")"
echo "Secure value as plain name (Origin http):  $(who -H "Origin: $O" -H "Cookie: $C=$S")"
echo "plain in 2 Cookie headers + Origin http:   $(who -H "Origin: $O" -H "Cookie: a=1" -H "Cookie: $C=$P")"
echo "other app name cookie (Origin http):       $(who -H "Origin: $O" -H "Cookie: reflex_session_009ba5cb9f73=$P")"
