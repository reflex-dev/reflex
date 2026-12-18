---
tags: Authentication
description: Add sign-in with any OpenID Connect identity provider to your Reflex apps.
---
# Custom OIDC Integration

Use **Custom OIDC** to sign users in with an OpenID Connect provider such as Amazon Cognito, PingFederate, Authentik or Descope. If your app already uses a [Descope connection](/docs/ai/integrations/descope/), you can keep it.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Custom OIDC**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Register an Application With Your Provider

1. In your identity provider, create an application (sometimes called a client) that uses the **authorization code** flow.
2. Add any redirect URIs from Step 1 as an allowed redirect or callback URI.
3. Copy the application's **client ID** and, for a confidential client, its **client secret**.
4. Find your provider's **issuer URL** by looking up `issuer` in its `/.well-known/openid-configuration` document.

## Step 3: Connect in Reflex

Return to **Custom OIDC**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — your provider's issuer URL, exactly as it appears in its discovery document.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2. Leave this blank only for a public client using PKCE.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. If your provider supports them, request `offline_access` for refresh tokens or `groups` for group membership.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Custom OIDC** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
