---
tags: Organization
description: Require approval before deployments or project membership changes, and manage the pending queues.
---

# Project Approvals

Approvals add a checkpoint before sensitive project actions take effect. A project can require approval for deployments, member additions and role changes, or member removals.

Configure these policies from **Approvals** in the project sidebar.

## Approval policies

Open **Policies** to see the gates your project offers. A deployment and a promotion can each require review. Project access policies can hold additions, role changes, team grants, or removals for review. Two other policies allow organization members to request access to a project, and allow existing members to request a higher role for a limited time.

Organization defaults apply when a project is created. Project admins and custom roles with the **Set the approval policy** permission can configure the project policies. In custom role settings, this permission is in the **Approvals** group. See [Policies and Limits](/docs/ai/organization/policies-and-limits/).

## Review a request

1. Open **Approvals → Requests**. Select the request and check the requester, target, and proposed change.
2. For a deployment or promotion, check the app, version, environment, and any review notice. If a deployment has already applied a production database change, rejecting the remaining deployment leaves that database change in place.
3. For access requests, check the person or team, proposed role, and duration if the access is temporary.
4. Approve to allow the requested operation to proceed, or reject it. Check the outcome under **History** where your role permits.

**Approve deployments** covers deployment and promotion requests. **Approve project changes** covers membership and access requests. A custom project role can grant either permission. See [Deployment Environments](/docs/ai/app-lifecycle/deployment-environments/) and [Managing Project Access](/docs/ai/organization/project-access/).

## Related

- [Custom project roles](/docs/ai/organization/custom-roles/) — grant approval permissions without full Admin access.
- [Managing project access](/docs/ai/organization/project-access/) — add members and teams to a project.
- [Audit logs](/docs/ai/organization/audit-logs/) — review approvals and other activity.
