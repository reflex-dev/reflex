# Cloud Providers

Publish an app to a Google Cloud project connected to your Reflex organization. The backend runs on Cloud Run, Google bills your project for compute, and Reflex manages deployments, logs, scaling, and history. By default, Reflex serves the frontend from its CDN. You can also serve it from Cloud Run alongside the backend.

## Connecting Google Cloud

Managed Google Cloud deployments require the [Enterprise plan](https://reflex.dev/pricing/) and a connection under **Organization settings → Cloud providers**. An organization admin or a member with **Manage cloud provider accounts** can [connect a Google Cloud project](/docs/ai/organization/cloud-providers/). Once connected, anyone with permission to deploy the app can select that target.

To deploy with your own `gcloud` credentials and manage the service directly in Google Cloud, use the [standalone Cloud Run guide](/docs/hosting/deploy-to-gcp/).

## Choosing a provider at deploy time

````md guide-tabs Deploy using a connected Google Cloud project
### Publish from an app

1. Save your changes to main. Open **Apps**, select the app, and open **Production**. Choose **Publish** or **Republish**.
2. Under **Hosting providers**, choose **Google Cloud**. If the organization has several connections, choose the **Google Cloud connection** and check its region. The default connection is selected for a new app.
3. Review the optional **Cloud Run service name** and choose a **VM Size** for each instance's CPU and memory. Enable **Host the frontend on the provider too** if you want Cloud Run to serve the entire app. Check the [custom domain and environment restrictions](/docs/hosting/config-file/#full-deploy) first.
4. Check the app's **Secrets**. Select **Publish to Google Cloud** or, when review is required, **Submit for approval**. Track the request under [Approvals](/docs/ai/organization/deployment-approvals/).

Check the connection and Cloud Run service name before publishing. To change either setting after deployment, [switch the app off Google Cloud](#switching-providers) and then back to Google Cloud.

### Deploy from the CLI

From the app directory, sign in with `reflex login`. Check that your organization can deploy to Google Cloud and list the available connections.

```bash
reflex cloud providers status
reflex cloud providers connections
```

Run `reflex deploy` and select `gcp` when prompted, or specify the provider directly. In this example, replace `<PROJECT_ID>` with the **Reflex project ID** from **Project settings → General**.

```bash
reflex deploy --project <PROJECT_ID> --provider gcp
```

To select a named connection for the first deployment, pass its name. Replace `eu-prod` with a name from the connections list.

```bash
reflex deploy --project <PROJECT_ID> --provider gcp --gcp-connection eu-prod
```

On the first deployment to Google Cloud, Reflex uses a valid `--hostname` as the Cloud Run service name. Otherwise, Reflex generates a service name from the app name.

Reflex rejects a different `--gcp-connection` while the app has a live deployment on Google Cloud. [Switch providers](#switching-providers) before changing connections.

If you omit `--gcp-connection`, the app keeps its existing connection or uses the organization's default on its first Google Cloud deployment. You can save the same choices in [`cloud.yml`](/docs/hosting/config-file/#google-cloud).

```yaml
provider: gcp
gcp_connection: eu-prod
```
````

## What runs where

| Setting | Reflex-managed hosting | Connected Google Cloud |
| --- | --- | --- |
| Provider | `--provider reflex-cloud` | `--provider gcp` |
| Backend | Reflex-managed infrastructure | Cloud Run in the connected project |
| Frontend | Reflex CDN | Reflex CDN by default, or Cloud Run with `--full-deploy` |
| Region | Choose with `--region` | Set by the connection. The CLI ignores `--region`. |
| CPU and memory | Choose with `--vmtype` | `--vmtype` sets Cloud Run CPU and memory limits per instance. |

For Cloud Run, set `--min-instances` to keep a minimum number of instances warm and `--max-instances` to cap scaling. Omit the flags to keep the existing settings. If the CLI applies new bounds and the deployment fails, the next deployment still uses the new bounds.

In **Apps**, use **Production → Live now → Instances** for an app built in a thread or **Settings → Scale → Instance bounds** for a CLI deployment.

## Switching providers

````md guide-callout warning
### Plan for downtime

Switching providers stops the app and removes its resources from the old provider. The app stays offline until the next deployment succeeds.
````

- For an app built in a thread, open **Production → Live now** and find **Provider**.
- For a CLI deployment, open **Settings → General** and find **Provider**.

In the **Provider** row, choose the other hosting option. Review the destination, confirm with **Switch and stop app**, then redeploy. If Reflex couldn't confirm cleanup, use **Retry release** before moving the app back.

From the CLI, you can switch and redeploy in one command by passing the destination provider to `reflex deploy`. This example moves an existing app back to Reflex-managed hosting.

```bash
reflex deploy --app-id <APP_ID> --provider reflex-cloud
```

Changing whether Cloud Run also serves the frontend stops a deployed app as well. Redeploy it in the new hosting mode. For [rollback](/docs/hosting/app-management/#roll-back-to-a-previous-deployment), choose a deployment with an image compatible with the current provider and hosting mode.
