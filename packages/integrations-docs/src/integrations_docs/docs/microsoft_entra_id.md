---
tags: Authentication
description: Add Microsoft Entra ID (Azure AD) sign-in to your Reflex apps with OpenID Connect.
---
# Microsoft Entra ID Integration

Use Microsoft Entra ID (formerly Azure Active Directory) to sign in with a work or school account from one directory. For an existing [Azure Auth connection](/docs/ai/integrations/azure-auth/), follow the legacy setup instructions.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Microsoft Entra ID**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Register an Application in Microsoft Entra ID

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), go to **Entra ID → App registrations** and click **New registration**.

   ![The App registrations page in the Microsoft Entra admin center](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/microsoft_entra_id_1.webp)

2. Name the application and keep **Single tenant only** under **Supported account types**. The issuer URL in Step 3 is for a single directory, so other account types fail at sign-in.
3. Under **Redirect URI**, select **Web** and enter a redirect URI if you have one. Click **Register**. To add redirect URIs later, go to **Manage → Authentication**.
4. On the **Overview** page, copy the **Application (client) ID** and the **Directory (tenant) ID**.

   ![The Overview page with the application and directory IDs](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/microsoft_entra_id_3.webp)

5. Under **Certificates & secrets → Client secrets**, click **New client secret**, then **Add**, and copy the **Value**. You can only copy it once.

## Step 3: Connect in Reflex

Return to **Microsoft Entra ID**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — `https://login.microsoftonline.com/<tenant-id>/v2.0`, with your Directory (tenant) ID from Step 2.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. Use `offline_access` to request refresh tokens. To include groups, add a groups claim under **Token configuration** in Entra ID.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Microsoft Entra ID** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
