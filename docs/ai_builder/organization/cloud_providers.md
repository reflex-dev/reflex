---
tags: Organization
description: Connect Google Cloud projects to Reflex, verify deployer access, and manage where your team's apps run.
---

# Connect a Cloud Provider

Connect a Google Cloud project once so teammates can publish apps to Cloud Run from Reflex. Google bills compute to your project. Each app can use a different connection. Other apps can keep using Reflex-managed hosting.

If your organization already has a connection, go to [Deploy to a Cloud Provider](/docs/hosting/cloud-providers/). Anyone with permission to deploy an app can use an existing connection.

## Supported managed provider

Open the switcher at the top of the sidebar and choose **Organization settings → Cloud providers → Google Cloud**. Google Cloud is currently the only supported connection. The AWS and Azure tabs are disabled.

````md guide-frame
![Google Cloud setup in organization settings, with Copy agent setup and Connect GCP.](/docs/platform-guides/gcp-setup.png)

Use Copy agent setup for guided setup or run the script yourself before choosing Connect GCP.
````

Adding a connection requires the [Enterprise plan](https://reflex.dev/pricing/) and a deployment with connected cloud providers enabled. Organization admins and members with the [Manage cloud provider accounts](/docs/ai/organization/roles-and-permissions/#custom-organization-roles) permission can manage connections.

## Connecting Google Cloud

### Prepare the Google Cloud project

1. Choose a [Google Cloud project](https://console.cloud.google.com/home/dashboard) with billing enabled. Install the [Google Cloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk) and sign in with `gcloud auth login`. Use an account that can enable APIs, create service accounts and keys, and grant IAM roles in that project.
2. Set `GCP_PROJECT` to your Google Cloud **project ID**, for example `export GCP_PROJECT=my-gcp-project-id`. Run the setup script shown on the **Google Cloud** tab. **Copy agent setup** provides instructions for a coding agent to guide you through the same setup.
3. Keep the **project number** and the link printed by the script. The script also writes a private key to `reflex-build-deployer-key.json`. Keep this file out of your repository and paste its contents only into the connection form.

The script creates a Google Cloud service account named `reflex-build-deployer`. Reflex uses this identity to deploy and manage Cloud Run services, publish images to Artifact Registry, and read logs and metrics. Your running app can use a separate identity.

### Save the connection

Open the link printed by the script to prefill the project number, or select **Connect GCP**. Fill in the following fields.

| Field | What to enter |
| --- | --- |
| Service account key | The complete JSON from `reflex-build-deployer-key.json`. |
| Project number | The numeric value printed by the script. The setup script used the project ID, which is a different value. |
| Cloud Run region | The Google Cloud region where the apps should run, such as `us-central1`. |
| Artifact Registry repository | Optional. Enter a repository name to override the default. |
| Runtime service account | Optional. Enter the service account email your apps should run as. A blank field uses the project's default Compute Engine service account. The deployer needs `roles/iam.serviceAccountUser` on that identity. |

````md guide-frame 630
![Connect your GCP account form with the deployer key, project number, Cloud Run region, repository and runtime service account.](/docs/platform-guides/gcp-connect.png)

Enter the numeric project number here. The setup script takes the project ID.
````

Select **Connect**. Reflex validates the account before saving it. Resolve any validation errors shown in the form. After connecting, check the project, region, repository, and runtime service account under **Default connection**.

## Managing connections

Under **Connections**, select **Add connection** to configure another target. Give it a recognizable name, such as `eu-prod`. Teammates can select that name [when publishing an app](/docs/hosting/cloud-providers/#choosing-a-provider-at-deploy-time).

Open a connection's **…** menu to manage it.

- **Verify access** checks what the stored key can do. Review failed and skipped checks. A skipped check means Reflex could not confirm that permission.
- **Rotate key** replaces the deployer key within the same Google Cloud project. Paste the new JSON and select **Verify & rotate**. Wait for in-progress deployments to finish before revoking the old key in Google Cloud.
- **Edit settings** changes the runtime service account, ingress, VPC connector, or VPC egress. Select **Save settings**. Changes take effect on the next deployment. To target a different project, region, or repository, configure another connection.
- **Make default** changes which connection new apps use when they first deploy to Google Cloud. Existing apps keep their connections.

## Removing a connection

First check which apps depend on the connection. [Switch those apps to another provider](/docs/hosting/cloud-providers/#switching-providers) and redeploy them. Switching providers takes each app offline until you redeploy it.

- To remove one connection, open its **…** menu and select **Remove connection**. If it is the default, make another connection the default first.
- To remove **all** Google Cloud connections from the organization, choose **Disconnect Google Cloud**. Review the confirmation carefully, especially if you have multiple connections.

If Reflex lists apps that still depend on a connection, follow the message for each app. If cleanup is unconfirmed, select **Release** next to the app. You can also select **Retry release** in the app's [Provider row](/docs/hosting/cloud-providers/#switching-providers). **Delete app** applies to an app left behind by a deleted project. If provisioning is still settling, wait and retry the removal.

## Related

- [Deploy to a Cloud Provider](/docs/hosting/cloud-providers/) explains how to publish to a connected project and manage the live app.
- [Bring Your Own Cloud](/docs/hosting/bring-your-own-cloud/) compares managed deployments and standalone deployments with your local Google Cloud credentials.
