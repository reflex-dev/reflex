p=$1; u=http://127.0.0.1:$p/_reflex/session
sid() { python3 -c 'import sys,base64,json
for l in sys.stdin:
    l=l.strip()
    if l.lower().startswith("set-cookie: reflex_session_"):
        t=l.split("=",1)[1].split(";")[0]; pl=t.split(".")[1]; pl+="="*(-len(pl)%4); d=json.loads(base64.urlsafe_b64decode(pl)); print(d.get("sid") or d.get("jti") or sorted(d)); break
    if l.lower().startswith("set-cookie: __host-reflex_session_"):
        t=l.split("=",1)[1].split(";")[0]; pl=t.split(".")[1]; pl+="="*(-len(pl)%4); d=json.loads(base64.urlsafe_b64decode(pl)); h=d.get("sid") or d.get("jti") or sorted(d)
else: pass
' ; }
raw() { curl --noproxy "*" -s -m5 -o /dev/null -D - -X POST "$u" -H 'Content-Type: application/json' -H "Origin: http://127.0.0.1:$p" "$@" --data '{}' | tr -d '\r'; }
r0=$(raw); c=$(echo "$r0" | sed -n 's/^[Ss]et-[Cc]ookie: \(reflex_session_[^;]*\).*/\1/p' | head -1)
pay() { echo "$1" | grep -i "^set-cookie: $2" | head -1 | sed 's/^[^=]*=//; s/;.*//' | cut -d. -f2 | python3 -c 'import sys,base64,json; s=sys.stdin.read().strip(); s+="="*(-len(s)%4); print(json.loads(base64.urlsafe_b64decode(s)))' 2>/dev/null; }
echo "issued plain cookie payload:   $(pay "$r0" reflex_session_)"
echo "case 4 (no XFP) __Host- payload: $(pay "$(raw -H "Cookie: $c")" __Host-)"
echo "case 5 (XFP https) __Host- payload: $(pay "$(raw -H "Cookie: $c" -H 'X-Forwarded-Proto: https')" __Host-)"
