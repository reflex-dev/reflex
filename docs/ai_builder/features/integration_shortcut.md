---
tags: Platform
description: Connect a service to a project, give the agent the context it needs, and control who can use the connection.
---

# Integrations

Connect a database, service, or API to a project so the agent can answer questions about your data and use it in apps and automations. A connection can include credentials, instructions for the agent, or both.

## Adding an integration

Open **Data & integrations → Your integrations** in the project sidebar. Connections are grouped by type. For example, open **Uploaded file** to find a [saved CSV](/docs/ai/features/data-explorer/#upload-a-reusable-file). The **Access** filter narrows the list to project or organization connections.

````md guide-frame 960
![Your integrations lists Uploaded file with one connection. Open it to find deliveries.csv.](/docs/platform-guides/connections.png)

Open Uploaded file to find the orders you added to this project.
````

If the service you need is missing, add a connection.

1. Select **Explore**. Search for the service or filter by source type, then open its setup instructions.
2. Fill in the required settings and secret fields, or choose **Connect account** if the service offers sign-in. Give the connection only the access your task needs.
3. Open the saved connection and [inspect a few records](/docs/ai/features/data-explorer/) where supported. Check **Used by** before changing a connection that other apps rely on.

Open **Threads** and name the source in your question. For the [sample deliveries](/docs/platform/connect-data/#try-the-sample-orders), choose **+ → Use project data → deliveries.csv** and ask the following.

```text prompt
In deliveries.csv, which orders have a promised date but no delivery date? Show the order ID and supplier for each.
```

The sample has one matching order, PO-104 from Birch.

````md guide-callout warning
### Keep credentials out of prompts

Enter secrets only in the integration's secret fields. Do not paste API keys, tokens, passwords, or private connection strings into chat, knowledge, source code, or screenshots.
````

## Custom integration

Use **Custom integration** when the service or internal tool you need is not represented by a built-in integration.

In **Explore**, choose **Custom integration**. The form asks for:

- **Name**: the service or tool name.
- **Description**: what it is for and when the agent should use it.
- **Knowledge / Context**: instructions the agent needs in order to use the service.
- [**Secrets**](/docs/ai/features/secrets/) (optional): key-value credentials or other sensitive configuration.

Useful knowledge/context includes:

- The service's purpose and base URL.
- The authentication scheme, referring to secret keys by name rather than including their values.
- Required packages and imports.
- Common operations, request shapes, and response formats.
- Error handling, rate limits, and usage constraints.
- A short safe example when the API is unusual.

Write the context as focused Markdown with clear headings. Include enough information to call the service correctly, but avoid copying an entire API reference when only a few operations are relevant.

For each optional secret, add a descriptive key and its value in the **Secrets** section. Never repeat the value in the knowledge/context field.

Select **Create integration**. Find it under **Your integrations**. Use **Auto-enable** to include it in new apps by default. Existing apps keep their settings. Use **Edit** when its guidance or credentials need to change.

## Managing a configured integration

Open the connection, then select **…** beside its name. The available actions depend on the source. For example, an uploaded file lets you rename it, move it to the organization or manage access.

````md guide-frame 210
![An uploaded file source offers Rename, Rotation reminder, Move to organization, Manage access and Delete.](/docs/platform-guides/file-actions.png)

Open the source menu to change access or move the connection to the organization.
````

### Rename or edit

Use **Rename** to change the display name of a configured gallery integration. Use **Edit** to update its configuration or secrets.

For a custom integration, **Edit** also updates its name, description, knowledge/context, and optional secrets.

### Duplicate

For a configured gallery integration that shows this action, use **Duplicate** to copy it into the current project or another project in the same organization. Enter a name and choose the destination project.

The copy includes the integration's secrets. It is not automatically attached to an app, and the original integration is unchanged. You need permission to view the source secrets and manage integrations in the destination project.

````md guide-callout warning
### Duplicating copies credentials

Confirm that the destination project should receive the same credentials. Repository connections cannot be duplicated; connect the repository separately in the destination project.
````

### Manage access

````md guide-frame 540
![Manage access to deliveries.csv by member. The project admin has full access.](/docs/platform-guides/manage.png)

Review the listed members and their access before sharing a source.
````

Open **… → Manage access** on the individual connection. Choose a member’s access level and select **Done**. Changes take effect as you select them.

- **No access**: cannot use the integration.
- **Can use**: can use it while building.
- **Can manage**: can configure or delete it and view its secret values.

Access also depends on who owns the connection.

- **Project-owned connections.** Project and organization admins inherit full access. Other members need a grant on the connection and permission to edit app integrations. Editors have that permission. The built-in Viewer role lacks that permission. A custom role can include it.
- **Organization-owned connections.** Only organization admins inherit full access. Other organization members, including project admins and viewers, can receive explicit grants.

### Delete

Deleting an integration disconnects it from the project and removes its stored configuration and credentials. Apps that depend on it may stop working.

Before deleting it, check which apps use it and create any replacement integration they need. Deletion is permanent.

## Choosing what to enable

Enable only the integrations an app needs. This keeps the agent's context focused and limits unnecessary access.

Before using a custom integration with a sensitive system:

- Give its credential the least privilege required.
- Use separate development and production credentials.
- Confirm the project's members and [effective permissions](/docs/ai/organization/project-access/#viewing-effective-permissions).
- Review generated calls and run them against safe data before production.

## Share one connection across projects

Open the connection's menu and select **Move to organization** where available. The connection keeps the same credentials, rotation history, and explicit grants. In organization settings, open **Data & integrations** to review shared connections, usage, and member access.

Before moving a connection, check **Used by** and **Manage access**. Give project admins who rely on the connection an explicit grant if they are not organization admins. Otherwise they lose inherited access and can no longer use the connection while building.

To inspect records, test an API, or manage uploaded file versions, see [Data Explorer](/docs/ai/features/data-explorer/). For an app's own PostgreSQL database, see [Managed Database](/docs/ai/features/managed-database/).

## Set a rotation reminder

For a connection with **Rotation reminder**, choose the number of days a credential may go between rotations. Overdue status is a reminder for the owner to rotate the credential at its provider and update the connection. Check **Used by** and test dependent apps after changing the credential.
