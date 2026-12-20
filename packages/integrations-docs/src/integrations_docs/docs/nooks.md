---
tags: Communication
description: Read Dialer call records and transcripts from Nooks.
---

# Nooks

Choose **Nooks** in **Data & integrations → Explore**. Paste a workspace API key from Nooks **Developer Settings → API Keys** into **API key**. The workspace must have an active Dialer seat or trial. An OAuth access token with the `calls:read` scope also works, but it expires after an hour. Choose **Only me** for a private connection, then select **Connect**.

Open the connection and look up a call the connected workspace can see. Read its transcript when available, then attach the connection and ask the agent to build a call review screen. The connector only reads Dialer calls and transcripts. Share it carefully because a workspace API key can access calls across the workspace. A transcript may be missing if the call had no speech or its recording was deleted.
