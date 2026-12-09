---
tags: Communication
description: Connect your apps to Zoom to find meetings, open recordings, transcripts, and summaries, and schedule meetings.
---

# Zoom Integration

The **Zoom Integration** allows your app to connect to [Zoom](https://zoom.us/) through a Server-to-Server OAuth app in your Zoom account. Once connected, your app can list meetings, show who attended, open recordings, transcripts, and AI Companion summaries, and schedule meetings.

## What You Can Do

With Zoom, your app can:
- List a host's scheduled meetings and cloud recordings.
- See who attended a past meeting.
- Open recording files, transcripts, and **AI Companion** meeting summaries.
- Schedule, change, and cancel meetings, when the Zoom app has the scopes for it.

## Step 1: Create a Server-to-Server OAuth App

Your Zoom role needs **View** and **Edit** for Server-to-Server OAuth apps, plus admin-level permissions for the scopes below. Ask your Zoom account admin if you don't have them.

1. Sign in to the [Zoom App Marketplace](https://marketplace.zoom.us/). Select **Developers** (lower left), then the **+** next to **Developer**, and choose **Build an app**.
2. Choose **Server-to-Server OAuth app** and click **Create**.
3. On **App Credentials**, copy the **Account ID** (`ZOOM_ACCOUNT_ID`), **Client ID** (`ZOOM_CLIENT_ID`), and **Client Secret** (`ZOOM_CLIENT_SECRET`).
4. On **Information**, fill in a short description and the developer contact's name and email. Zoom requires the contact to activate the app.
5. On **Feature**, leave event subscriptions off.
6. On **Scopes**, click **Add Scopes** and add:
   - To read meetings and materials: `meeting:read:list_meetings:admin`, `meeting:read:meeting:admin`, `meeting:read:list_past_participants:admin`, `cloud_recording:read:list_user_recordings:admin`, `cloud_recording:read:list_recording_files:admin`, `cloud_recording:read:meeting_transcript:admin`, `meeting:read:summary:admin`.
   - To also schedule, change, or cancel meetings: `meeting:write:meeting:admin`, `meeting:update:meeting:admin`, `meeting:delete:meeting:admin`.
7. On **Activation**, activate the app. Zoom does not issue tokens until it is active.

## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **Zoom** card.
2. Paste the values from Step 1 into **Account ID**, **Client ID**, and **Client secret**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

Once connected, your app can read the meetings and materials the Zoom app's scopes allow.

## Step 3: Notes

* **Name a host:** these credentials act for the whole Zoom account, so the app has to name a host by email or Zoom user ID to read that person's meetings.
* **Check the connection:** open **Data & integrations → Connections → Zoom**, select the connection, and choose **Explorer**. Enter a host email or Zoom user ID to see that host's meetings and recordings.
* **Materials need Zoom settings and scopes:** Zoom only creates a recording, transcript, or summary when the host's plan includes it and the host turns on cloud recording, audio transcripts, or AI Companion meeting summaries. The app can only read it if the Zoom app has the matching scope.
* **Keep your client secret secure:** never expose it in client-side code.
