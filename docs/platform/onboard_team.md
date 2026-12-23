---
title: Onboard Your Team
description: Share a published dashboard with buyers, invite an analyst to the project, and check that they can use the same sample orders.
---

# Onboard your team

A buyer can use the [supplier dashboard](/docs/platform/first-thread/#make-an-app) without joining your project. An analyst who updates it needs [project access](#invite-collaborators) and permission to use the orders.

## Share an app with its users

On Enterprise, you can restrict who signs in. The app controls which records each person can see.

1. **Invite the buyer to the app**
   In **Apps**, open the dashboard and select **Auth**. [Add sign-in](/docs/ai/features/user-authentication/), set **Who can sign in** to **Invite only**, and add the buyer’s email.
2. **Publish the dashboard**
   Save the changes to main. Open **Production**, select [Publish](/docs/ai/app-lifecycle/deploy-app/), and complete any required [approvals](/docs/ai/organization/deployment-approvals/).
3. **Share the running app**
   In the **Domains** row, select **Copy link** and [send the link](/docs/ai/app-lifecycle/share-app/) to the buyer.

````md guide-callout success
### Check the buyer’s view

Ask the buyer to sign in and filter by **Birch**. They should see PO-104 under open orders and no late orders.
````

## Invite collaborators

An organization admin can invite a new analyst on Enterprise. Check [available seats](/docs/ai/organization/members/#seats) first. Pending invitations reserve seats.

1. **Add the analyst to your organization**
   Open the sidebar switcher and choose **Organization settings → Members → Add member**. Enter the analyst’s email and choose **Member**.
2. **Give them a project role**
   Under **Project access**, choose **Add a project**. Select the project with the [sample orders](/docs/platform/connect-data/#try-the-sample-orders) and choose [Editor](/docs/ai/organization/roles-and-permissions/#project-roles) so they can start threads and edit apps across the project.
3. **Confirm the invitation**
   Check the project and role, then select **Add member**. If the analyst appears as **Invited**, wait for them to join. Verify their role in **Project settings → Members** before granting file access. If access is pending, check **Approvals → Requests**.

````md guide-frame 512
![A new organization Member with Editor access to the Supply Chain project.](/docs/platform-guides/invite.png)

Check both roles before sending the invitation. This analyst can edit the Supply Chain project.
````

````md guide-accordion
### What if the analyst already belongs to the organization?

Open **Project settings → Members → Add member**, select the analyst and their role, then choose **Add 1 member**.

### How do I add a whole department?

Give a [team](/docs/ai/organization/teams/) a [project role](/docs/ai/organization/project-access/) so everyone in it inherits the same access. If approval rules block adding someone to the team, request access for that person from the project.
````

## Check the handoff

1. **Grant access to the orders**
   In **Data & integrations → Your integrations**, open **Uploaded file**. Beside `deliveries.csv`, choose **…** → [Manage access](/docs/ai/features/integration-shortcut/#manage-access). Give the analyst **Can use** and select **Done**.
2. **Have the analyst repeat the question**
   Ask them to open **Threads** in the same project, attach `deliveries.csv` via **+ → Use project data**, and [ask which suppliers missed the April target](/docs/platform/first-thread/#ask-about-your-data).
3. **Compare the results**
   Only Alder missed the target. PO-102 arrived three days late. Birch’s PO-103 was within the one-day allowance, and PO-104 is still open.

````md guide-accordion
### Why can’t the analyst find the file?

Check the analyst’s [effective permissions](/docs/ai/organization/project-access/#viewing-effective-permissions) and file access.

### Why do the totals differ?

Check that **Auto-enable** is on for [Delivery target](/docs/ai/features/knowledge/#project-knowledge) in **Knowledge**.
````
