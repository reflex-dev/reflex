---
tags: Authentication
description: Check the project, flow and session settings for an existing Descope connection.
---
# Descope Integration

This guide covers existing **Descope** connections. For a new connection, open **Data & integrations → Explore** and select [Custom OIDC](/docs/ai/integrations/custom-oidc/).

## Find the Descope project ID

Open [Project settings in Descope](https://app.descope.com/settings/project). Select the project your app uses, then copy the **Project ID** from **General**.

![Descope project ID under Settings, Project, General](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/descope.webp)

## Update the connection in Reflex

1. Open **Data & integrations → Your integrations → Descope** and select your connection.
2. Open **Configuration** and select **Modify**. Enter the **Project ID** (`DESCOPE_PROJECT_ID`).
   - **Flow ID** (`DESCOPE_FLOW_ID`) selects the Descope flow users see. The default is `sign-up-or-in`.
   - **Session secret key** (`SESSION_SECRET_KEY`) signs session tokens. If you need a new key, use the field's fill control to generate one.
3. Select **Save changes**.

Open the app preview in a new tab to test sign-in. Check that Descope shows the expected flow and returns you to the app after sign-in.
