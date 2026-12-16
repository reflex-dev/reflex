---
tags: Data Infrastructure
description: Read pages and databases that you share with a Notion connection.
---

# Notion

Read pages and databases that you share with a Notion connection. A valid token alone gives no access to an unshared page.

## Connect Notion

1. As a workspace owner, create an internal connection in the [Notion developer portal](https://app.notion.com/developers/connections). Under **Content access → Edit access**, add a test page. Copy the **API token** from **Configuration**.
2. In your project, open **Data & integrations → Explore → Notion**. If the form offers two methods, choose **Paste an API key**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. If you’re building an app, enable the connection in that app.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep the token out of prompts and client-side code.

```text prompt
Read the Notion page I shared and show its title and first paragraph. Link the title back to the original page.
```

In the reply, open the link and compare the first paragraph. If the page is missing, open its **••• → Connections** menu in Notion and confirm that this connection has access.
