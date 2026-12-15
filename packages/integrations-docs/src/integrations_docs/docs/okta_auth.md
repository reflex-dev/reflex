---
tags: Authentication
description: Use Okta for secure identity and access management via Single Sign-On provisioning.
---

# Okta Auth Integration

> **Legacy integration.** New connections use the [Okta](https://reflex.dev/docs/ai/integrations/okta/) card instead: selecting Okta Auth in Reflex Build opens it. This page is for projects that already have an Okta Auth connection.

The **Okta Auth Integration** allows your app to authenticate users through [Okta](https://www.okta.com). This integration provides secure OAuth 2.0 / OIDC authentication and supports multi-tenant environments with customizable access policies.


## What You Can Do

With Okta, your app can:
- Authenticate users securely through Okta’s identity platform.  
- Enable **SSO** for enterprise users.  
- Manage user roles, groups, and access permissions.  
- Protect sensitive data and actions with **OAuth 2.0** and **OpenID Connect (OIDC)**.  
- Integrate with other identity workflows like MFA or adaptive policies.


## Step 1: Set Up Okta OIDC App

Before connecting, you need to create an OIDC application in the Okta Admin Console:

1 - Go to [Okta Admin Console](https://login.okta.com) → **Applications and Resources** → **Applications**


2 - Click **Create App Integration** (if asked, select **Classic experience**)

![Creating an Okta app integration](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_1.webp)

3 - Select **OIDC – OpenID Connect** and choose **Web Application**

![Selecting OIDC web application in Okta](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_2.webp)

4 - Configure your app settings:
   - **Client definition**: **Use Okta-generated client ID**
   - **Sign-in redirect URIs**: the redirect URI shown on the Okta Auth connection in Reflex Build, which has this form:
     `https://{your-sandbox}/_reflex_oidc_okta/authorization-code/callback`
   - **Sign-out redirect URIs**:
     `https://{your-sandbox}`
   - Assign to the correct **Group** or **Everyone** depending on your access control

![Configuring Okta sign-in redirect URIs](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_3.webp)

5 - Save the app integration.

6 - Copy your **Client ID** (`OKTA_CLIENT_ID`) and **Client Secret** (`OKTA_CLIENT_SECRET`) from the **Client Credentials** section of the app's **General** tab.

![Copying Okta client ID and secret](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_4.webp)


## Step 2: Finding Your Okta Issuer URI

1. In the Okta Admin Console, go to **Security** → **API** and open the **Authorization Servers** tab
2. Click on the **default** server and copy the **Issuer URI**, including `/oauth2/default`. This is your **Okta Issuer URI** (`OKTA_ISSUER_URI`).

Example: `https://{yourOktaDomain}.okta.com/oauth2/default`

![Finding the Okta issuer URI](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/okta_auth_5.webp)


> **Note:** Always use separate Okta apps for dev, staging, and production environments to avoid mixing credentials.


## Step 3: Configure the Integration

1. Open **Data & integrations → Your integrations** and select your existing **Okta Auth** connection. Open **Configuration** and select **Modify** to edit the fields.
2. Fill in the credential fields:
   - **Okta client ID**: your Client ID
   - **Okta client secret**: your Client Secret
   - **Okta issuer URI**: your Issuer URI
3. Click **Save Changes**.

Your app can now authenticate users through Okta using the secure OAuth 2.0 / OIDC flow.
