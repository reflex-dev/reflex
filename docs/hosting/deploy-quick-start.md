# Deploy from the CLI

Use the Reflex CLI to publish a local app to your team's project. If you built the app in a thread, follow [Deploy App](/docs/ai/app-lifecycle/deploy-app/) to publish it from **Apps**. See the [Platform overview](/docs/platform/) for other hosting options.

## Quick Start

### Prerequisites

Run `reflex run` from your app directory and check that the app works locally. List the app's Python dependencies in `pyproject.toml` or `requirements.txt`. If you use pip and don't have either file, activate the app's virtual environment and run `python -m pip freeze > requirements.txt`. Review the generated file before deploying.

During an interactive deployment, the CLI can warn you if installed packages differ from `requirements.txt`. Press **Ctrl+C** to cancel and update the file if the app needs those packages.

### Authentication

Run the following command and sign in through the browser.

```bash
reflex login
```

### Find the Deploy Command

In Reflex, select the destination organization and project in the switcher at the top of the sidebar. Open **Search**, find **How to deploy**, and copy the command under **From the CLI**.

````md guide-frame 536
![The From the CLI card provides the deploy command with the selected project ID.](/docs/platform-guides/deploy.png)

Choose the destination project first so the command includes its ID.
````

With a project selected, the command includes its ID. You can also copy this ID from [Project settings → General](/docs/hosting/project-settings/).

### Deployment

Run the copied command from the directory where you ran `reflex run`. If you use this example, replace `<PROJECT_ID>` with the destination project's ID.

```bash
reflex deploy --project <PROJECT_ID>
```

Review the app name and destination before confirming the prompts. Wait for the CLI to confirm that the upload is complete before closing the terminal. Reflex continues building the app after the upload finishes.

If the project requires review, follow the request under [Approvals](/docs/ai/organization/deployment-approvals/). If it uses [deployment environments](/docs/ai/app-lifecycle/deployment-environments/), test the first stage before promoting the build.

### Verify the deployment

1. Return to the project, open **Apps**, and select your app.
2. Check the status on **Deployment**. When the app is running, open its URL and test it.
3. If the build fails, open **History**, select the deployment, and inspect **Build logs**. If the app starts but behaves unexpectedly, check its [runtime logs](/docs/hosting/logs/).

````md guide-frame
![Apps in list view with the Published filter and the order-tracker app.](/docs/platform-guides/apps-table.png)

Select the published app to check its deployment status and live URL.
````

Run `reflex deploy --help` or see the [Deploy Command Reference](/docs/hosting/cli/deploy/) and [CLI Reference](https://reflex.dev/docs/api-reference/cli/) for the available flags.

````md guide-card file-code
[Configure repeat deployments](/docs/hosting/config-file/)

Save your project, machine type, and region in a configuration file for the next deploy.
````
