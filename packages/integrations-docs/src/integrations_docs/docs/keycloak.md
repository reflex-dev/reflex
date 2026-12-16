---
tags: Authentication
description: Add Keycloak sign-in to your Reflex apps with OpenID Connect.
---
# Keycloak Integration

Use a Keycloak realm as the OpenID Connect (OIDC) provider for a Reflex app. Both Reflex and the app need to reach the realm over HTTPS.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Keycloak**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Create a Keycloak Client

1. In the Keycloak admin console, select your realm, go to **Clients**, and click **Create client**.
2. Keep **OpenID Connect** as the client type, enter a **Client ID**, and click **Next**.
3. Turn on **Client authentication**, keep **Standard flow** enabled, and click **Next**.
4. Under **Valid redirect URIs**, add any redirect URIs from Step 1, then save.
5. Copy the **Client Secret** from the client's **Credentials** tab.

## Step 3: Connect in Reflex

Return to **Keycloak**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — your Keycloak base URL including the realm path, for example `https://your-host/realms/your-realm`.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. Request `offline_access` to keep users signed in after their access token expires, up to the seven-day session limit. To request `groups`, first add a client scope with that name in Keycloak.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Keycloak** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Users must sign in again after seven days even if Keycloak issues longer-lived tokens.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
