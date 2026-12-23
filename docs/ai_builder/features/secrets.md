---
tags: Platform
description: Store project and app credentials securely, control their scope, and update or remove them without exposing their values.
---

# Secrets

Store API keys, tokens, database URLs, and other sensitive configuration in **Secrets** instead of prompts or source files. Apps receive the values as environment variables at runtime.

## Choose the scope

- **Project secrets** are available to the project's apps. Open the project switcher at the top of the sidebar, choose **Developer tools**, then select **Secrets**.
- **App secrets** apply only to one app. Open **Apps**, choose the app, then select **Secrets**. To work on secrets within a thread, open **+** in the workspace and choose **Secrets**.

If an app secret and project secret use the same name, the app value overrides the project value for that app. Use project scope for shared development credentials and app scope for values that must differ between apps.

Integration credentials belong in the integration form rather than either general secret scope.

````md guide-frame 960
![Project Secrets has Raw editor, Import and Add new variable.](/docs/platform-guides/secrets.png)

Use Add new variable for one project secret or Raw editor for several.
````

## Add a secret

Use a descriptive name such as `STRIPE_SECRET_KEY`. The controls depend on where you add the secret.

- **On the app page**, select **Add secret**. Enter a name and value or paste a `.env` file. Select **Save**.
- **In project secrets or a thread**, select **Add new variable** (**Add** on smaller screens). In **Add environment variables**, enter the name and value and select **Save secrets**.

````md guide-frame 512
![Add secrets for a single app with an example key and the Save button.](/docs/platform-guides/new-secret.png)

Check the app name and key before saving the secret.
````

For a published app, select **Restart the app now** in the app's secret dialog to apply the change immediately, if your role allows it. Otherwise, the published app keeps its current values until you publish again.

Tell the agent to read the variable by name without including its value:

```text prompt
Use the STRIPE_SECRET_KEY environment variable for server-side Stripe calls. Do not expose it in client-side code or logs.
```

Backend Python code can read it with `os.environ`:

```python
import os

stripe_secret_key = os.environ["STRIPE_SECRET_KEY"]
```

Do not read a secret in browser-executed code or send it to the frontend.

## Add or update several secrets

To add several values at once, paste the contents of a `.env` file into **Add environment variables** and review the names before saving.

To copy existing values in project secrets or a thread, select **Import**, choose a source project or app, and select the keys to import. Review which keys will be overwritten. Other keys in the destination stay unchanged.

In project secrets or a thread, open **Raw editor** to replace the entire set. On the app page, open **More secret actions** and choose **Edit as .env**. Enter one `NAME=VALUE` pair per line.

```text
DATABASE_URL=postgresql://user:pass@host:5432/db
STRIPE_SECRET_KEY=sk_test_xxxxx
OPENAI_API_KEY=sk-xxxxxx
```

````md guide-frame 512
![Manage project variables in the raw editor with one example key and value per line.](/docs/platform-guides/raw.png)

Enter one project variable per line as a key and value separated by an equals sign.
````

Both editors replace the complete set of secrets for the selected scope. Review every line before saving. Removing a line deletes that variable from the scope.

## Edit, rotate, or delete a secret

Open a secret's action menu:

- Select **Edit** to replace its value. Replacing a value is the normal way to rotate a credential.
- Select **Delete** to remove it from the current scope. Check which apps use it first because deletion can break authentication or external-service calls.

Where the secret store supports versioning, open **History** in project secrets and select **Restore** on a previous version. Restoring writes the earlier set as a new version. It cannot reactivate a credential revoked at its provider.

Published apps keep the previous value until you restart or republish them. After rotating or deleting a secret, restart or republish each affected app. Test the apps and automations before revoking the old credential at its provider.

## Permissions

Project permissions independently control who can see secret names, reveal values, and edit secrets. Use the lowest access needed and review [Roles & permissions](/docs/ai/organization/roles-and-permissions/) before sharing a project.

## Related

- [Call an External API](/docs/ai/apis/) — use a credential in a server-side API request.
- [Custom Integration](/docs/ai/features/integration-shortcut/#custom-integration) — store credentials with reusable service instructions.
- [Secrets and Environment Variables](/docs/hosting/secrets-environment-vars/) — configure values for a deployed app.
