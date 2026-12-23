---
tags: Organization
description: Give organization members access to specific Reflex projects and assign each person a project role.
---

# Managing Project Access

Use project roles to decide who can open a project and what they can do there. Grant access to a [team](/docs/ai/organization/teams/) when several people need the same role. Add a direct role for an individual exception.

Select the project in the switcher at the top of the sidebar, then choose **Project settings → Members**.

````md guide-frame
![Project members show their direct or team access, with the Purchasing team listed below.](/docs/platform-guides/access.png)

Check whether access comes from a direct role or a team before changing it.
````

## Who already has access

Some people have access without being added:

- **Organization admins** can open every project. They show an **Organization admin** badge in the member list, and their access can't be changed here because it comes from their organization role.
- **Team members** inherit the project role granted to their team.
- **Managers and members** otherwise have no access to a project until you add them directly.

## Adding members to a project

Select **Add member** to open the member picker. It lists organization members who do not already have a direct role. Members with team-inherited access can still appear so you can give them access that remains if they leave the team.

Choose one or more people, assign each a [project role](/docs/ai/organization/roles-and-permissions/), and confirm the count on the button, such as **Add 1 member** or **Add 2 members**.

````md guide-frame 512
![A selected organization member with the Editor role and the Add 1 member button.](/docs/platform-guides/add-project.png)

Confirm the project and role before selecting Add 1 member.
````

If the project requires approval, track the request in [Approvals](/docs/ai/organization/deployment-approvals/). The new role takes effect after approval.

````md guide-callout tip
### Can't find someone?

Confirm that they belong to the organization and do not already have a direct project role. If needed, an organization admin can add them from **Organization settings → Members**. See [Members & seats](/docs/ai/organization/members/).
````

## Adding a team to a project

Select **Add team**, choose the team and a project role, then confirm with **Add team**. Teams can use Viewer, Editor, or a custom role based on either of those levels. Every member of the team inherits that access.

Manage the team's members from **Teams** in the organization sidebar. Keep direct member assignments for exceptions that should not apply to the whole team.

## Changing a member's project role

Each member has a role dropdown next to their name. Pick a new role to change their access.

You can't change the following access here:

- **Your own role**, so you can't lock yourself out.
- **Organization admins**, whose access is inherited from the organization.
- **Team-inherited access**, which must be changed on the team assignment rather than the individual member.

Assigning project roles requires the project **Admin** role or organization admin.

## Viewing effective permissions

Select **View effective permissions** for a member to see their current permissions and where they come from. For example, someone with a direct Viewer role can still edit through a team with Editor access. Removing their direct assignment leaves that team access in place.

After changing a role or team assignment, reopen this view to confirm the intended permissions. If a change is still under review, check [Approvals](/docs/ai/organization/deployment-approvals/).

## Removing a member from a project

Select **Remove from project** for a directly assigned member and confirm. They lose that direct assignment but remain in the organization and keep access to their other projects.

If they still inherit access from an organization role or team, removing the direct assignment will not remove all project access. Check **View effective permissions** first.

To remove someone from the organization entirely, use the organization's Members tab instead (see [Members & seats](/docs/ai/organization/members/)).

````md guide-callout note
### Inviting teammates is an Enterprise feature

Collaborating with teammates on projects is part of the Enterprise plan. If you don't see the option to add members, [contact sales](https://reflex.dev/pricing/).
````

## Request temporary access

For initial access, open **Other projects** in the project list. When available, select **Request access**, pick a role, and select **Send request**. **Requested** means the decision is pending. If the project is hidden or requests are unavailable, ask an admin to add you.

For a temporary role change, open **Project settings → Members** and choose **Request access**. Select the **Role** and **For how long**, optionally explain the task, and select **Send request**. This option appears when the project allows temporary elevation and a higher role is available. The elevated role expires automatically at the end of the approved window.

## Related

- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — what each project role can do.
- [Teams](/docs/ai/organization/teams/) — grant project access to a group.
- [Custom roles](/docs/ai/organization/custom-roles/) — define a role with specific permissions.
