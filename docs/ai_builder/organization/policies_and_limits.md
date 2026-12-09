---
tags: AI Builder
description: Configure project defaults, deployment regions, organization limits, and member security requirements.
---

# Policies and Limits

Open **Policies & limits** in organization settings to see which controls your plan and deployment offer. Review the selected organization before saving. New-project defaults, organization-wide limits, and account sign-in settings have different scopes.

| Setting | Effect |
| --- | --- |
| New project defaults | New projects inherit the selected approval gates at creation. Review an existing project's gates under **Approvals**. |
| Deployment regions | Restricts the regions available for future deployments. Existing apps keep running. Rollback can return to a version built in a previously allowed region. |
| Project visibility | Members can see the names of all projects or only the ones they belong to. Opening a project still requires access. |
| Projects | Sets how many projects the organization may have. |
| Running deployments | Counts running deployments across projects, with each deployed environment counted separately. |
| Shortest schedule interval | Sets how frequently a project schedule trigger can fire. |

A blank quota leaves the plan limit in effect. Lowering a quota blocks additions beyond it and preserves existing resources. Manage seats separately on the organization's plan. See [Project Approvals](/docs/ai/organization/deployment-approvals/) and [Workflows and Triggers](/docs/ai/features/workflows/).

## Require multi-factor authentication

Where MFA is supported, open **Security** in your account and set up an authenticator app first. Then enable **Require multi-factor authentication** in organization settings. Members who still need to enroll can open their account security settings and select **Check again** after setup. The requirement applies when entering this organization. Service accounts and organization API tokens use separate credentials.

## Allow apps to read organization membership

In organization settings, **Let apps read members' organization and teams** allows apps built by the organization to request this information when someone signs in with Reflex. Each person consents before an app receives their role and teams. Switching it off withdraws access to that data immediately while keeping people signed in. See [User Authentication](/docs/ai/features/user-authentication/).
