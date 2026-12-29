# Bring Your Own Cloud

You can run a Reflex app on Cloud Run in your own Google Cloud project. Choose who should manage releases, logs, and infrastructure before your first deployment. Both options require the [Enterprise plan](https://reflex.dev/pricing/), and Google bills your project for the resources you use.

## Deployment targets

| | Connected Google Cloud | Standalone Cloud Run |
| --- | --- | --- |
| Best for | Teams that publish from Reflex or the CLI | Teams that operate their own Cloud Run services |
| Credentials | A deployer account connected to your Reflex organization | The Google Cloud identity signed in to your local `gcloud` CLI |
| Deploy from | **Apps → Production** or `reflex deploy --provider gcp` | `reflex cloud gcp-standalone --gcp --gcp-project <GCP_PROJECT_ID>` |
| Manage releases and logs | The app in Reflex | The service in Google Cloud |
| Frontend | Reflex CDN by default, with an option to serve it from Cloud Run | Cloud Run serves the frontend and backend together |

Google Cloud is the supported target for these commands. For AWS, Azure, or another environment your team operates, see [Self Hosting](/docs/hosting/self-hosting/).

## Before you deploy

**For a connected project**, ask an organization admin or someone with **Manage cloud provider accounts** to [connect Google Cloud](/docs/ai/organization/cloud-providers/). If a connection already exists, you can use it with permission to deploy your app.

**For a standalone service**, sign in to Reflex and Google Cloud. Install `gcloud`, Docker, and Bash. Check that your Google Cloud project has billing enabled and that your identity can build and deploy the service. See the [standalone prerequisites](/docs/hosting/deploy-to-gcp/#prerequisites).

## Run the deployment

````md guide-tabs Select how to deploy to Google Cloud
### Use a connection

From a thread, save your changes to main. In **Apps**, select the app and open **Production**. Choose **Publish**, then select **Google Cloud**. For a local app, run the following command with your **Reflex project ID**.

```bash
reflex deploy --project <REFLEX_PROJECT_ID> --provider gcp
```

The connection determines which Google Cloud project and region receive the app. See [Deploy to a Cloud Provider](/docs/hosting/cloud-providers/) to choose a named connection or switch providers.

### Use your own Google Cloud credentials

From your app directory, preview the build and deployment using your **Google Cloud project ID**.

```bash
reflex cloud gcp-standalone --gcp --gcp-project <GCP_PROJECT_ID> --dry-run
```

Review the service name, region, and access settings. Standalone services allow unauthenticated requests by default. Follow [Deploy to GCP Cloud Run](/docs/hosting/deploy-to-gcp/) to choose access settings and deploy. The resulting service is managed in Google Cloud and has no deployment record under **Apps** in Reflex.
````
