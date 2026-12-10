#!/usr/bin/env bash
# #8165 trust decisions of the session EXCHANGE (POST /_reflex/session with a session_token and no cookie), straight to a
# plain-HTTP backend (no proxy). A garbage credential separates the two answers:
#   403 {"detail":"Session exchange requires a trusted Origin."} = origin NOT trusted
#   401 {"detail":"Invalid or expired session token."}          = origin trusted (then the credential is checked)
# usage: c8165.sh <scheme://host:port of the backend as curl reaches it> <port>
B=$1; P=$2
ex(){ # $1 label, rest = extra curl args
  local label=$1; shift
  local out
  out=$(curl -s --noproxy '*' --max-time 10 -o - -w ' HTTP%{http_code}' -X POST "$B/_reflex/session" -H 'Content-Type: application/json' -d '{"session_token":"qa-garbage"}' "$@")
  printf '%-62s %s\n' "$label" "$out"
}
ex "no Origin"
ex "Origin: null" -H 'Origin: null'
ex "Origin: http://localhost:$P (api_url origin)" -H "Origin: http://localhost:$P"
ex "Origin: https://localhost:$P (same host+port, https)" -H "Origin: https://localhost:$P"
ex "Origin: https://localhost (443)" -H "Origin: https://localhost"
ex "Origin: https://localhost:9999" -H "Origin: https://localhost:9999"
ex "Origin: http://localhost:9999" -H "Origin: http://localhost:9999"
ex "Origin: https://127.0.0.1:$P (other host name)" -H "Origin: https://127.0.0.1:$P"
ex "Origin: HTTPS://LOCALHOST:$P (upper case)" -H "Origin: HTTPS://LOCALHOST:$P"
ex "Origin: https://evil@localhost:$P (userinfo)" -H "Origin: https://evil@localhost:$P"
ex "Origin: https://localhost:$P/path" -H "Origin: https://localhost:$P/path"
ex "Origin: https://localhost:$P.evil.example" -H "Origin: https://localhost:$P.evil.example"
ex "Origin: wss://localhost:$P" -H "Origin: wss://localhost:$P"
ex "Origin: ftp://localhost:$P" -H "Origin: ftp://localhost:$P"
ex "Origin: https://evil.example:$P + Host: evil.example:$P" -H "Origin: https://evil.example:$P" -H "Host: evil.example:$P"
ex "Origin: http://evil.example:$P + Host: evil.example:$P" -H "Origin: http://evil.example:$P" -H "Host: evil.example:$P"
ex "Origin: https://evil.example + Host: evil.example" -H "Origin: https://evil.example" -H "Host: evil.example"
ex "Origin: https://localhost:$P + XFP: http" -H "Origin: https://localhost:$P" -H "X-Forwarded-Proto: http"
ex "Origin: https://localhost:$P + XFP: https" -H "Origin: https://localhost:$P" -H "X-Forwarded-Proto: https"
ex "Origin: http://localhost:9998 + XFP: https" -H "Origin: http://localhost:9998" -H "X-Forwarded-Proto: https"
ex "Origin: https://localhost + XFP: https + XFHost: localhost" -H "Origin: https://localhost" -H "X-Forwarded-Proto: https" -H "X-Forwarded-Host: localhost"
ex "Origin: https://public.example + Host public.example + XFP https" -H "Origin: https://public.example" -H "Host: public.example" -H "X-Forwarded-Proto: https"
ex "Origin: https://public.example:443 + Host public.example" -H "Origin: https://public.example:443" -H "Host: public.example"
ex "Origin: https://public.example + Host public.example:443" -H "Origin: https://public.example" -H "Host: public.example:443"
ex "Origin: https://public.example + Host public.example:80" -H "Origin: https://public.example" -H "Host: public.example:80"
ex "Origin: http://public.example + Host public.example:80" -H "Origin: http://public.example" -H "Host: public.example:80"
