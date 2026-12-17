# App Management

Open **Apps** in the project sidebar and select the app you want to manage. The controls depend on how you created the app.

| Task | App built in a thread | App deployed from the CLI |
| --- | --- | --- |
| Check the live URL and status | Production → Live now | Deployment |
| Review builds and roll back | Production → History | History |
| Inspect runtime output | Observability → Logs | Logs |
| Manage deployment stages | Production → Environments → Manage | Environments |
| Configure a domain | Production → Domains | Custom domain |
| Change machine size or regions | Production → Live now | Settings → Scale or Regions |
| Change environment variables | Secrets | Settings → Secrets |

See [Deploy App](/docs/ai/app-lifecycle/deploy-app/) to publish changes saved in a thread. For an app on your computer, follow [Deploy from the CLI](/docs/hosting/deploy-quick-start/).

## Deployment

For a CLI deployment, **Deployment** shows the live URL, status, current deployment, domains, backend URL, app preview, RAM, CPU, Reflex and Python versions, and regions.

````md guide-frame
![The CLI Deployment page with status, URLs, stop and pause controls, machine resources and regions.](/docs/platform-guides/cli.png)

Check the status and live URL before you pause or stop a deployment.
````

Use **Stop app** to take the app offline and **Start app** to restart its latest deployment. In **Production**, the equivalent actions are **Stop** and **Start**. Stopping an app takes all its environments offline, including production.

Where available, **Pause** turns off the backend and shows visitors a paused page. Use **Resume** to bring it back without redeploying. Apps that serve their own frontend cannot display a paused page.

Use the CLI to stop or start an app.

```text
reflex cloud apps stop [OPTIONS] [APP_ID]
reflex cloud apps start [OPTIONS] [APP_ID]
```

## Logs

Use **Logs** to search runtime output and filter by order, timezone, time range, and region. See [Logs](/docs/hosting/logs/) for dashboard filters and CLI commands. Use [Observability](/docs/ai/app-lifecycle/observability/) to review traffic, errors, and traces where available.

## History and Rollback

Every deployment appears under **History** with its deployment ID, state, actor, and timestamp. **Current** marks the deployment selected for an environment, even if the app is paused or stopped. If you see **All environments**, select the target stage before comparing deployment IDs.

````md guide-frame
![Deployment History with the current version and two older versions that can be rolled back.](/docs/platform-guides/history.png)

Find the Current marker, then compare earlier versions by deployment ID.
````

Select a deployment ID to open its detail page. It shows the deployment note, domains, backend URL, Reflex and Python versions, deployment statistics, and build logs.

### Roll back to a previous deployment

A rollback redeploys a previous deployment's stored image and makes it current without rebuilding from source:

1. Open **History**.
2. Find an earlier deployment with rollback enabled and choose **Roll back to this deployment**.
3. Review the **Current** and **Rollback target** deployment IDs in the confirmation dialog.
4. Select **Rollback**. The app briefly restarts while Reflex switches versions.

````md guide-frame 528
![Rollback confirmation with the current deployment and the proposed rollback target.](/docs/platform-guides/rollback.png)

Confirm that Rollback target is the version you want to restore.
````

Rollback requires permission to deploy. It is available only when Reflex still has a compatible image for the current hosting provider and hosting mode. Wait for any active deployment to finish first.

````md guide-callout note
### Projects with deployment approval

Rollback is disabled while **Require approval to deploy** is enabled. Deploy the desired version and submit it for approval.
````

You can also select **Rollback** from a historical deployment's detail page.

CLI equivalents:

```bash
reflex cloud apps history <APP_ID>
reflex cloud apps rollback <DEPLOYMENT_ID> --app-id <APP_ID>
reflex cloud apps build-logs <DEPLOYMENT_ID>
```

### Add deployment notes

Add a note at deploy time to make History easier to scan:

```bash
reflex deploy --description "Update checkout validation"
```

On a deployment detail page, select **Edit notes** next to **Notes** to update it. From the CLI, run:

```bash
reflex cloud apps describe <DEPLOYMENT_ID> \
    --app-id <APP_ID> \
    --description "Update checkout validation"
```

Pass an empty description to clear the note.

## Custom Domain

Choose **Add your domain** in the **Domains** row under **Production**, or open **Custom domain** for a CLI deployment. Copy the required DNS records and check verification. See [Custom Domains](/docs/hosting/custom-domains/).

## Settings

For a CLI deployment, open **Settings** to manage the app. Available pages depend on the features enabled for your organization.

- **General** includes the app name, description, hosting provider, app ID, and weekly traffic report setting.
- **Scale**: current CPU, memory, and VM type. See [Machine Types](/docs/hosting/machine-types/).
- **Regions**: current deployment regions and the option to add another region. See [Regions](/docs/hosting/regions/).
- **Secrets**: app environment variables and value locking. See [Secrets and Environment Variables](/docs/hosting/secrets-environment-vars/).
- **Danger**: permanent app deletion.

````md guide-frame
![General app settings and the Scale, Regions, Secrets and Danger navigation for a CLI deployment.](/docs/platform-guides/cli-settings.png)

Open General to check which provider currently hosts the app.
````

[Switching the hosting provider](/docs/hosting/cloud-providers/#switching-providers) stops the app on its current provider. Redeploy it after the switch to bring it up on the new provider.

For a CLI deployment, delete the app from **Settings → Danger** or use the CLI.

```bash
reflex cloud apps delete <APP_ID>
```

Deletion is permanent. Confirm the app ID before running the command.
