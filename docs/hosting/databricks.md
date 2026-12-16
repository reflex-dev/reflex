```python exec
import reflex as rx
```

# Deploy Reflex to Databricks

Run a Reflex app on Databricks Apps. Databricks assigns a port and an application identity. Configure Reflex to serve the frontend and backend on that port and grant the identity access to the data the app uses.

## Prerequisites

- Databricks workspace with Unity Catalog enabled
- GitHub repository containing your Reflex application
- A Reflex app that runs in production mode. If your app uses Reflex Enterprise features, configure its license and access token.

## Step 1: Connect Your Repository

1. **Link GitHub Repository**
   - Navigate to your Databricks workspace
   - Go to your user directory
   - Click **Create** → **Git folder**
   - Paste the URL of your GitHub repository containing the Reflex application

## Step 2: Configure Application Settings

### Create Configuration File

Create a new file called `app.yaml` directly in Databricks (not in GitHub):

```yaml
command: [
  "reflex", 
  "run",
  "--env",
  "prod",
  "--single-port",
  "--backend-port",
  "$DATABRICKS_APP_PORT"
]

env:
  - name: "HOME"
    value: "/tmp/reflex"
  - name: "REFLEX_ACCESS_TOKEN"
    valueFrom: "reflex-access-token"
  - name: "REFLEX_SECRET_KEY"
    valueFrom: "reflex-secret-key"
  - name: "DATABRICKS_WAREHOUSE_ID"
    value: "your-sql-warehouse-id"
  - name: "DATABRICKS_CATALOG"
    value: "your-catalog-name"
  - name: "DATABRICKS_SCHEMA"
    value: "your-schema-name"
  - name: "REFLEX_SHOW_BUILT_WITH_REFLEX"
    value: 0
```

### Obtain Required Tokens

1. **Reflex access token**
   - If your app needs a token, open **Organization settings → Tokens** in Reflex and [create a token](/docs/hosting/tokens/#create-a-token) with the permissions the app needs.
   - Store the value in a Databricks secret and attach it to the app as a secret resource named `reflex-access-token`. If your app does not use a token, omit the `REFLEX_ACCESS_TOKEN` entry.
2. **Session Signing Key**
   - Generate a random value of at least 32 bytes, for example with
     `python -c "import secrets; print(secrets.token_hex(32))"`
   - Store it in a Databricks secret scope, and add that secret to the app as a
     resource with the key `reflex-secret-key`
   - `REFLEX_SECRET_KEY` signs the browser session cookies, so open tabs keep
     their session across restarts and redeploys. The key keeps the session,
     not the state of the tabs: by default the state lives on the app's disk,
     which a redeploy starts without. To keep the state too, set
     `REFLEX_REDIS_URL` to a Redis instance. See
     [browser sessions](/docs/api-routes/sessions/#signing-keys)
3. **Databricks Resources**
   - Update `DATABRICKS_WAREHOUSE_ID` with your SQL warehouse ID
   - Update `DATABRICKS_CATALOG` with your target catalog name
   - Update `DATABRICKS_SCHEMA` with your target schema name

## Step 3: Enable Single-Port Deployment

The command in `app.yaml` uses `reflex run --env prod --single-port` to serve the frontend and backend together. Pass the port assigned by Databricks through `--backend-port`. Keep your existing `rx.App` and `rx.Config` for a standard Reflex app.

Test locally before deploying. Open the URL printed by Reflex and trigger an interaction that updates state to check both the page and its backend connection.

```bash
reflex run --env prod --single-port --backend-port 8000
```

## Step 4: Create Databricks App

1. **Navigate to Apps**
   - Go to **Compute** → **Apps**
   - Click **Create App**
2. **Configure Application**
   - Select **Custom App**
   - Configure SQL warehouse for your application

## Step 5: Set Permissions

If you are using the `samples` Catalog then you can skip the permissions section.

### Catalog Permissions

1. Navigate to **Catalog** → Select your target catalog
2. Go to **Permissions**
3. Add the app's service principal user
4. Grant the following permissions:
   - **USE CATALOG**
   - **USE SCHEMA**

### Schema Permissions

1. Navigate to the specific schema
2. Go to **Permissions**
3. Grant the following permissions:
   - **USE SCHEMA**
   - **EXECUTE**
   - **SELECT**
   - **READ VOLUME** (if required)

## Step 6: Deploy Application

1. **Initiate Deployment**
   - Click **Deploy** in the Apps interface
   - When prompted for the code path, provide your Git folder path or select your repository folder
2. **Monitor Deployment**
   - The deployment process will begin automatically
   - Monitor logs for any configuration issues

## Updating Your Application

To deploy updates from your GitHub repository:

1. **Pull Latest Changes**
   - In the deployment interface, click **Deployment Source**
   - Select **main** branch
   - Click **Pull** to fetch the latest changes from GitHub
2. **Redeploy**
   - Click **Deploy** again to apply the updates

## Configuration Reference

```python eval
rx.table.root(
    rx.table.header(
        rx.table.row(
            rx.table.column_header_cell("Environment Variable"),
            rx.table.column_header_cell("Description"),
            rx.table.column_header_cell("Example"),
        ),
    ),
    rx.table.body(
        rx.table.row(
            rx.table.cell(rx.code("HOME")),
            rx.table.cell("Application home directory"),
            rx.table.cell(rx.code("/tmp/reflex")),
        ),
        rx.table.row(
            rx.table.cell(rx.code("REFLEX_ACCESS_TOKEN")),
            rx.table.cell("Reflex access token, if required"),
            rx.table.cell(rx.code("valueFrom: reflex-access-token")),
        ),
        rx.table.row(
            rx.table.cell(rx.code("REFLEX_SECRET_KEY")),
            rx.table.cell(
                "Signs browser session cookies. Read from a secret resource."
            ),
            rx.table.cell(rx.code("valueFrom: reflex-secret-key")),
        ),
        rx.table.row(
            rx.table.cell(rx.code("DATABRICKS_WAREHOUSE_ID")),
            rx.table.cell("SQL warehouse identifier"),
            rx.table.cell("Auto-assigned"),
        ),
        rx.table.row(
            rx.table.cell(rx.code("DATABRICKS_CATALOG")),
            rx.table.cell("Target catalog name"),
            rx.table.cell(rx.code("main")),
        ),
        rx.table.row(
            rx.table.cell(rx.code("DATABRICKS_SCHEMA")),
            rx.table.cell("Target schema name"),
            rx.table.cell(rx.code("default")),
        ),
        rx.table.row(
            rx.table.cell(rx.code("REFLEX_SHOW_BUILT_WITH_REFLEX")),
            rx.table.cell("Show Reflex branding (Enterprise only)"),
            rx.table.cell([rx.code("0"), " or ", rx.code("1")]),
        ),
    ),
    variant="surface",
    margin_y="1em",
)
```

## Troubleshooting

- **Permission Errors**: Verify that all catalog and schema permissions are correctly set
- **Port Issues**: Ensure you're using `$DATABRICKS_APP_PORT` and single-port configuration
- **Token Issues**: Verify your Reflex access token is valid and properly configured
- **Deployment Failures**: Check the deployment logs for specific error messages

## Notes

- Single-port deployment requires Reflex Enterprise
- Configuration must be created directly in Databricks, not pushed from GitHub
- Updates require manual pulling from the deployment interface
