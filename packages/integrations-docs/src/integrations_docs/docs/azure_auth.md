---
tags: Authentication
description: Update the redirect URI, credentials and tenant IDs on an existing Azure Auth connection.
---
# Azure Auth Integration

This guide covers existing **Azure Auth** connections. For a new connection, open **Data & integrations → Explore** and select [Microsoft Entra ID](/docs/ai/integrations/microsoft-entra-id/).

## Check the app registration

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), open **Entra ID → App registrations**. Select your app, or choose **New registration** if you need a replacement.

   ![New registration on the App registrations page](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/azure_auth_1.webp)

2. Register a **Web** redirect URI for each address that serves your app. Replace the host in `https://<app-host>/_reflex_oidc_azure/authorization-code/callback` with the preview or deployed hostname. To update an existing registration, open **Manage → Authentication**.
3. From **Overview**, copy the **Application (client) ID** (`AZURE_CLIENT_ID`) and the **Directory (tenant) ID** (`AZURE_VALID_TENANT_IDS`).

   ![Application and directory IDs on the registration overview](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/azure_auth_3.webp)

4. If you need a new secret, go to **Certificates & secrets → Client secrets → New client secret** and select **Add**. Copy the **Value** (`AZURE_CLIENT_SECRET`) immediately. It is shown only once.

## Update the connection in Reflex

1. Open **Data & integrations → Your integrations → Azure Auth** and select your connection.
2. Open **Configuration** and select **Modify**. Enter the application ID in **Azure client ID** and the secret value in **Azure client secret**.
   - For work or school accounts, enter the allowed tenant IDs in **Azure valid tenant ids**, separated by commas.
   - For personal Microsoft accounts, use `consumers`. The registration must also allow personal accounts.
3. Select **Save changes**.

Open the app in a new tab and sign in with an account from an allowed tenant. If sign-in fails after the preview address changes, update the **Web** redirect URI in the app registration.
