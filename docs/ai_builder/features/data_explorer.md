---
tags: Platform
description: Add a project data source, inspect its records, run a query or request, and manage the apps that use it.
---

# Data Explorer

Under **Resources** in the project sidebar, open **Data & integrations**. **Explore** shows what you can add. **Your integrations** shows the sources already configured for this project. A connection can be available in the project before any app uses it.

## Connect a source

1. In **Explore**, search for a service or filter by source type. Open its setup form. A source marked for expert setup has a booking option.
2. Enter the requested credentials or choose **Connect account** and authorize the provider. Where the form offers access levels, choose the operations the app needs. A connected account is shared with apps that use that project connection. Use an account whose data those apps should access.
3. Open the saved connection. Where available, **Configuration** holds its settings and **Used by** lists the apps that depend on it.
4. Try a small read before asking the agent to use the source. For example, open a customer table and check which field actually identifies the customer. Then ask the agent to look up customers by that field.

## Read and change records

When the data playground is enabled on your deployment, each connection shows the tabs its source supports. In **Explorer**, select a table, collection, or folder. Switch between **Data** and **Schema**, open a record to see its fields, or use a filter and sort to narrow the result. Page through the results before drawing conclusions from a sample. A source with limited search or read permissions can show incomplete results.

Use **SQL editor** for a SQL source. Open a table and choose **Query in SQL editor** to start with that table. Run a small read first. If the source supports changes, review the target, values, and statement before confirming a write.

````md guide-callout warning
### Changes here reach the connected system

Row edits, messages, and API requests sent from these tabs can change the connected system immediately.
````

Use **Playground** when available to ask questions about a connection. A record's **Ask about this** action carries its context into the conversation. The source's credentials, your access, and the operations that connector supports determine what the playground can do.

## Test an HTTP API

Where **HTTP API** is available in **Explore**, choose it for a publicly reachable HTTPS service. Supply the base URL, authentication method and credential, and optionally a read-only connection check path. **Connect** sends a GET to that path or the base URL and requires a successful response. An optional OpenAPI document on the same host lets the agent list the service's endpoints.

- To send an HTTP request, open **Request** if the connection supports browsing data or **Playground** otherwise. Choose a method and enter the path. Replace any path placeholders and add parameters, headers, or a body as needed. Send the request and check the status and response.
- **Endpoints** shows the routes from the spec. A connection manager can set an endpoint to **Auto** or **Ask first**. Review write endpoints carefully before making them automatic.
- **Waiting for approval** shows app calls held for a manager. Approve or deny a pending call there. Approval lets the call run once when the app next asks for its result.
- If the spec changed, select **Refresh spec**. If the connection check failed, verify the base URL, credentials, and that the check path accepts a GET.

## Give the agent tools from an MCP server

In **Explore**, choose **MCP server**. Enter a display name, the server URL, and its **HTTP** or **SSE** transport. **Automatic** checks what the server requests. You can also select OAuth, bearer token, API key, custom header, or no authentication. Select **Add server** or **Add and sign in**, then complete any sign-in prompts.

Open the saved server to check its connection status, tools, and resources. Saving its settings or enabling it tests the connection again. If it cannot connect, correct the URL, transport, or authentication under **Configuration**, then save. This connection gives the agent tools to use in threads. For connecting an external coding agent to Reflex, see [Agent Toolkit](/docs/ai/integrations/agent-toolkit/).

## Upload a reusable file

1. In **Data & integrations**, choose **Explore → Bring your own → Files**. Try the [sample deliveries](/docs/platform/connect-data/#try-the-sample-orders) if you need a small dataset.
2. Select **Choose files** or drop the files onto the upload area. You can upload up to 20 CSV, TSV, XLSX, or JSON files at once, up to 50 MB each. Files uploaded together form one source visible to people who can use project sources.
3. In **Your integrations**, open **Uploaded file** and select the source. For a source with several files, pick one under **Files**. Use **Preview** to check the parsed rows and **Raw** to inspect the file.

````md guide-frame 960
![Upload files accepts CSV, TSV, JSON and XLSX through Choose files or drag and drop.](/docs/platform-guides/upload.png)

Choose files to upload together only if they should share the same access settings.
````

Spreadsheet headers come from the first non-empty row of the first visible worksheet. Formulas show their last saved values.

### Use a file in a thread

From **Preview**, select **Build with this file** for a single file or **Build with this source** for a group of files. From **Threads**, choose **+ → Use project data** beside the prompt. Select the source and, if prompted, the file to focus on.

The app can read **every file in the source**. Upload files with different access requirements as separate sources.

### Update a file

Open **Versions** to replace a file, download a version or restore an earlier one. Editing supported text in **Raw** or restoring a version creates a new version.

The app preview reads the latest version. A published app uses the version current at publication unless it explicitly requests the latest. Republish to pick up a new version.

### Use a snapshot outside Reflex

Ask the agent to include a snapshot. A snapshot is refused for a file over 10 MB, a source over 80 MB, or an app whose `.gitignore` or Git LFS settings would leave the copy out of its repository.

````md guide-callout warning
### A snapshot stays in Git history

Approving a snapshot copies the data into the app's Git history and pushes it to any connected repository. Removing the copy later does not remove it from history.
````

See [Files](/docs/ai/files/) for other ways to supply data.

## Manage access and troubleshoot

Open **Used by** before changing a credential or removing a connection. An account-backed source can require signing in again even when its row already exists. If a file is missing from **Use project data**, check that you are in the right project and the file finished uploading under **Data & integrations**. A file attached with **Upload** in a conversation does not create a project source. Ask the connection owner to check [Manage access](/docs/ai/features/integration-shortcut/#manage-access).
