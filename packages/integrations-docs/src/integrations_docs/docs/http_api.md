---
tags: DevTools
description: Connect an HTTPS API, test requests, and control which endpoints apps can call.
---

# HTTP API

Open **Data & integrations → Explore → HTTP API**. Enter the service's public HTTPS base URL, select its authentication scheme, and enter the credential if required. For an API key, supply the header name the service expects. Use a read-only connection check path that returns a successful response to GET.

Add a same-host OpenAPI spec URL if you want an **Endpoints** list. Test a read in the connection's **Playground** tab and review each endpoint's approval policy before using it from an app. The platform attaches the credential when it sends the request. See [testing an HTTP API](/docs/ai/features/data-explorer/#test-an-http-api) for request and approval controls.
