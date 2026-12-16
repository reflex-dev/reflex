# Cloud Config File

Save deployment options in `cloud.yml` so teammates and CI jobs target the same app and project. The file applies to managed deployments with `reflex deploy`, including [connected Google Cloud projects](/docs/hosting/cloud-providers/).

## Create `cloud.yml`

Sign in with `reflex login` and run the following command in your app directory.

```bash
reflex cloud config
```

Reflex looks for an app matching the directory name. If it finds one, it can prefill the name, app ID, project ID, and description. Otherwise it starts with the directory name. Check the values before deploying. The command leaves an existing `cloud.yml` untouched.

## File structure

This example deploys an app to a Reflex-managed region. Replace the project ID with the value from **Project settings → General**. Keep the environment file outside source control.

```yaml
name: order-tracker
project: 12345678-1234-1234-1234-1234567890ab
description: 'Production deployment'
regions:
  sjc: 1
vmtype: c2m2
envfile: .env.production
```

````md guide-callout tip
### Choose which configuration file to use

You can also store the settings in `pyproject.toml` under `[tool.reflex-cloud]`. The CLI checks `cloud.yml` first. Use `reflex deploy --config PATH` to select a specific YAML file.
````

## Options reference

| Option | Purpose |
| --- | --- |
| `name` | App name. Use a recognizable name for each app in a project. |
| `appid` | ID of an existing app. Use this to select an exact deployment target. |
| `project` | Reflex project ID. |
| `description` | Note to display in the deployment history. |
| `regions` | Mapping of [region codes](/docs/hosting/regions/) for Reflex-managed hosting. |
| `vmtype` | [Machine type](/docs/hosting/machine-types/) for each instance. |
| `hostname` | App hostname. On the first Google Cloud deployment, a compatible hostname also names the Cloud Run service. |
| `envfile` | Local [environment file](/docs/hosting/secrets-environment-vars/) to load when deploying. |
| `packages` | Additional system packages for the app. |
| `include_db` | Include the local SQLite database. Defaults to `false`. |
| `strategy` | How to roll out the new version. |
| `provider` | Hosting provider, either `reflex-cloud` or `gcp`. |
| `gcp_connection` | Name of a Google Cloud connection in this organization. |
| `full_deploy` | Serve the frontend from Cloud Run alongside the backend. |

## Configuration details

### Projects

Use the **Reflex project ID** to distinguish projects with similar names. For an existing app, check that its `appid` belongs to the chosen project. To select a project by name from the CLI, pass `reflex deploy --project-name client-alpha`.

### Apt Packages

List any additional system packages the app requires. Use package names recognized by `apt`.

```yaml
packages:
  - procps
  - imagemagick
  - ffmpeg
```

### Include SQLite

To include a local SQLite database for an example app, set the following option.

```yaml
include_db: true
```

The bundled database is temporary. Use a separate database service for data that must survive a restart or deployment.

### Strategy

Use `immediate` to deploy at once, `rolling` to replace instances in stages, `bluegreen` to switch between two versions, or `canary` to check an initial instance before replacing the rest. If you omit the setting, Reflex uses the app's last strategy or `immediate` for a new app.

```yaml
strategy: immediate
```

### Google Cloud

For an Enterprise organization with a [connected Google Cloud project](/docs/ai/organization/cloud-providers/), set `provider` to `gcp`. Choose a connection from **Organization settings → Cloud providers** or run `reflex cloud providers connections` to list names.

```yaml
provider: gcp
gcp_connection: eu-prod
```

Omitting `gcp_connection` keeps an existing app on its current connection. The first deployment uses the organization's default unless you choose another. After deployment, [switch providers](/docs/hosting/cloud-providers/#switching-providers) before moving the app to a different connection.

The connection supplies the region, so the CLI ignores `regions`. The `vmtype` sets CPU and memory limits for each Cloud Run instance. On the first deployment to Google Cloud, a valid `hostname` also becomes the Cloud Run service name. Use up to 49 lowercase letters, digits, and hyphens, starting with a letter and ending with a letter or digit. If the name is unusable, Reflex generates one from the app name.

### Full deploy

By default, Reflex serves the frontend from its CDN. To serve both the frontend and backend from Cloud Run on the same origin, enable `full_deploy`.

```yaml
provider: gcp
full_deploy: true
```

This mode requires a connected Google Cloud project and is incompatible with custom domains and multiple deployment environments. Omit `full_deploy` to preserve the current hosting mode or set it to `false` to return to the CDN.

**Changing hosting mode stops the running app.** Redeploy to bring it back online. Earlier images built for the previous mode cannot be used for rollback in the new mode.

## Multi-Environment Setup

Use separate files when you want **separate apps** for development, staging, and production. To promote a single build through multiple stages of the same app, see [Deployment Environments](/docs/ai/app-lifecycle/deployment-environments/).

**Development (`cloud-dev.yml`)**
```yaml
name: myapp-dev
description: 'Development environment'
vmtype: c1m1
envfile: .env.development
```

**Staging (`cloud-staging.yml`)**
```yaml
name: myapp-staging
description: 'Staging environment'
regions:
  sjc: 1
vmtype: c2m2
envfile: .env.staging
```

**Production (`cloud-prod.yml`)**
```yaml
name: myapp-production
description: 'Production environment'
regions:
  sjc: 1
  lhr: 1
vmtype: c4m4
hostname: myapp
envfile: .env.production
```

Select the file for the app you intend to deploy.

```bash
# Use default cloud.yml
reflex deploy

# Use specific configuration file
reflex deploy --config cloud-prod.yml
reflex deploy --config cloud-staging.yml
```
