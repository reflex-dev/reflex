---
tags: Data Infrastructure
description: Connect a Databricks SQL warehouse to a Reflex project using OAuth or a service principal.
---


# Databricks Integration

Connect a [Databricks](https://www.databricks.com/) SQL warehouse to a project so the agent can answer questions about your tables or use them in dashboards and automations.

## What You Can Do

Choose **OAuth** to run queries with each app visitor’s Databricks permissions. Choose **Service Principal** when the app should run queries under a shared identity.

## Step 1: Get Your Databricks Credentials

### 1 - Log in to your [Databricks Workspace](https://databricks.com/).

### 2 - Get your **DATABRICKS_HOST** and **DATABRICKS_WAREHOUSE_ID**:

   - Go to `SQL Warehouses` from the sidebar.
   - Select your desired warehouse.
   - Click `Connection details`.
   - Copy the Server hostname (this is your **DATABRICKS_HOST**).
   - Copy the HTTP path removing the `/sql/1.0/warehouses/` prefix (this is your **DATABRICKS_WAREHOUSE_ID**).

![Databricks SQL Warehouse connection details](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_1.webp)

### 3 - Get your **DATABRICKS_CATALOG** and **DATABRICKS_SCHEMA**:
   - Click the SQL Editor from the sidebar.
   - Choose the **DATABRICKS_CATALOG** and **DATABRICKS_SCHEMA** from the dropdowns as shown below.

![Selecting Databricks catalog and schema in SQL Editor](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_4.webp)


### 4 - Obtain your authentication credentials:

There are two methods to authenticate your app with Databricks: using interactive U2M **OAuth** or via registered M2M **Service Principal**. Choose one of the methods below to obtain the necessary credentials.


`````md tabs

## OAuth with Databricks

#### Interactive Login with your Databricks Account

Open **Data & integrations → Explore → Databricks**. Enter the workspace hostname in **Host** and choose **OAuth**. If Reflex has the connected app’s client ID, select **Sign in with Databricks**. Otherwise, [register the connected app](#how-to-enable-login-as-an-admin).


## Service Principal

#### M2M Service Principal (DATABRICKS_CLIENT_ID and DATABRICKS_CLIENT_SECRET)

- Open the workspace switcher in the top right corner and select **Manage account** to open the account console.

![Opening Manage Account in Databricks](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_1.webp)

- Select `User management`

![User management in the Databricks account console](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_2.webp)

- Select the `Service principals` tab and click `Add service principal`.

![Adding a Databricks service principal](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_3.webp)

- Enter a display name and click `Add service principal`.

![Entering Databricks service principal details](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_4.webp)

- Open the service principal, click the `Credentials & secrets` tab, and click `Generate secret`.

![Credentials & secrets on a Databricks service principal](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_5.webp)

- Set a lifetime (up to 730 days). Under **Scope**, choose **Other APIs**, then **Add scope** and add `sql` and `unity-catalog`, which Reflex uses to run queries and list catalogs and schemas. Then click `Generate`.

![Setting Databricks secret lifetime](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_6.webp)

- Copy the **Secret** (**DATABRICKS_CLIENT_SECRET**, shown only once) and the **Client ID** (**DATABRICKS_CLIENT_ID**, the service principal's application ID).

![Copying Databricks client ID and secret](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_integration_oauth_7.webp)

- Assign the service principal to your workspace: in the account console, click `Workspaces`, select the workspace, and on the `Permissions` tab click `Add permissions`.
- Grant it **CAN USE** on the SQL warehouse (the warehouse's `Permissions` button) and Unity Catalog privileges on the catalogs, schemas, and tables the app queries.

`````



## Step 2: Configure the Integration in Your Project

1. In the project sidebar, open **Data & integrations → Explore** and select **Databricks**.
2. Enter the workspace hostname (`DATABRICKS_HOST`) in **Host**.
3. Choose the authentication method.
   - **OAuth**. Select **Sign in with Databricks**. If prompted, enter the [registered app’s client ID](#how-to-enable-login-as-an-admin) in **Connected app client ID** and select **Use this client ID** before signing in.
   - **Service Principal**. Enter **Client ID** (`DATABRICKS_CLIENT_ID`) and **Client secret** (`DATABRICKS_CLIENT_SECRET`).
4. Select **Warehouse ID** (`DATABRICKS_WAREHOUSE_ID`) for queries unless the connection already has an HTTP path. **Catalog** (`DATABRICKS_CATALOG`) and **Schema** (`DATABRICKS_SCHEMA`) are optional.
5. Select **Connect**. When [Data Explorer](/docs/ai/features/data-explorer/#read-and-change-records) is available, use **SQL editor** to check a query against a known table.

## Step 3: Notes

* **Secure your credentials:** Never expose client secrets in public code.  
* **Permissions:** Ensure your user or service principal is assigned to the workspace and has **CAN USE** on the SQL warehouse and Unity Catalog permissions on the catalogs and tables the app queries.
* **Combine with AI:** Use query outputs to power models, summaries, or alerts in real time.


## How to Enable Login as an Admin

- Login to Databricks
- Open the account console (**Manage account** in the workspace switcher)

![Opening Manage Account as Databricks admin](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_admin_auth_1.webp)

- Go to **Settings** → **App connections**, open the **Custom apps** tab, and click **Add connection**

![Adding a new app connection in Databricks settings](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/databricks_admin_auth_2.webp)

- Enter an **Application Name** such as `Reflex`. Copy the redirect URLs displayed by the **OAuth** form in Reflex into **Redirect URLs**, one per line. For example, a hosted callback URL is `https://build.reflex.dev/_reflex_oidc_databricks/authorization-code/callback`.
- Under **Access scopes**, select **Add scope** and add `all-apis` alongside `openid`, `email`, `profile` and `offline_access`. Leave **Generate a client secret** unchecked and select **Add**.
- Copy the client ID from **Connection created** or the **Client ID** column under **App connections**. In Reflex, enter it in **Connected app client ID**, choose **Use this client ID**, then **Sign in with Databricks**.
