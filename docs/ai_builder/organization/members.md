---
tags: Organization
description: Add people to a Reflex organization, manage invitations, and understand how seats are counted.
---

# Members & Seats

Invite someone to the organization first, then give them a project role directly or through a [team](/docs/ai/organization/teams/). For example, a new purchasing analyst can join as a **Member** and inherit **Viewer** access to the Supply Chain project through the Purchasing team.

Open the switcher at the top of the sidebar and choose **Organization settings → Members**. To grant someone access to just one project after they join, use [Project settings → Members](/docs/ai/organization/project-access/).

## Seats

Each member normally uses one **seat**. The member list identifies exempt accounts. A pending invitation also holds a seat until the person joins or you revoke it.

The Members tab shows how many seats are in use, such as *5 of 12 seats used*. When seats run out, remove a member, revoke an invitation, or add seats to your plan.

````md guide-frame
![Organization members, invitations, seat requests and the number of seats in use.](/docs/platform-guides/members.png)

Count pending invitations when checking how many seats are still available.
````

````md guide-callout note
### Seats and billing

Your seat count is part of your plan; see [Billing](/docs/hosting/billing/) to review or change it. If you're out of seats or don't see the option to add members, [contact sales](https://reflex.dev/pricing/).
````

## Adding a member

Select **Add member**, enter the person's email address, and choose an [organization role](/docs/ai/organization/roles-and-permissions/).

For a role with Member or Manager base access, optionally select projects and assign a role for each one. Confirm with **Add member**, then check the person's status in the list.

- If they already have a Reflex account, they're added right away.
- If they don't, Reflex emails them an invitation, and they join once they sign up.

````md guide-callout note
### Project access is optional

For non-admin organization roles, membership alone does not grant project access. Select projects while adding the member, or add them later from organization or project settings. If you leave every project unselected, the person joins the organization but cannot open a project. Organization admins inherit Admin access to every project. See [Managing project access](/docs/ai/organization/project-access/).
````

## Pending invitations

People who haven't joined yet appear as **Invited** in the member list. Each pending invitation holds a seat until it's accepted.

To withdraw an invitation, open the invitation’s actions menu and select **Revoke invitation**. You can re-invite the person later.

## Awaiting a seat

With [verified domains](/docs/ai/organization/domains/), people whose email matches your domain join automatically. If the organization is out of seats when that happens, their status is **Awaiting seat**.

Queued people hold no seat and have no access. When a seat frees up, select **Activate** to admit them.

## Changing a member's role

A member's **organization role** appears next to their name. Pick a new role from the dropdown to change it. See [Roles & permissions](/docs/ai/organization/roles-and-permissions/) for what each role can do.

Ask another organization admin to change your own role. If your organization requires SSO, keep at least one admin in [Break-glass exclusions](/docs/ai/organization/sso/#how-members-sign-in) when changing admin access.

## Adding a member to projects

Open the member’s actions menu and select **Manage projects**. Add or remove direct assignments, choose a role for each project, and select **Save changes**. Organization admins already have access to every project.

For groups that need the same access, add members to a [team](/docs/ai/organization/teams/) and grant the project role to the team instead.

Before adding a direct role, review the member's [effective permissions](/docs/ai/organization/project-access/#viewing-effective-permissions) to avoid duplicating access inherited from a team or organization role.

## Revoking active sessions

Open the member’s actions menu and select **Revoke sessions** when a member should be signed out everywhere in the organization, for example after a lost device or suspected account compromise. They keep their membership, roles, and API tokens and can sign in again. To review their tokens separately, select **API tokens** in the same menu.

## Removing a member

Open the member’s actions menu, select **Remove member**, and confirm. They lose access to the organization and all of its projects. You can add them back later.

## Maintaining an organization admin

An organization always needs at least one admin. If you are the only admin, Reflex prompts you to **Hand off admin access** before you can leave the organization. Promote a trusted member, confirm that they can administer the organization, and then leave if needed.

## Related

- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — what each role can do.
- [Managing project access](/docs/ai/organization/project-access/) — add members to projects.
- [Teams](/docs/ai/organization/teams/) — manage inherited project access for groups.
- [Provisioning](/docs/ai/organization/provisioning/) — synchronize membership through SCIM.
- [Verified domains & auto-join](/docs/ai/organization/domains/) — automatic joining by email domain.
