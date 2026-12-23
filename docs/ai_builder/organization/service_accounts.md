---
tags: Organization
description: Create organization-owned service accounts for CI, scripts, and integrations.
---

# Service Accounts

A **service account** is a machine identity owned by the organization. Use one for CI, scripts, and integrations instead of running automation as a person.

Because the organization owns the identity, its credentials can keep working when the person who created it leaves. An organization admin can disable the service account without changing anyone's personal account.

````md guide-callout note
### Plan availability

An organization admin with a work email can create a service account on supported plans. If the control is unavailable, check your account and [plan](/docs/hosting/billing/).
````

## Create a service account

Open **Organization settings → Service accounts** and select **New service account**.

````md guide-frame 512
![Create a service account for releases with the Member organization role.](/docs/platform-guides/new-service.png)

Start with the Member role and grant access to the projects the release job needs.
````

- **Name**: a clear identity such as `CI deploy`.
- **What it's used for**: an optional explanation of the workload or owner.
- **Organization role**: Member or Manager. Service accounts cannot be organization admins.

Select **Create**, then select **Manage** on the new account to issue credentials and grant project access. For API setup, see [Create the service account](/docs/ai/organization/automated-provisioning/#create-the-service-account).

## Grant project access

On the service account page, open **Project access**. Choose a project and a role (Viewer, Editor, or Admin), then select **Grant**. Grant access only to the projects and actions the automation needs.

For example, a release job that publishes an existing app can use **Member** in the organization and **Editor** on the target project. Verify that the project and role appear under **Project access** before issuing a credential.

````md guide-callout warning
### Check the service account's own permissions

If a job succeeds with your personal token but returns `403` with a service account credential, check that the service account has access to the target project. If the token is scoped, check its project selection and resource permissions too.
````

## Issue a credential

On the service account page, open **API tokens** and select **Issue credential**.

1. Enter a name, such as `github-actions`.
2. Choose an expiration date under **Expires**. **Never expires** is available only if your organization allows it.
3. Select **Issue**.
4. Copy the credential immediately. Reflex will not show it again.
5. Send it in the `X-API-Token` header from your CI job, script, or integration.

To limit a token to specific projects and resources, use [Organization settings → Tokens → Create token](/docs/hosting/tokens/#create-a-token) and set **Owned by** to the service account.

The credential list shows names, creation dates, and expiration dates. Revoke a credential when it is no longer used or may have been exposed.

````md guide-callout warning
### Service-account credentials are secrets

Store credentials in the workload's secret manager. Do not paste them into source code, threads or knowledge, logs, screenshots, or documentation.
````

### Short-lived access tokens

For a client that can exchange a client ID and secret for a short-lived token, open **Machine credentials → Issue credentials**. Name the credential, select **Issue**, and store both values securely. The client exchanges them at `/api/v1/oauth/token`.

Deleting the machine credential prevents new exchanges. Previously issued tokens work until they expire. To end the account's access immediately, disable the service account.

## Disable or delete an account

Disabling a service account revokes all of its credentials and removes its organization access. Its project-role assignments are kept, so you can restore the setup later, but you must issue new credentials after enabling it.

Deleting a service account permanently revokes its credentials and project roles.

## Keep access safe

- Start with the Member organization role unless the automation must create projects.
- Keep the description current so admins know the workload and human owner.
- Rotate credentials and remove unused project access regularly.
- Use [audit logs](/docs/ai/organization/audit-logs/) to review activity.
- Use a personal account for interactive work; do not share personal credentials with automation.

## Related

- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — choose organization and project roles.
- [Provisioning](/docs/ai/organization/provisioning/) — manage human membership through SCIM.
- [Automated provisioning](/docs/ai/organization/automated-provisioning/) — use a service account to drive directory-based onboarding.
