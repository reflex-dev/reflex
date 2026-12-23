---
tags: Data Infrastructure
description: Connect Snowflake using per-user OAuth or a shared key-pair service account.
---

# Snowflake

Open **Data & integrations → Explore → Snowflake** and enter the account hostname without `https://`, for example `myorg-myaccount.snowflakecomputing.com`. Choose **OAuth** for queries that should run with each signed-in visitor's Snowflake grants, or **Key Pair** for a shared service user.

## OAuth

1. Enter the Snowflake host in **Host**. If the form shows registration SQL, have a Snowflake admin run it in a worksheet. It registers the connected app and returns its client ID.
2. Paste the client ID into **Connected app client ID** and select **Use this client ID**.
3. Select **Sign in with Snowflake** and sign in with a role that has access to the data. Snowflake blocks `ACCOUNTADMIN`, `SECURITYADMIN`, `ORGADMIN`, and `GLOBALORGADMIN` for OAuth by default. [Snowflake OAuth role restrictions](https://docs.snowflake.com/en/user-guide/oauth-custom#blocking-specific-roles-from-using-the-integration)

4. Choose the warehouse, database and schema if needed, then select **Connect**. For a saved connection, open **Your integrations → Snowflake** and choose the connection to review its **Configuration**.

## Key Pair

Key-pair authentication connects as a Snowflake service user with a registered RSA public key. Use it when the app should have its own identity instead of a user's OAuth session.

### Step 1: Generate an RSA key pair

Generate an unencrypted PKCS#8 private key:

```bash
openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
```

Or generate an encrypted one, if your organization requires passphrase-protected keys at rest:

```bash
openssl genrsa 2048 | openssl pkcs8 -topk8 -v2 aes256 -inform PEM -out rsa_key.p8
```

Then derive the public key:

```bash
openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
```

### Step 2: Register the public key on a Snowflake user

Run as an administrator, pasting the contents of `rsa_key.pub` without the `BEGIN/END PUBLIC KEY` lines:

```sql
CREATE USER IF NOT EXISTS svc_reflex TYPE = SERVICE DEFAULT_ROLE = <role>;
GRANT ROLE <role> TO USER svc_reflex;

ALTER USER svc_reflex SET RSA_PUBLIC_KEY='MIIBIjANBgkq...';
```

To print the `ALTER USER` statement with the key already formatted on a single line:

```bash
echo "ALTER USER svc_reflex SET RSA_PUBLIC_KEY='$(grep -v '^-----' rsa_key.pub | tr -d '\n')';"
```

The `GRANT ROLE` is required — `DEFAULT_ROLE` only sets a preference and does not grant the role. The role needs `USAGE` on the warehouse, database, and schema the app will query. To verify the registration, compare `RSA_PUBLIC_KEY_FP` from `DESC USER svc_reflex` (Snowflake prefixes it with `SHA256:`) against the output of:

```bash
openssl rsa -pubin -in rsa_key.pub -outform DER | openssl dgst -sha256 -binary | openssl enc -base64
```

### Step 3: Fill in the Key Pair fields

- **User**: the user the public key is registered on (e.g. `svc_reflex`)
- **Private key**: paste the full contents of `rsa_key.p8` (mangled newlines from copy/paste are fine)
- **Private key passphrase**: only if the private key is encrypted. It is stored with the integration secrets and used to decrypt the key at connect time. To strip a passphrase from an existing key instead: `openssl pkcs8 -topk8 -in rsa_key.p8 -nocrypt -out rsa_key_plain.p8`

The warehouse, database and schema dropdowns populate once the key pair authenticates. Make your selections and choose **Connect**. Where [Data Explorer](/docs/ai/features/data-explorer/#read-and-change-records) is available, use **SQL editor** to check a small query before building on the data.

If a private key is ever lost or leaked, generate a new pair and re-run the `ALTER USER ... SET RSA_PUBLIC_KEY` — Snowflake also supports `RSA_PUBLIC_KEY_2` for zero-downtime rotation.
