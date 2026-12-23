# Project Settings

Open the switcher at the top of the sidebar, check the selected project, and choose **Project settings**. The pages you see depend on your permissions.

| Page | What you can do |
| --- | --- |
| General | Find the project ID, rename the project, or move it to another organization. |
| [Members](/docs/ai/organization/project-access/) | Grant project access to people and teams and review inherited permissions. |
| [Roles](/docs/ai/organization/custom-roles/) | Define the permissions that come with a custom project role. |
| [Environments](/docs/ai/app-lifecycle/deployment-environments/) | Apply a deployment pipeline to apps in this project. |
| [Audit log](/docs/ai/organization/audit-logs/) | Review changes made in this project. |

To configure review policies, return to the project and open [Approvals](/docs/ai/organization/deployment-approvals/). For [project secrets](/docs/hosting/secrets-environment-vars/), open **Developer tools → Secrets**.

## General information

The General page shows the project name and ID. Use the ID when a CLI command, API request, or support conversation needs to identify the exact project.

Project admins and members with **Rename projects** can change **Name** and select **Save**. The project ID stays the same.

## Organization

Every project belongs to an organization. Moving a project can change who inherits access and which organization-level settings apply.

Review [Moving Projects & Apps](/docs/ai/organization/moving-projects-and-apps/) before moving a project.

## Leave a project

To give up your own access, choose **Leave project** in **General** and confirm with **Leave this project**. Other members keep their access. If the action is unavailable, check whether you inherit access through the organization or a team.

## Delete a project

````md guide-callout warning
### Deleting a project permanently removes its apps and deployments

Before you confirm, check what the project contains.

1. Confirm that you selected the correct project.
2. Preserve any source, deployment information, or configuration you still need.
3. Review the members and teams that will lose access.
````

When you no longer need the project, select **Delete project** in **General**. Check the name in the confirmation and choose **Delete this project** only if you intend to remove it for everyone.
