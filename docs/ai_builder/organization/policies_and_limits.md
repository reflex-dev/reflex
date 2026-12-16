---
tags: Organization
description: Configure project defaults, deployment regions, organization limits, and member security requirements.
---

# Policies and Limits

Open **Organization settings → Policies & limits**. On the Enterprise plan, organization admins and members with **Manage project defaults and quotas** can change these settings. Check the selected organization, review the scope of each change, and select **Save**.

````md guide-frame
![New project defaults for deployment approvals, membership changes and access requests.](/docs/platform-guides/policies.png)

These defaults apply to new projects. Set policies for existing projects under Approvals.
````

| Setting | Effect |
| --- | --- |
| New project defaults | New projects inherit the selected approval gates at creation. Review an existing project's gates under **Approvals**. |
| Deployment regions | Restricts the regions available for future deployments. Existing apps keep running. Rollback can return to a version built in a previously allowed region. |
| Project visibility | Members can see the names of all projects or only the ones they belong to. Opening a project still requires access. |
| Projects | Sets how many projects the organization may have. |
| Running deployments | Counts running deployments across projects, with each deployed environment counted separately. |
| Shortest schedule interval | Lowers the 15-minute minimum between schedule trigger runs to anywhere from 1 to 15 minutes. Blank keeps 15. Schedules that start agent threads still require at least five minutes between runs. Applies when a schedule is created or edited, so existing schedules keep their interval. |

For example, enabling deployment approval in **New project defaults** protects projects created after you save. To apply the same rule to an existing project, open that project and turn on **Approvals → Policies → Require approval to deploy**.

A blank **Projects** or **Running deployments** quota leaves the plan limit in effect. Lowering a quota blocks additions beyond it and preserves existing resources. Manage seats separately on the organization's plan. See [Project Approvals](/docs/ai/organization/deployment-approvals/) and [Automations and Triggers](/docs/ai/features/workflows/).

## Require multi-factor authentication

To require MFA on the Enterprise plan, first open **Account settings → Security** and set up an authenticator app. Then open **Organization settings → Domains** and enable **Require multi-factor authentication**. Members who still need to enroll can open their account security settings and select **Check again** after setup. The requirement applies when entering this organization. Service accounts and organization API tokens don't sign in, so the requirement doesn't apply to them. See [Verified Domains & Auto-Join](/docs/ai/organization/domains/).

## Allow apps to read organization membership

On the organization's **Domains** page, an organization admin can turn on **Let apps read members' organization and teams** to allow apps built by the organization to request this information when someone signs in with Reflex. Each person consents before an app receives their role and teams. Switching it off withdraws access to that data without signing anyone out; a session that is already signed in can keep it for up to 30 minutes. See [User Authentication](/docs/ai/features/user-authentication/).
