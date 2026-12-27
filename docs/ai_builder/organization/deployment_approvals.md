---
tags: Organization
description: Require approval before deployments or project membership changes, and manage the pending queues.
---

# Project Approvals

Choose which releases and access changes need review before they take effect. Open **Approvals** in the project sidebar to set policies, review pending requests, or check past decisions.

## Approval policies

Open **Approvals → Policies** and choose the actions that need review. Deployment and promotion are separate decisions. For example, to let the team publish to staging freely while a reviewer checks each promotion, enable **Require approval to promote** and leave **Require approval to deploy** off.

| Policy | What it controls |
| --- | --- |
| Require approval to deploy | Publishing a deployment. |
| Require approval to promote | Advancing a build to another environment. |
| Require approval to add members or change roles | Member additions, role changes, and team grants. |
| Require approval to remove members | Removing project members. |
| Allow organization members to request access | Asking to join a project. |
| Allow just-in-time access elevation requests | Asking for a higher role for a limited time. |

````md guide-frame
![Project Approvals policies for deployments, membership and self-service access.](/docs/platform-guides/approvals-tab.png)

Set deployment and promotion approvals separately to control which releases need review.
````

Organization defaults apply when a project is created. Project admins and custom roles with the **Set the approval policy** permission can configure the project policies. In custom role settings, this permission is in the **Approvals** group. See [Policies and Limits](/docs/ai/organization/policies-and-limits/).

## Review a request

1. Open **Approvals → Requests**. Select the request and check the requester, target, and proposed change.
2. For a deployment or promotion, check the app, version, environment, and any review notice. If a deployment has already applied a production database change, rejecting the remaining deployment leaves that database change in place.
3. For access requests, check the person or team, proposed role, and duration if the access is temporary.
4. Approve to allow the requested operation to proceed, or reject it. Check the outcome under **History** where your role permits. Then verify the deployment in the app's history or the approved assignment under **Project settings → Members**.

**Approve deployments** covers deployment and promotion requests. **Approve project changes** covers membership and access requests. A custom project role can grant either permission. See [Deployment Environments](/docs/ai/app-lifecycle/deployment-environments/) and [Managing Project Access](/docs/ai/organization/project-access/).

## Related

- [Custom project roles](/docs/ai/organization/custom-roles/) — grant approval permissions without full Admin access.
- [Managing project access](/docs/ai/organization/project-access/) — add members and teams to a project.
- [Audit logs](/docs/ai/organization/audit-logs/) — review approvals and other activity.
