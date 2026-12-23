---
tags: Authentication
description: Add Google account sign-in to your Reflex apps with OpenID Connect.
---
# Google Integration

Let people sign in to a Reflex app with their Google account using OpenID Connect (OIDC). For an existing [Google Auth connection](/docs/ai/integrations/google-auth/), follow the instructions for JavaScript origins instead.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Google**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Create a Google OAuth Client

1. In the [Google Cloud Console](https://console.cloud.google.com/), open **Google Auth Platform**. If you have not configured it for this project yet, click **Get started** and complete the app setup first.
2. Go to **Clients** and click **Create client**.

   ![The Clients page of Google Auth Platform](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/google_1.webp)

3. Choose **Web application** as the application type and give it a name.
4. Under **Authorized redirect URIs**, add any redirect URIs from Step 1.
5. Click **Create**, then copy the **Client ID** and **Client secret**. Save the secret securely now. Google shows it in full only at creation.

   ![Google's dialog with the new client ID and secret](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/google_3.webp)

## Step 3: Connect in Reflex

Return to **Google**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — leave the fixed value `https://accounts.google.com` in place.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. Leave this blank for sign-in. Google does not offer `offline_access` or `groups` as scopes.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Google** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
