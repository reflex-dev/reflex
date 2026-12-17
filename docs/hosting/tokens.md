# Tokens

A Reflex token authenticates CLI and API requests. Tokens created in organization settings are scoped to the selected organization, and their project scope and resource permissions limit what they can access.

A personal token belongs to its owner. For long-running automation that should not depend on a person's membership, use an organization-owned [service account](/docs/ai/organization/service-accounts/).

````md guide-frame
![The Create token button in organization settings.](/docs/platform-guides/tokens.png)

Check the selected organization before creating a personal token.
````

## Create a token

1. Open the switcher at the top of the sidebar and choose **Organization settings**.
2. Select **Tokens** in the organization sidebar.
3. Select **Create token**.
4. Enter a recognizable name and choose an expiration date. When **Owned by** is available, choose **You** for a personal token or select a service account for organization-owned automation.
5. Choose a template, project scope, and resource permissions.
6. Select **Create token**. If the form warns about organization-wide write access, review the permissions before confirming. Copy the token when it appears. You can only see the value once.
7. Store it in a password manager or secret store. Manage service-account tokens under **Service accounts**, separate from your personal token list.

````md guide-frame 435
![A deploy token limited to the Supply Chain project with no access to threads or organization settings.](/docs/platform-guides/new-token.png)

This deploy token can publish apps in Supply Chain without access to threads or organization settings.
````

## Start from a template

Templates provide a safe starting point that you can adjust:

| Template | Starting access |
| --- | --- |
| **CI / auth only** | Authentication only, with no resource access |
| **Deploy** | Read and write access to Projects and Apps so the token can create and deploy apps |
| **Full access** | Read and write access to every resource group |

Review the resulting permissions before creating the token. Even **Full access** does not allow the token to manage other tokens.

## Limit project access

Choose which projects the project-scoped permissions cover:

- **All projects** applies to every current and future project the token owner can access.
- **Selected projects** limits access to the projects you choose.

The project selection applies to Projects, Apps, and Threads. Organization permission is organization-wide.

## Set resource permissions

Each resource group supports **No access**, **Read-only**, or **Read & write**:

| Resource | What it covers |
| --- | --- |
| **Projects** | Project settings, members, audit logs, and deletion |
| **Apps** | Viewing, editing, deploying, starting, stopping, and deleting deployed apps |
| **Threads** | Conversations and their generated code and secrets |
| **Organization** | Organization members, billing, and creating projects or teams |

Use a token with commands that support `--token`, or set the recognized `REFLEX_ACCESS_TOKEN` environment variable.

```bash
export REFLEX_ACCESS_TOKEN="<token>"
reflex cloud whoami
```

## Refresh or transfer a token

On **Tokens**, choose **Refresh token** and confirm with **Refresh** to issue a new value with the same name and access. Copy the replacement when shown and update the clients that use it. Refresh normally revokes the old value. If revocation fails, both credentials stay active. When using the API, check `previous_revoked` in the response. If it is `false`, revoke the old credential separately. For an expired credential, select **Renew token** and confirm with **Renew** where available.

To keep an existing CI credential working when its owner leaves, choose **Transfer to a service account** where offered. The token value stays the same, but its effective access changes to that of the service account. Check the account's project roles first. After transfer, manage it under **Service accounts**.

## Security

- Create each token for one purpose and grant only the required resources and projects.
- Prefer an expiration date that matches how long the automation needs access.
- Store automation tokens in the platform's secret manager.
- Never commit a token or include it in a prompt, screenshot, or log.
- Revoke any personal or service account token immediately if it is exposed or no longer needed.
- To revoke a personal token, select **Delete token** and confirm with **Delete**. Update any jobs that used it.

Personal tokens follow the owner’s access and are revoked when the owner leaves the organization. Use a [service account](/docs/ai/organization/service-accounts/) for organization-owned automation.
