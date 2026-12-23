---
tags: Platform
description: Add supported Python libraries to a Reflex app and give the agent focused guidance for specialized packages.
---

# Python Libraries

Ask the agent to add a Python package to your app. Include a small example of what the library should do.

```text prompt
Add a CSV upload form. Use pandas to validate the uploaded files. Show rows with missing
email addresses or invalid dates before the user confirms the import.
```

A file attached to a prompt gives the agent a sample to work with. If app users need to upload their own files, ask the agent to add a CSV upload form to the app.

In **Files**, check the `pandas` version in `pyproject.toml`. Save these rows as `contacts.csv` and upload the file in **Preview**.

```csv
email,date
alex@example.com,2026-02-20
,2026-02-21
jo@example.com,2026-02-30
```

````md guide-callout success
### Two rows need attention

Check that the form flags the missing email and the impossible date, February 30, before it imports any rows.
````

See [Install External Packages](/docs/ai/features/installing-external-packages/) to add a dependency through chat or by editing `pyproject.toml`.

## Add library guidance to Knowledge

For a specialized package, open the app under **Apps** and select **Settings**. In **Knowledge**, select **Edit** beside **App instructions**. Include the details the agent needs.

- The package name and purpose.
- The version or API surface the app should use.
- A small example of the expected usage.
- Any constraints the agent must preserve.

See [Knowledge](/docs/ai/features/knowledge/) for project-wide and app-specific instructions.

## Package limitations

Some packages are too large or depend on operating-system libraries that are unavailable in the app sandbox. If a package cannot be installed, use a hosted API or another supported service for that capability.

## Related

- [Install External Packages](/docs/ai/features/installing-external-packages/) — add or pin a dependency.
- [Call an External API](/docs/ai/apis/) — use an HTTP API when a local package is unsuitable.
