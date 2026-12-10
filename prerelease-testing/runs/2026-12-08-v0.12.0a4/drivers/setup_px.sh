#!/usr/bin/env bash
# setup_px.sh VER : nginx confs and Caddyfiles of the a4 re-gate for one version (static roots are per version).
set -eu
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
UPG='proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";'
EVIL="server { listen $IP2:443 ssl; root $W/evil; location / { try_files \$uri =404; } }"
# FINDING-041 shape: nginx's default Host ($proxy_host = 127.0.0.1:8781) plus the original host as X-Forwarded-Host
ngx_conf n_xfh <<EOF
  server { listen $IP:443 ssl; location / { proxy_pass http://127.0.0.1:8781; $UPG proxy_set_header X-Forwarded-Host \$host; proxy_set_header X-Forwarded-Proto \$scheme; proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for; } }
  $EVIL
EOF
# pass-through proxy: keeps Host and forwards whatever X-Forwarded-* the client sent (the review's fixation shape)
ngx_conf n_pass <<EOF
  server { listen $IP:443 ssl; location / { proxy_pass http://127.0.0.1:8781; $UPG proxy_set_header Host \$http_host; } }
  $EVIL
EOF
# self-hosting.md headers only
ngx_conf n_min <<EOF
  server { listen $IP:443 ssl; location / { proxy_pass http://127.0.0.1:8781; $UPG proxy_set_header Host \$http_host; } }
EOF
ngx_conf n_split_$v <<EOF
  server { listen $IP:443 ssl; server_name app.qa.test; root $W/static/split_$v; location / { try_files \$uri \$uri/ \$uri.html /404.html; } }
  server { listen $IP:443 ssl; server_name api.qa.test; location / { proxy_pass http://127.0.0.1:8780; $UPG proxy_set_header Host \$http_host; } }
EOF
ngx_conf n_bp_$v <<EOF
  server { listen $IP:443 ssl; root $W/static/bp_$v;
    location /api/ { proxy_pass http://127.0.0.1:8780; $UPG proxy_set_header Host \$http_host; }
    location / { try_files \$uri \$uri/ \$uri.html /404.html; } }
EOF
# Caddy rewriting Host to the upstream; Caddy sends X-Forwarded-Host/-Proto itself
{ caddy_global; cat <<EOF
https://$IP {
	tls $W/certs/cert.pem $W/certs/key.pem
	reverse_proxy 127.0.0.1:8781 {
		header_up Host {upstream_hostport}
	}
}
EOF
} > $W/caddy/c_hostrw.Caddyfile
# docker-example/production-compose/Caddyfile of this version (FINDING-021 shape), self-signed cert for $IP
caddy_mk compose_$v $v docker-example/production-compose/Caddyfile 127.0.0.1:8780 $W/static/def_$v
echo "configs for $v:"; ls $W/nginx/*.conf $W/caddy/*.Caddyfile | xargs -n1 basename | tr '\n' ' '; echo
