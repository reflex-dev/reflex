---
tags: Organization
description: Move a Reflex project to another organization, or move an app to another project, as your team's structure changes.
---

# Moving Projects & Apps

Transfer a project when the organization responsible for all its apps changes. To move one app and its threads between projects in the same organization, [move just that app](#moving-an-app-to-another-project).

## Moving a project to another organization

You can transfer a whole project, including its apps and settings, from one organization to another. This is useful when a project outgrows a personal organization or moves between teams.

Open **Project settings → General** and select **Move project**. Choose the destination organization and check the list of members who would lose access before confirming. Schedule the move for a quiet period. The project is briefly unavailable, and running work may stop.

If an app still holds Google Cloud resources, release them before moving the project. Switching the app to Reflex-managed hosting tears down its Google Cloud resources. Redeploy the app afterwards to bring it back online. If a previous release is unconfirmed, use **Retry release**.

### What you need

You need **Move projects between organizations** in both the current and destination organizations. Organization admins have this permission, and a [custom organization role](/docs/ai/organization/roles-and-permissions/#custom-organization-roles) can grant it.

### What happens to members

A project's members come from its current organization. When you move it, **members who aren't in the destination organization lose access.** Reflex lists those people before you confirm. To keep someone's access, add them to the destination organization first. After the move, select the destination organization, open **Project settings → Members**, and confirm the expected roles. Check any shared connections the apps need.

### Reverting a move

In **Project settings → General**, open **Move history**. Only the move that brought the project to its current organization can be reverted. Select **Revert**, review the access changes, and confirm with **Revert move**.

Members removed by the move regain their previous roles if they still belong to the original organization. People added in the destination lose access. Reflex also restores previous team and shared integration grants where the roles and integrations still exist.

## Moving an app to another project

You can move an app from one project to another **within the same organization**, for example to group it with related apps.

Open **Apps**, select the app, and go to **Settings**. Under **Move or delete**, find the **Project** row, select **Move app**, and pick the destination project. The app’s threads and secrets move with it. Review who can access the destination project before you confirm.

````md guide-frame 512
![Move supplier-dashboard to another project in the same organization.](/docs/platform-guides/move.png)

Check who can open the destination project. The app’s threads and secrets move with it.
````

Notes:

- You can only move an app within the same organization. To move it across organizations, move the whole project instead.
- You need permission to **create apps** in the destination project.
- Check which connections the app uses. Reconnect project-specific integrations in the destination project as needed. For an [organization connection](/docs/ai/features/integration-shortcut/#share-one-connection-across-projects), check access in the destination project and test the app with the shared credential.

## Related

- [Managing project access](/docs/ai/organization/project-access/) — add members to a project before moving it.
- [Members & seats](/docs/ai/organization/members/) — add people to the destination organization.
