#!/usr/bin/env bash
# g_shapes.sh VER : FINDING-021 shapes and the deployment-shape set (needs export.sh VER and setup_px.sh VER first)
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
be_std $v
RESTART=1 run_px G4a_caddy_compose_${v}_h0 be_${v}_h0 caddy compose_$v https://$IP/
run_px G4b_caddy_compose_${v}_h1 be_${v}_h1 caddy compose_$v https://$IP/ --no-ctx2
RESTART=1 run_px G4c_nginx_min_${v}_h0 sp_${v}_h0 nginx n_min https://$IP/
RESTART=1 run_px G4d_split_${v} split_$v nginx n_split_$v https://app.qa.test/ --hosts "MAP *.qa.test $IP"
RESTART=1 run_px G4e_bp_${v} bp_$v nginx n_bp_$v https://$IP/
