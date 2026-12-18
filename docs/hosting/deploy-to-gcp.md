# Deploy to GCP Cloud Run

Use `reflex cloud gcp-standalone --gcp` to deploy from your machine to [Cloud Run](https://cloud.google.com/run) using your own Google Cloud credentials. Google Cloud builds the image, stores it in Artifact Registry, and runs the service. Manage logs, revisions, scaling, and deletion directly in Google Cloud.

If you want to see the deployed app in Reflex and use its deployment history and rollback controls, [deploy through a connected Google Cloud project](/docs/hosting/cloud-providers/) instead.

## Prerequisites

- Sign in with `reflex login` using a Reflex account with access to an [Enterprise](https://reflex.dev/pricing/) organization.
- Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), Docker, and Bash. The Reflex CLI checks for all three on your `PATH`. Cloud Build builds the image remotely.
- Choose a Google Cloud project with billing enabled. Your Google Cloud identity needs permissions to enable APIs, build and push images, and deploy Cloud Run services.
- Include `pyproject.toml` and an up-to-date `uv.lock` in the source directory. The supplied Dockerfile installs production dependencies with `uv sync --frozen --no-dev`. Make sure the app can run with those dependencies.

Sign in to Google Cloud and verify the active account.

```bash
gcloud auth login
gcloud auth application-default login
gcloud auth list
```

## Quick start

From the app directory, run a preview. Replace `my-gcp-project-id` with the Google Cloud **project ID** and choose a service name. Use the ID even if you previously entered a numeric project number in the Reflex connection form.

```bash
reflex cloud gcp-standalone --gcp \
    --gcp-project my-gcp-project-id \
    --service-name my-reflex-app \
    --dry-run
```

The preview authenticates with Reflex, fetches the deployment files, and prints the script, Dockerfile, and Cloud Build configuration. It skips the build and deployment. If you include `--env` or `--envfile`, the preview also prints the values. Use sample values for a preview you plan to share.

````md guide-callout warning
### Decide who can invoke the service

**Standalone deployments allow unauthenticated requests by default.** For a service that should require Google Cloud authorization, add `--no-allow-unauthenticated` as shown below. Give intended callers Cloud Run invocation access. Omit that flag only when the service should accept unauthenticated traffic.
````

```bash
reflex cloud gcp-standalone --gcp \
    --gcp-project my-gcp-project-id \
    --service-name my-reflex-app \
    --no-allow-unauthenticated
```

Review the destination and script before confirming. Once deployment finishes, open the service in Google Cloud Run and check the latest revision, access settings, and service URL. Test it as an authorized caller. Deploying again with the same project, region, and service name updates that service.

Older scripts may use `reflex cloud deploy --gcp`. That command is deprecated. Use `reflex cloud gcp-standalone --gcp` for standalone deployments.

## Options

| Option | Default | Purpose |
| --- | --- | --- |
| `--gcp` | Required | Select Cloud Run. |
| `--gcp-project` | Required | Set the Google Cloud project ID. |
| `--region` | `us-central1` | Choose the Cloud Run region. |
| `--service-name` | `reflex-app` | Name the Cloud Run service. |
| `--ar-repo` | `reflex` | Choose the Artifact Registry repository. |
| `--version` | UTC timestamp | Tag the image. |
| `--cpu`, `--memory` | `1`, `1Gi` | Set CPU and memory per instance. |
| `--min-instances`, `--max-instances` | `1`, `100` | Choose the scaling range. Set the minimum to `0` to allow scaling to zero. |
| `--no-allow-unauthenticated` | Off | Require authorization to invoke the service. |
| `--service-account` | Project's default compute service account | Set the runtime service account email. The deployer needs `roles/iam.serviceAccountUser` on that account. |
| `--env`, `--envfile` | Omitted | Pass repeatable `KEY=value` pairs or an environment file. The file takes precedence. |
| `--source` | `.` | Set the app directory uploaded to Cloud Build. |
| `--token` | Saved Reflex credentials | Authenticate the request for the deployment files. |
| `--no-interactive` | Off | Skip the confirmation prompt. |
| `--dry-run` | Off | Preview generated files and commands. |
| `--loglevel` | `info` | Set log verbosity. |

## What gets created in your GCP project

The deploy script enables the Cloud Build, Cloud Run, and Artifact Registry APIs. It creates a Docker repository if necessary, submits a build, and deploys the resulting image to Cloud Run. The service listens on port `8080` with session affinity enabled.

## Set the session signing key

Set a stable `REFLEX_SECRET_KEY` so all instances and new revisions can verify the same browser session cookies. To persist application state across instances and revisions, configure a shared Redis store using `REFLEX_REDIS_URL`.

Store the signing key in [Secret Manager](https://cloud.google.com/run/docs/configuring/services/secrets). Enable the Secret Manager API in your project and create the secret once.

```bash
python -c "import secrets; print(secrets.token_hex(32), end='')" | \
    gcloud secrets create reflex-secret-key --project my-gcp-project-id --data-file=-
```

After the first deployment creates the Cloud Run service, grant **Secret Manager Secret Accessor** on this secret to the runtime service account. Use the account you passed to `--service-account` or, by default, the project's Compute Engine default service account (`PROJECT_NUMBER-compute@developer.gserviceaccount.com`). Then attach the secret to the existing service.

```bash
gcloud run services update my-reflex-app \
    --project my-gcp-project-id --region us-central1 \
    --update-secrets=REFLEX_SECRET_KEY=reflex-secret-key:1
```

Supplying environment variables with `--env` or `--envfile` replaces the service's environment variable list. Review the full list before deploying and verify the secret binding afterwards. See [Changing the key](/docs/api-routes/sessions/#changing-the-key) for key rotation.

## How the build runs

The CLI embeds a Dockerfile from Reflex in a temporary [Cloud Build configuration](https://cloud.google.com/build/docs/build-config-file-schema). Cloud Build writes the Dockerfile in its remote workspace, builds the image, and pushes it to Artifact Registry. Your local Dockerfile and source files stay unchanged.

The supplied image runs `uv sync --frozen --no-dev`, exports the frontend, and starts Reflex in production mode on a single port. An existing Dockerfile in your source directory does not customize this build. To use your own container build, see [Self Hosting](/docs/hosting/self-hosting/).

## Security model

The deploy script runs under your local Google Cloud identity. The CLI forwards a limited set of host variables to Bash, including selected Google Cloud, Docker, and proxy settings. Review the source directory before uploading it and keep private keys and credentials out of the build context. Use Secret Manager for sensitive values.

## Non-interactive use (CI)

Authenticate the runner with Google Cloud first. Supply a [Reflex token](/docs/hosting/tokens/) through the CI secret store and set the project and service explicitly. This example requires authorization to invoke the deployed service.

```bash
reflex cloud gcp-standalone --gcp \
    --gcp-project "$GCP_PROJECT_ID" \
    --service-name my-reflex-app \
    --token "$REFLEX_TOKEN" \
    --no-allow-unauthenticated \
    --no-interactive
```

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Reflex rejects the deployment file request with `403` | Check the signed-in account, organization, and Enterprise plan. |
| `UREQ_PROJECT_BILLING_NOT_FOUND` | Enable billing on the project named by `--gcp-project`. |
| Google Cloud rejects a project number | Use the string project ID, such as `my-app-123456`. |
| No active GCP account | Check `gcloud auth list` and sign in to the correct account. |
| The build fails at `uv sync` | Check that Cloud Build received the lockfile and that the app's runtime dependencies are in the production dependency set. |
| The app is missing from Reflex | Open the service in Google Cloud Run. Standalone deployments do not create an app in Reflex. |
