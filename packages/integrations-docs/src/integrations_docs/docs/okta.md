---
tags: Authentication
description: Add Okta sign-in and enterprise single sign-on to your Reflex apps with OpenID Connect.
---
# Okta Integration

Use Okta as the OpenID Connect (OIDC) provider for a Reflex app. If your app uses an existing [Okta Auth connection](/docs/ai/integrations/okta-auth/), it has a different callback path.

## Step 1: Find the redirect URI

In your project, open **Data & integrations → Explore** and choose **Okta**. Keep the form open while you register your app.

Copy any sign-in redirect URIs shown for the app. If the project form shows none, you can add them after Step 3. If the provider requires a URI during registration, start with `https://<your-preview-host>/callback` using your app’s current preview hostname.

## Step 2: Create an Okta App Integration

1. In the Okta Admin Console, go to **Applications and Resources → Applications**, and click **Create App Integration** (if asked, select **Classic experience**).
2. Select **OIDC - OpenID Connect** as the sign-in method and **Web Application** as the application type, then click **Next**.

   ![Choosing OIDC and Web Application in Okta](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_1.webp)

3. Name the app integration, select **Use Okta-generated client ID**, and under **Sign-in redirect URIs**, add any redirect URIs from Step 1.
4. Under **Assignments**, choose who can sign in, then save.
5. Copy the **Client ID** and **Client secret** from the **Client Credentials** section of the app's **General** tab.

   ![The Client Credentials section of an Okta app](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_3.webp)

6. Go to **Security → API**, open the **Authorization Servers** tab, and copy the **Issuer URI** of the server you use (usually **default**).

   ![The Authorization Servers tab with the default issuer URI](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_4.webp)

## Step 3: Connect in Reflex

Return to **Okta**. Enter credentials in the connection form only. Keep them out of the thread.

- **OIDC issuer URI** (`OIDC_ISSUER_URI`) — the Issuer URI from Step 2, including the authorization server path, for example `https://your-org.okta.com/oauth2/default`.
- **OIDC client ID** (`OIDC_CLIENT_ID`) — the client ID from Step 2.
- **OIDC client secret** (`OIDC_CLIENT_SECRET`) — the client secret from Step 2.
- **OIDC extra scopes** (`OIDC_EXTRA_SCOPES`) — optional, separated by spaces. Use `offline_access` to request refresh tokens. For `groups`, add a groups claim under **Security → API → Authorization Servers → Claims** in Okta.

Select **Connect**. Reflex checks the issuer's discovery document. Your client must allow the `openid`, `profile` and `email` scopes.

## Test sign-in

1. Open your app's thread and ask the agent to use the saved **Okta** connection, require sign-in on a page and show the exact redirect URI for the preview.
2. Register that exact URI in the provider settings from Step 2 to avoid `redirect_uri_mismatch`. If all previews use a shared project URI, register it once and remove any unused temporary URI.
3. Open the preview in a new tab. Visit the protected page, sign in, then sign out and check that the page requires sign-in again. Sessions last up to seven days.

If you select **Sign in directly on my deployed app** or the project has no shared redirect URI, register `https://<your-app-domain>/callback` for each deployed address. Recheck any direct preview callback if the preview URL changes.
