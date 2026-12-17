---
tags: Organization
description: Organize projects, share company context, and manage access and billing across your team.
---

# Organizations

```python exec
from reflex_docs.components.docpage.organization import organization_example
```

An **organization** is your company’s home in Reflex. Manage members, teams and billing here. Create a **project** for each group of people who need to work with the same data and company knowledge.

## How projects fit together

Acme has two projects. The Supply Chain team uses delivery records and a shared definition of “late” to answer questions, build a dashboard and run a weekly check. Customer Success has its own data and rules.

Expand a project to see what it contains. Select a resource to open its guide.

```python eval
organization_example()
```

```python test
def test_expand_customer_success(demo):
    policy = demo.get_by_role("link", name="Renewal policy")
    expect(policy).to_be_hidden()
    demo.get_by_text("Customer Success", exact=True).click()
    expect(policy).to_be_visible()
    expect(policy).to_have_attribute("href", "/docs/ai/features/knowledge/")
```

Joining Acme doesn’t automatically give someone access to both projects. Give buyers a [role in Supply Chain](/docs/ai/organization/project-access/) so they can work there. Organization admins can open every project.

## Where settings live

Open the switcher at the top of the sidebar. Choose **Organization settings** to manage the company or **Project settings** to manage the selected project. The options you see depend on your permissions.

| Organization level | Project level |
| --- | --- |
| Members, teams, seats, and provisioning | Which members and teams can open the project |
| Built-in and custom organization roles | Built-in and custom project roles |
| Service accounts | Project name and deletion |
| AI usage, compute, billing, and credits | Deployment environments |
| Verified domains and auto-join | Deployment and project-access approvals |
| Single sign-on (SSO) | Secrets and integrations |
| Connected cloud providers and integrations shared across projects | Project activity (audit log) |
| Organization-wide activity (audit log) | Apps and deployments |

## Creating an organization

Most teams need only one organization. Create a second when you want fully separate members, billing, and projects, for example to keep two companies or clients apart.

Open the switcher at the top of the sidebar. Select the **+** button beside **Organization** to create an organization, enter a name, and confirm.

````md guide-frame 512
![The Create a new organization dialog with a name and Create button.](/docs/platform-guides/new-org.png)

Choose a name your team will recognize in the organization switcher.
````

````md guide-callout note
### Creating organizations depends on your plan

If you don't see the option to create one, it isn't included in your current plan. [Contact sales](https://reflex.dev/pricing/) to learn more.
````

## Switching organizations

If you belong to more than one organization, open the switcher and select the organization you want to work in. The projects, members, billing, and settings you see always belong to the selected organization. If a project or teammate appears to be missing, check that the right organization is selected.

## Name and ID

In **Organization settings**, open **Settings** to find the organization name and ID.

- **Name**: the display name used throughout Reflex. Admins can change it at any time.
- **Organization ID**: a fixed identifier used by the CLI and API. You can copy it, but not change it.

## Leaving an organization

Choose **Leave organization** under **Settings**. If this is your only organization, join or create another one first. You immediately lose access to its projects and apps.

An organization must always have at least one admin. If you are the only admin, use **Hand off admin access** to promote another member before leaving. Review the new admin's identity and responsibilities before transferring control.

## Deleting an organization

Deleting an organization is permanent and removes every project inside it.

Open **Settings** in the organization sidebar and use **Delete organization**. You'll be asked to type the organization's name to confirm.

````md guide-callout warning
### You can't delete your only organization

Reflex won't delete an organization if it's the only one you belong to. Create or join another first.
````

## Plans

Verified domains, single sign-on, bring-your-own-cloud, and inviting teammates are Enterprise features, and your seat count depends on your plan. When a feature isn't part of your plan, Reflex shows a note with a link to [contact sales](https://reflex.dev/pricing/).

## In this section

Getting your team in:

- [Members & seats](/docs/ai/organization/members/) — add people and manage seats.
- [Teams](/docs/ai/organization/teams/) — group members and grant project access once.
- [Provisioning](/docs/ai/organization/provisioning/) — synchronize membership through SCIM.
- [Service accounts](/docs/ai/organization/service-accounts/) — give CI, scripts, and integrations an organization-owned identity.
- [Tokens](/docs/hosting/tokens/) — create organization-scoped credentials with limited project and resource access.
- [Verified domains & auto-join](/docs/ai/organization/domains/) — let teammates join by email domain.
- [Single sign-on (SSO)](/docs/ai/organization/sso/) — sign in through your identity provider.

Controlling access:

- [Roles & permissions](/docs/ai/organization/roles-and-permissions/) — compare organization and project roles.
- [Managing project access](/docs/ai/organization/project-access/) — add members to specific projects.
- [Custom project roles](/docs/ai/organization/custom-roles/) — define project access with the exact permissions you need.

Governing and organizing:

- [Usage](/docs/ai/organization/usage/) — review AI usage and compute resources.
- [Project approvals](/docs/ai/organization/deployment-approvals/) — require sign-off before deployments or project membership changes.
- [Audit logs](/docs/ai/organization/audit-logs/) — review who did what.
- [Moving projects & apps](/docs/ai/organization/moving-projects-and-apps/) — move work between projects and organizations.
- [Connect a cloud provider](/docs/ai/organization/cloud-providers/) — manage Google Cloud connections for your organization.

Use [Policies and Limits](/docs/ai/organization/policies-and-limits/) to set defaults for new projects, restrict deployment regions, and review organization security settings. Use [organization context](/docs/ai/features/knowledge/#organization-context) to share terminology across projects.
