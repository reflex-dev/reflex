# Secrets and Environment Variables

Use environment variables for API keys, database URLs, tokens, and other values that must not be committed to source control.

```python exec
import reflex as rx
```

## Project Secrets

Open **Developer tools → Secrets** in the project to add, edit, or remove project-level values. Access is controlled by project permissions:

- **View secret names** allows a member to see which variables exist.
- **Reveal secret values** allows reading stored values.
- **Edit secrets** allows adding and changing values.

From a thread, use the **+** menu in the workspace and open **Secrets** to manage values for that app only. An app-level secret overrides a project secret with the same name. Store credentials in Secrets or an integration form, never in a prompt or source file.

## Hosted App Secrets

Open **Apps** and select your app. For an app built in a thread, open **Secrets**. For a CLI deployment, open **Settings → Secrets**.

- Choose **Add secret** to enter individual names and values or paste a `.env` file.
- To update one value, find its name in the list and edit that secret.
- To replace the entire set, open **More secret actions → Edit as .env**. Review every line before saving. Removing a line deletes that secret.
- Select **Restart the app now** to apply changes immediately when available. Otherwise the published app keeps its current values until you publish again.

Choose **Lock values** from the same actions menu to leave names visible and prevent anyone from viewing, changing, or deleting the values. The app keeps using them. Someone with permission to edit the app's secrets can select **Unlock** to make changes.

Keep values hidden in screenshots and support requests.

## Deploy with an Environment File

Pass a local environment file to the CLI:

```bash
reflex deploy --project <project-id> --envfile .env
```

Or pass an individual value:

```bash
reflex deploy --project <project-id> --env OPENAI_API_KEY=<value>
```

Repeat `--env` for multiple values. When you supply `--envfile`, the CLI uses the file's assignments and discards the list passed with `--env`. Include every required value in the file.

## Read a Value in the App

Backend Python code can read a value with `os.environ`:

```python
import os

database_url = os.environ["ASYNC_DB_URL"]
```

Some SDKs read standard names automatically, such as `OPENAI_API_KEY`.

````md guide-callout warning
### Keep secrets out of source control

Do not commit `.env` files, paste credentials into threads, or include real values in screenshots and logs.
````
