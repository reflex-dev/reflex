---
tags: Authentication
description: Update an existing Okta Auth connection and check its sign-in redirect URI and issuer.
---
# Okta Auth Integration

This guide covers existing **Okta Auth** connections. For a new connection, open **Data & integrations → Explore** and select [Okta](/docs/ai/integrations/okta/).

## Check the Okta app integration

1. In the [Okta Admin Console](https://login.okta.com), open **Applications and Resources → Applications** and select your app. If you need a replacement, choose **Create App Integration**.

   ![Create App Integration in the Okta Admin Console](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_1.webp)

2. For a new registration, choose **OIDC – OpenID Connect** and **Web Application** and let Okta generate the client ID.

   ![Selecting OIDC and Web Application in Okta](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_2.webp)

3. In **Sign-in redirect URIs**, register `https://<app-host>/_reflex_oidc_okta/authorization-code/callback` for each preview and deployed hostname. In **Sign-out redirect URIs**, add the corresponding origin, such as `https://my-app.example.com`.
4. Under **Assignments**, choose who can sign in and save your changes.
5. From **General → Client Credentials**, copy the **Client ID** (`OKTA_CLIENT_ID`) and **Client secret** (`OKTA_CLIENT_SECRET`).

   ![Client Credentials in the Okta app settings](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_4.webp)

## Find the issuer

Open **Security → API → Authorization Servers**. Copy the **Issuer URI** (`OKTA_ISSUER_URI`) of the server your app uses. For the default server this usually looks like `https://your-org.okta.com/oauth2/default`.

![Issuer URI for the default Okta authorization server](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_5.webp)

## Update the connection in Reflex

1. Open **Data & integrations → Your integrations → Okta Auth** and select your connection.
2. Open **Configuration** and select **Modify**. Enter **Okta client ID**, **Okta client secret** and **Okta issuer URI** from the same Okta organization.
3. Select **Save changes**.

Test sign-in in a new tab with a user assigned to the app. Sign out and check that you return to the expected address.
