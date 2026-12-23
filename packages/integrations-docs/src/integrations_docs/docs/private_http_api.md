---
tags: DevTools
description: Reach an internal HTTP service from an app preview using an SSH bastion.
---

# Private HTTP API

This integration requires an Enterprise organization. In the project sidebar, open **Data & integrations → Explore** and choose **Private HTTP API** where available. Enter the internal base URL as reached from your bastion. It must be a plain `http://` URL. If the API needs authentication headers, enter them in the secret field as a JSON object, such as `{"Authorization": "Bearer <token>"}`. Enter a read-only check path such as `health` or leave it blank to check the base URL.

Enable **Connect via SSH tunnel** and enter the bastion host, port, username, and the full contents of the SSH private key. The bastion must allow forwarding to the API destination. Select **Connect** and check that the GET succeeds. Use the saved connection in the app preview. This connector's tunnel is available in preview only. A deployed app needs its own supported network path.
