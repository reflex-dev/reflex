#!/usr/bin/env bash
# p8197.sh PORT : http Origin on a request that arrived over https (trusted X-Forwarded-Proto), one trusted hop.
p=$1; u=http://127.0.0.1:$p/_reflex/session
post() { curl --noproxy "*" -s -m5 -o /dev/null -D - -X POST "$u" -H 'Content-Type: application/json' -H "Origin: http://127.0.0.1:$p" "$@" --data '{}' | tr -d '\r' | awk '/^HTTP/{s=$2} /^[Ss]et-[Cc]ookie:/{split($2,a,"="); n=n" "a[1]} END{print s, (n==""?" (no cookie)":n)}'; }
cookie() { curl --noproxy "*" -s -m5 -o /dev/null -D - -X POST "$u" -H 'Content-Type: application/json' -H "Origin: http://127.0.0.1:$p" --data '{}' | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: \(reflex_session_[^;]*\).*/\1/p' | head -1; }
echo "1 http Origin, no XFP (real plain-HTTP page):         $(post)"
echo "2 http Origin, XFP https (arrived over https):         $(post -H 'X-Forwarded-Proto: https')"
echo "3 http Origin, XFP http:                               $(post -H 'X-Forwarded-Proto: http')"
c=$(cookie)
echo "4 plain cookie, no XFP (reuse expected, no new cookie): $(post -H "Cookie: $c")"
echo "5 plain cookie, XFP https (plain cookie ignored):       $(post -H "Cookie: $c" -H 'X-Forwarded-Proto: https')"
echo "6 https Origin, XFP https:                             $(curl --noproxy "*" -s -m5 -o /dev/null -D - -X POST "$u" -H 'Content-Type: application/json' -H "Origin: https://127.0.0.1:$p" -H 'X-Forwarded-Proto: https' --data '{}' | tr -d '\r' | awk '/^HTTP/{s=$2} /^[Ss]et-[Cc]ookie:/{split($2,a,"="); n=n" "a[1]} END{print s, n}')"
