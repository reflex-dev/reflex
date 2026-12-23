---
tags: Organization
description: Review a record of who did what in your Reflex organization and projects, with search, filtering, and CSV export.
---

# Audit Logs

Use the organization audit log to trace an action across projects or check a change to organization settings. Use a project's audit log when you already know which project to investigate. For example, start at the organization level to find who uploaded a file, then open the affected project's log to review related changes.

## The organization audit log

Open **Organization settings → Audit log** to see organization-wide activity, such as member and role changes, domain and single sign-on changes, and other administrative actions.

Each row shows the time, event, scope and actor. For example, a file upload shows who added the file and which project received it.

````md guide-callout note
### Who can view the audit log

Organization **Admins**, **Managers**, and anyone with the **View audit logs** permission can review the organization audit log.
````

### Finding an entry

1. Enter an event, actor, or project in the search field. For example, search for a project name to narrow the log before looking for a membership change.
2. Open **All events** and choose an event type. Check the event, scope, actor, and time against the change you expected.
3. Select **Refresh** to check for new activity or **Export CSV** to review the results outside Reflex.

## Project audit logs

Select a project, then open **Project settings → Audit log** to see activity in that project. Viewing it requires the **View audit log** permission, which comes with the project **Admin** role and can be added to a [custom role](/docs/ai/organization/custom-roles/).

## Retain, stream, and verify events

Where your deployment supports audit settings, organization admins and members with **Manage audit log retention and destinations** can set **Retention** on the organization audit log. Choose a retention period that covers the history you need.

Under **Streaming destinations**, choose **Add destination**, select the destination type, enter its name, endpoint and required credential, and use **Test** to check delivery. Streaming begins with new events. Removing a destination stops delivery to it, including pending deliveries.

Use **Verify now** under **Tamper evidence** to check the integrity of the recorded audit chain.

````md guide-frame
![The organization audit log with retention, streaming destinations and tamper evidence settings.](/docs/platform-guides/org-audit.png)

Check the retention period before looking for an older event.
````

## Related

- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — who can see each audit log.
- [Project approvals](/docs/ai/organization/deployment-approvals/) — checkpoints before deployments and protected membership changes run.
