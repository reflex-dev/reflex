---
tags: Platform
description: Install a supported Python dependency through the agent or by editing the app's pyproject.toml.
---

# Install External Packages

To add a Python library to an app, ask the agent in the app's thread or edit `pyproject.toml` in **Files**.

## Ask the agent

Describe how the app should use the package and what to check after installation.

```text prompt
Add openpyxl to this app's dependencies. Add a button to export the filtered employee table as an Excel file. Keep salaries numeric, and verify the export contains only employees from the selected department.
```

Check the agent's changes in **Files**. In **Preview**, select a department, download the spreadsheet, and compare the exported rows with the table.

## Edit `pyproject.toml`

In the thread, open **+** → **Files** and select `pyproject.toml`. Add the package to the `dependencies` list under `[project]` and choose **Save changes**. Reflex installs the dependency and recompiles the app. If the app also has `requirements.txt`, Reflex rewrites it from `pyproject.toml`. Changes made directly to `requirements.txt` are lost.

````md guide-frame 890
![The app’s pyproject.toml file open in Files, with dependencies under project.](/docs/platform-guides/editor-dependencies.png)

Confirm the package appears under dependencies in pyproject.toml.
````

Pin or constrain dependencies used by a deployed app so future builds remain repeatable. Update those versions deliberately after reviewing compatibility. After installation, check **Preview** and the build output for import or compatibility errors.

Some packages are too large or require system dependencies that are unavailable in the app sandbox. When that happens, use a hosted API or another supported service instead.

## Related

- [Python Libraries](/docs/ai/python-libraries/) — give the agent reusable guidance for a specialized package.
- [Call an External API](/docs/ai/apis/) — connect to a hosted service instead of installing a package.
