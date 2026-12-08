#!/usr/bin/env bash
# mk_host.sh <dir> <app-origin> : write a host page that mounts the Reflex app (EmbedPlugin) from <app-origin> into #reflex-root.
mkdir -p "$1"
cat > "$1/index.html" <<HTML
<!doctype html>
<html lang="en">
<head><meta charset="utf-8" /><title>Host page (QA)</title></head>
<body>
<h1 id="host-title">Host page served from its own origin</h1>
<p id="host-note">The widget below is a Reflex app mounted with EmbedPlugin from $2</p>
<div id="reflex-root"></div>
<script type="module" src="$2/app/entry.client.js"></script>
</body>
</html>
HTML
