---
tags: Data Infrastructure
description: Connect a Supabase project, choose a key and check which data the app can read.
---
# Supabase Integration

Connect [Supabase](https://supabase.com/) to a project to build apps and automations that read and update Postgres records through the Supabase API.

## Step 1: Obtain Your Supabase URL and Key

1. Go to your [Supabase Dashboard](https://supabase.com/dashboard).
2. Choose the project you want to connect.
3. Click **Connect** and copy the project URL. The same dialog shows the publishable key.
4. For a different key, go to **Settings** → **API Keys**:
   * **Publishable key** (`sb_publishable_...`): access limited by your Row Level Security policies.
   * **Secret key** (`sb_secret_...`): full server-side access that bypasses Row Level Security.
   * For older projects, `anon` and `service_role` are the corresponding legacy keys.

   * **Example URL:** `https://your-project.supabase.co`  
   * **Example Key:** `sb_publishable_xxxxxxxxxxxxxxxxxxxxxxxx`

## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **Supabase** card.
2. Paste your project URL into **URL** and your key into **Key**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

When [Data Explorer](/docs/ai/features/data-explorer/#read-and-change-records) is available, open **Explorer** to check which tables and rows the key can access. The Supabase connection uses the REST API. For direct SQL queries, use the [Database integration](/docs/ai/integrations/database/) with your Postgres connection details.

## Check access

If a table appears empty, check the policies that apply to the current role. Test with a known record before changing access. Keep secret and `service_role` keys in the integration form and out of client-side code and prompts.
