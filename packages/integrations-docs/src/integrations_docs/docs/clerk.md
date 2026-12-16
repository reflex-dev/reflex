---
tags: Authentication
description: Add Clerk sign-in to your Reflex apps, using Clerk as an OpenID Connect provider.
---
# Clerk Integration

Use Clerk as the OpenID Connect (OIDC) provider for a Reflex app. Existing **Clerk (legacy)** connections keep their original configuration.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Clerk**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Create a Clerk OAuth Application

1. In the Clerk Dashboard, go to **OAuth applications** and select **Add application → Create OAuth application**.
2. Enter a name, select the `openid`, `profile`, and `email` scopes, then select **Add**.
3. Copy the **Client Secret** from the dialog that opens. Clerk does not store it and cannot show it again.
4. On the application's settings page, copy the **Client ID** under **Application credentials**, and add any redirect URIs from Step 1 under **Redirect URIs**.
5. Under **Developers → API keys**, copy your **Frontend API URL**.

## Step 3: Connect in Reflex

Return to **Clerk**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — your Frontend API URL, for example `https://your-slug.clerk.accounts.dev`. With a custom domain, use `https://clerk.your-domain.com`.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. To request refresh tokens, enable `offline_access` on the Clerk OAuth application and enter it here.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Clerk** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
