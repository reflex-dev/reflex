#!/usr/bin/env bash
# usage: gen.sh <variant>  -> writes nginx.conf for that variant (headers include)
# variants: default   = nginx default Host ($proxy_host = 127.0.0.1:3900) + X-Forwarded-Host $host + XFP $scheme + XFF
#           named     = proxy_set_header Host backend.internal:3900 (an origin host name, like Azure Front Door's origin host header)
#           xfport    = default + X-Forwarded-Port $server_port
#           forwarded = default Host + RFC 7239 Forwarded only (no X-Forwarded-Host)
#           keephost  = proxy_set_header Host $host (control: Host-keeping proxy)
P=$(cd "$(dirname "$0")" && pwd); V=$(dirname "$P"); VAR=$1; UP=${UP:-3900}
case $VAR in
  default)   H="proxy_set_header X-Forwarded-Host \$host; proxy_set_header X-Forwarded-Proto \$scheme; proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;";;
  named)     H="proxy_set_header Host backend.internal:$UP; proxy_set_header X-Forwarded-Host \$host; proxy_set_header X-Forwarded-Proto \$scheme; proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;";;
  xfport)    H="proxy_set_header X-Forwarded-Host \$host; proxy_set_header X-Forwarded-Port \$server_port; proxy_set_header X-Forwarded-Proto \$scheme; proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;";;
  forwarded) H="proxy_set_header Forwarded \"for=\$remote_addr;host=\$host;proto=\$scheme\";";;
  keephost)  H="proxy_set_header Host \$host; proxy_set_header X-Forwarded-Proto \$scheme; proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;";;
  *) echo "bad variant"; exit 2;;
esac
cat > "$P/nginx.conf" <<CONF
user root;
worker_processes 1;
pid $P/nginx.pid;
error_log $P/error.log info;
events { worker_connections 256; }
http {
  log_format qa '\$remote_addr "\$request" \$status host=\$host up_host=\$proxy_host xfh=\$host';
  access_log $P/access.log qa;
  client_body_temp_path $P/tmp/client; proxy_temp_path $P/tmp/proxy; fastcgi_temp_path $P/tmp/fcgi; uwsgi_temp_path $P/tmp/uwsgi; scgi_temp_path $P/tmp/scgi;
  map \$http_upgrade \$connection_upgrade { default upgrade; '' close; }
  server {
    listen 127.0.0.21:443 ssl;
    ssl_certificate $V/tls/cert21.pem; ssl_certificate_key $V/tls/key21.pem;
    client_max_body_size 50m;
    location / {
      proxy_pass http://127.0.0.1:$UP;
      proxy_http_version 1.1;
      proxy_set_header Upgrade \$http_upgrade;
      proxy_set_header Connection \$connection_upgrade;
      proxy_read_timeout 3600s;
      # variant: $VAR
      $H
    }
  }
}
CONF
echo "wrote $P/nginx.conf ($VAR)"
