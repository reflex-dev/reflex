---
tags: Authentication
description: Add Auth0 sign-in to your Reflex apps with OpenID Connect.
---
# Auth0 Integration

Use your Auth0 tenant to sign users in to a Reflex app with OpenID Connect (OIDC). Your tenant controls which social, passwordless and enterprise sign-in methods are available.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Auth0**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Create an Auth0 Application

1. In the Auth0 Dashboard, go to **Applications → Applications** and click **Create Application**.
2. Choose **Regular Web Applications** and create it.
3. On the **Settings** tab, under **Application URIs**, add any redirect URIs from Step 1 to **Allowed Callback URLs** (comma-separated) and save.
4. Under **Basic Information** on the same tab, copy the **Domain**, **Client ID**, and **Client Secret**.

## Step 3: Connect in Reflex

Return to **Auth0**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — the `issuer` in `https://<your-domain>/.well-known/openid-configuration`. Copy it exactly, including any trailing slash.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. For refresh tokens, enable **Refresh Token** under **Advanced Settings → Grant Types** and add `offline_access`. To include group membership, use a custom claim in an Auth0 Action.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Auth0** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
