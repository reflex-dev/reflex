---
tags: Organization
description: Create custom project roles with a base access level and the specific permissions your team needs.
---

# Custom Project Roles

The built-in project roles (Viewer, Editor, and Admin) cover most cases, but sometimes you need something in between: a contractor who can build apps but not manage secrets, or a reviewer who can approve deployments or project access changes without editing. A **custom project role** defines that combination.

Project admins can create roles under **Project settings → Roles**. Open the switcher at the top of the sidebar to reach project settings.

Custom organization roles use a separate set of permissions. Choose Member, Manager, or Admin as the base and add organization permissions such as creating projects, managing billing, or viewing audit logs. See [Organization roles](/docs/ai/organization/roles-and-permissions/#custom-organization-roles).

````md guide-callout note
### Custom roles require collaboration

Custom roles matter once you have teammates on a project. Inviting teammates is an Enterprise feature; see [Managing project access](/docs/ai/organization/project-access/).
````

## Create a custom role

Select **New role**, then define:

1. **Role name**: a label your team will recognize, such as *Support lead* or *Release manager*.
2. **Base access**: Viewer, Editor, or Admin. The role includes everything that level can do.
3. **Additional permissions**: individual abilities to add on top of the base level.

For example, to let a release reviewer approve a deployment without editing its code, choose **Viewer** as the base and add **Approve deployments** under **Approvals**. Review the included permissions and select **Create role**.

````md guide-callout note
### Roles assigned to teams cannot be based on Admin

Teams can use custom roles based on Viewer or Editor. Assign the built-in Admin role directly to a person when they need full project control.
````

Checked, disabled permissions come with the base level. To remove one, choose a lower base level and add back only the permissions you need.

### The permissions you can add

| Group | Permission | What it allows |
| --- | --- | --- |
| **Project** | Create apps | Add new apps to the project |
| | Create threads | Start new Build chats in the project |
| | Rename projects | Change the project's name |
| | Delete projects | Permanently delete the project |
| **Secrets & integrations** | Manage integrations | Connect and configure integrations |
| | View secret names | See which secrets exist (names only) |
| | Reveal secret values | See the value of a secret |
| | Edit secrets | Add, change, and remove secrets |
| **Apps** | Edit generated code | Modify an app's code |
| | Deploy apps | Publish an app |
| | Start apps | Start an app |
| | Stop apps | Take an app offline |
| | Delete apps | Permanently remove an app |
| | Manage app domains | Configure custom domains |
| | Change app visibility | Change who can open an app |
| | Push to the connected repository | Send code changes to the linked repository |
| | Resize the build sandbox | Adjust the resources available for development |
| | Edit an app's integrations | Configure the connections an app uses |
| **Approvals** | Approve deployments | Approve or reject deployments that need sign-off |
| | Approve project changes | Approve or reject member additions, removals, role changes, and team access grants |
| | Set the approval policy | Configure review requirements and project environment settings |
| **Activity** | View audit log | See the project's activity history |

````md guide-callout tip
### Some permissions come as a set

Revealing or editing secret values requires seeing the secret names, so turning on **Reveal secret values** or **Edit secrets** also includes **View secret names**.
````

## Permissions you can't delegate

Two abilities require **Admin** base access. You cannot add them to a Viewer or Editor role.

- **Managing members** (adding people and changing their roles)
- **Managing roles** (creating and editing roles)

Give Admin access only to people who should control project membership and roles. To delegate organization billing, use an [organization role](/docs/ai/organization/roles-and-permissions/).

## Assigning a custom role

A custom role appears in the role dropdown on the project's **Members** page. Assign it directly to a member or, when it is based on Viewer or Editor, to a [team](/docs/ai/organization/teams/). Open [View effective permissions](/docs/ai/organization/project-access/#viewing-effective-permissions) for an assigned member to check the result. A reviewer may already have editing rights from another team.

## Editing and deleting roles

In **Project settings → Roles**, open the role's actions menu and select **Edit** to change its name or permissions. The preview shows which capabilities will be added or removed and identifies the directly assigned members and teams affected.

Selecting **Save role** updates access for everyone who holds the role, including every member of an assigned team. A role held by a team cannot be changed to the Admin base level; reassign the team first.

To **delete** a custom role, first reassign every member and team using it. Reflex will not delete a role while a direct member or team assignment remains.

## Related

- [Managing project access](/docs/ai/organization/project-access/) — assign a role to members.
- [Teams](/docs/ai/organization/teams/) — assign a role once for a group.
- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — how the built-in roles are made up.
