---
tags: Organization
description: How Reflex roles and permissions work at the organization and project level, and which role to give each person.
---

# Roles & Permissions

Roles decide what each person can do. Reflex has two levels of roles:

- **Organization roles** apply across the whole organization: creating projects, viewing audit activity, managing billing, and administering the organization.
- **Project roles** apply within a single project: building apps, editing secrets, and approving protected actions. They can be assigned directly to a member or inherited through a team.

For example, a team lead can be a **Manager** in the organization, an **Editor** on the project they maintain, and a **Viewer** on another project. Organization admins automatically receive Admin access to every project.

## Built-in organization roles

Every member has one organization role.

| | **Member** | **Manager** | **Admin** |
| --- | :---: | :---: | :---: |
| Belong to the organization and use the projects they're added to | ✓ | ✓ | ✓ |
| Create new projects | | ✓ | ✓ |
| View the organization audit log | | ✓ | ✓ |
| Add and remove members, change roles | | | ✓ |
| Rename or delete the organization | | | ✓ |
| Manage billing, seats, and credits | | | ✓ |
| Verify domains and configure single sign-on | | | ✓ |
| Connect cloud providers | | | ✓ |
| Automatically an **Admin** of every project | | | ✓ |

- **Member**: has access only to the projects they're added to, with the project role they're given there.
- **Manager**: a member who can also create projects and view organization audit activity. Suited to team leads who don't manage people or billing.
- **Admin**: manages members and billing, and is an admin of every project in the organization.

Manage these roles under **Organization settings → Roles**.

### Custom organization roles

In **Organization settings → Roles**, select **New role**. Choose **Member**, **Manager**, or **Admin** as the base access level. The role includes every permission that comes with its base. Pick the lowest level that fits and add permissions as needed.

| Group | Permissions you can add |
| --- | --- |
| Organization | Create projects, move projects between organizations, manage project defaults and quotas, manage organization context, manage cloud provider accounts, and re-own organization integrations |
| Billing | Manage billing |
| Activity | View audit logs and manage audit log retention and destinations |

For example, give a billing manager **Member** access and **Manage billing**. They can manage billing without receiving Admin access to every project. Choosing the **Admin** base grants full organization admin access.

## Project roles

When you add a member or [team](/docs/ai/organization/teams/) to a project, you assign a **project role**. Reflex has three built-in roles, plus [custom roles](/docs/ai/organization/custom-roles/) for cases the built-ins don't cover.

````md guide-frame
![Project Roles lists Admin, Editor and Viewer with the access each role grants.](/docs/platform-guides/roles.png)

Compare the built-in roles before granting access across the project.
````

Team assignments have additional role restrictions. See [Adding a team to a project](/docs/ai/organization/project-access/#adding-a-team-to-a-project).

| | **Viewer** | **Editor** | **Admin** |
| --- | :---: | :---: | :---: |
| View the project, its apps, and activity | ✓ | ✓ | ✓ |
| Create apps | | ✓ | ✓ |
| Create threads in Build | | ✓ | ✓ |
| Edit code and app integrations | | ✓ | ✓ |
| Deploy, start, stop, and delete apps | | ✓ | ✓ |
| Manage app domains and change visibility | | ✓ | ✓ |
| Push to the connected repository and resize the build sandbox | | ✓ | ✓ |
| View project secret names | | ✓ | ✓ |
| Reveal project secret values | | | ✓ |
| Add and edit project secrets | | | ✓ |
| Manage integrations | | | ✓ |
| Approve deployments | | | ✓ |
| Approve project changes | | | ✓ |
| Set the approval policy | | | ✓ |
| View the project audit log | | | ✓ |
| Rename the project | | | ✓ |
| Delete the project | | | ✓ |
| Add and remove project members, assign roles | | | ✓ |
| Create and edit custom roles | | | ✓ |

- **Viewer**: read-only. Can see the project and its apps but can't edit, deploy, or reveal secret values.
- **Editor**: creates and edits apps, works in Build, and manages app secrets. Can see that project secrets exist but not reveal their values.
- **Admin**: full control of the project, including members, roles, integrations, secrets, approval policies, and deletion.

## Service-account roles

[Service accounts](/docs/ai/organization/service-accounts/) can have the organization Member or Manager role, but never organization Admin. Grant their project access separately from **Manage → Project access**, where they can receive Viewer, Editor, or Admin.

Use the lowest organization and project roles required by the automation.

## How the two levels combine

A person's effective access to a project can combine their organization role, team assignments, and a directly assigned project role:

- **Organization admins** are admins of every project automatically; you don't add them.
- **Managers and members** have no project access until they receive a direct project role or inherit one through a team. See [Managing project access](/docs/ai/organization/project-access/).
- **Team assignments** grant the team's project role to every member of that team.
- Changing a direct project role leaves the organization role unchanged. Promoting someone to organization Admin adds inherited access across all projects.

For instructions on reviewing direct and inherited access, see [Viewing effective permissions](/docs/ai/organization/project-access/#viewing-effective-permissions).

## Choosing a role

Guidelines for most teams:

- Give organization **Admin** only to the few people who manage the team and its billing.
- Use **Manager** for team leads who create projects but shouldn't manage people or billing.
- Keep most people as **Member** and control their access project by project.
- Use a custom organization role when someone needs only project creation, billing management, or audit-log access.
- Use [teams](/docs/ai/organization/teams/) when the same group needs consistent access, and reserve direct assignments for exceptions.
- Within a project, give **Editor** to people who create and publish apps. Reserve **Admin** for project owners and **Viewer** for people who only need to view.
- When a built-in project role is close but not exact, create a [custom role](/docs/ai/organization/custom-roles/) rather than over-granting Admin.

## Custom permissions at each level

For an organization role, start with Member, Manager, or Admin. For a project role, start with Viewer, Editor, or Admin. Choose the lowest base level that covers the work, then add the individual permissions you need. See [Custom project roles](/docs/ai/organization/custom-roles/) for the complete project permission list and setup steps.

## Related

- [Managing project access](/docs/ai/organization/project-access/) — add members to a project and assign roles.
- [Teams](/docs/ai/organization/teams/) — group members and grant inherited project access.
- [Custom project roles](/docs/ai/organization/custom-roles/) — define a project role with specific permissions.
