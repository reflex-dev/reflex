---
tags: DevTools
description: Reach an internal HTTP service from the builder preview using an SSH bastion.
---

# Private HTTP API

Private HTTP API requires an organization on the Enterprise plan. Choose **Private HTTP API** in **Data & integrations → Explore**. Enter the internal base URL as reached from your bastion. It must be a plain `http://` URL. Enter API authentication headers in the secret field as a JSON object, such as `{"Authorization": "Bearer <token>"}`, and a read-only check path, such as `health`.

Enable **Connect via SSH tunnel** and enter the bastion host, port, username, and the full contents of the SSH private key. The bastion must allow forwarding to the API destination. Connect and check that the authenticated GET succeeds. Attach the connection to use the service in the builder preview. This connector's tunnel is available in preview only. A deployed app needs its own supported network path.
