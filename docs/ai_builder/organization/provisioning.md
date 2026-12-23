---
tags: Organization
description: Configure SCIM directory sync to provision and remove organization members automatically.
---

# Provisioning

**Directory sync (SCIM)** lets your identity provider create and remove organization members automatically. When someone is disabled in your directory, Reflex ends their organization membership and active sessions as part of deprovisioning.

Use SCIM when your organization manages workforce access centrally and needs account changes in Reflex to follow the same lifecycle.

````md guide-callout note
### Plan availability

Directory provisioning is available on supported plans. If the controls are unavailable, [contact sales](https://reflex.dev/pricing/).
````

## Configure directory sync

Open **Organization settings → Provisioning**. Copy the **SCIM base URL** from **Directory sync (SCIM)**. Create a separate provisioning token for each identity provider so you can rotate one connection independently.

1. Under **Tokens**, enter a name that identifies the connection, such as `Okta production`, and select **Create token**.
2. Copy the token before selecting **Done**. Reflex shows it once.
3. In your identity provider's provisioning settings, enter the SCIM base URL and token. Use the SCIM token created here, separate from the API tokens under **Organization settings → Tokens**.
4. Sync a small test group. Check **Last used** for the token, then verify the expected people under **Members** and the group under **Teams**. Check project access separately.

````md guide-callout warning
### Treat provisioning tokens as secrets

Store tokens in your identity provider's secret storage. Never put one in shared knowledge, source code, screenshots, issue trackers, or documentation.
````

## Revoke a token

For a planned rotation, configure the new token in the identity provider and verify a sync first. Then select **Revoke** on the old token and confirm. If you suspect exposure, revoke the affected token immediately. The identity provider immediately stops being able to provision or deprovision members with that token. Existing members keep their access.

## Groups and project access

Directory groups synced through SCIM appear as [teams](/docs/ai/organization/teams/) in Reflex. Group membership controls who belongs to the team, while project access remains under your control in Reflex.

In **Project settings → Members**, select **Add team** and assign a role to the synced team. After any required approval, current and future group members inherit that role. Use **View effective permissions** on a member to confirm the grant.

Teams created manually in Reflex are not managed by the identity provider. If the identity provider deletes a synced group, Reflex removes its team and project-role assignments.

A synced team's project role can also be granted through the API, so that onboarding somebody is nothing more than a directory add. See [Automated provisioning](/docs/ai/organization/automated-provisioning/) for that flow end to end, including the credential a provisioning system should run as.

## Related

- [Automated provisioning](/docs/ai/organization/automated-provisioning/) — wire directory sync, permissions, and placement together.
- [Members & seats](/docs/ai/organization/members/) — understand membership and seats.
- [Teams](/docs/ai/organization/teams/) — grant project access to groups.
- [Single sign-on (SSO)](/docs/ai/organization/sso/) — authenticate through your identity provider.
- [Audit logs](/docs/ai/organization/audit-logs/) — review administrative activity.
