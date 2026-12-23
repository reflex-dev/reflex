---
tags: DevTools
description: Connect an HTTPS API, test requests, and control which endpoints apps can call.
---

# HTTP API

Where available, open **Data & integrations → Explore → HTTP API** in the project sidebar.

1. Enter the public HTTPS **Base URL**. To list routes under **Endpoints**, supply a same-host **OpenAPI spec** URL.
2. Choose **Authentication** and enter the **Credential** if required. For an API key, enter the header name the service expects in **API key header**.
3. Set **Connection check path** to a read-only endpoint that returns a successful response to GET. If left blank, the check uses the base URL. Select **Connect**.

Test a read in **Playground**. Review each endpoint’s approval policy before using it from an app. Reflex attaches the credential when sending the request. See [testing an HTTP API](/docs/ai/features/data-explorer/#test-an-http-api) for request and approval controls.
