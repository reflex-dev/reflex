---
tags: Authentication
description: Update the JavaScript origins and credentials for a legacy Google Auth connection.
---
# Google Auth Integration

This guide covers existing **Google Auth** connections. For a new connection, open **Data & integrations → Explore** and select [Google](/docs/ai/integrations/google/).

## Check the OAuth client

1. In the [Google Cloud Console](https://console.cloud.google.com/), open **Google Auth Platform → Clients**. Select your existing web client, or choose **Create client → Web application** for a replacement.

   ![The Clients page of Google Auth Platform](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/google_auth_1.webp)

2. Under **Authorized JavaScript origins**, add each origin that serves the app, including its preview and deployed domains. For example, enter `https://my-app.example.com` without a path or `/callback`. Save your changes.
3. If you created a new client, copy the **Client ID** (`GOOGLE_CLIENT_ID`) and **Client secret** (`GOOGLE_CLIENT_SECRET`). Save the secret securely now. Google shows it in full only at creation.

   ![Google OAuth client ID and secret after creation](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/google_auth_3.webp)

## Update the connection in Reflex

1. Open **Data & integrations → Your integrations → Google Auth** and select your connection.
2. Open **Configuration** and select **Modify**. Enter the client ID in **Google client ID** and the secret in **Google client secret**.
3. Select **Save changes**.

Open the app in a new tab and sign in with Google. If the preview works but the deployed app fails, check that both origins are in the same client's list of authorized JavaScript origins.
