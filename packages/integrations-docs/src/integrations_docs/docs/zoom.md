---
tags: Communication
description: Find meetings and recordings, schedule meetings, or start an automation from a Zoom Scheduler booking.
---

# Zoom

Use a shared Zoom account for a team calendar, personal sign-in for each user’s meetings, or Server-to-Server OAuth for an account-wide automation. Available options depend on the sign-in methods configured for your workspace.

## What the app can access

- List a user's scheduled meetings and cloud recordings.
- See who attended a past meeting.
- Open recording files, transcripts, and **AI Companion** meeting summaries.
- Schedule, change, and cancel meetings, if you grant **Read and manage meetings**.
- Start an automation when someone books or cancels on your Zoom Scheduler page, if you grant **Read meetings and receive bookings**.

## Prerequisites

- A [Reflex](https://build.reflex.dev/) account, and an app you can edit.
- A Zoom account. Recordings, transcripts, and summaries exist only if your Zoom plan includes them and you turn on cloud recording, audio transcripts, or AI Companion meeting summaries in Zoom.
- Bookings need a [Zoom Scheduler](https://www.zoom.com/en/products/scheduler/) page.

## Connect Zoom

Choose whose Zoom account the app uses.

### Shared account

The app reads one Zoom account, yours or a team account, for everyone who uses it.

1. In your project, open **Data & integrations → Explore → Zoom**.
2. Choose **Shared account**. If the form only asks for a client ID and secret, follow [Server-to-Server OAuth](#server-to-server-oauth) below.
3. Pick an access level:
   - **Read meetings and materials**: read your meetings, who attended, and their recordings, transcripts, and summaries. It can't change anything.
   - **Read and manage meetings**: everything above, plus schedule, update, and delete meetings. It can't change account settings.
   - **Read meetings and receive bookings**: read access, plus start automations when someone books or cancels on your Zoom Scheduler page. It can't change anything.
4. Click **Connect Zoom account**. Sign in to Zoom, review the permissions, and click **Allow**.

Enable the connection in the app that will use it. Each app using the connection reads Zoom as the connected account.

### Personal accounts

Each person who uses your app signs in with their own Zoom account and sees only the meetings that account can access.

1. Open your app's **Integrations** tab and select the **Zoom** card.
2. Choose **Personal accounts** and click **Build personal Zoom sign-in**.

Reflex adds a Zoom sign-in step to your app. It starts with read access. If your app schedules or changes meetings, it asks each person before it requests the manage permissions.

## Check the connection

Try one of these requests in the app’s thread.

- "Show my upcoming Zoom meetings with a join button."
- "List last week's recorded meetings and show each transcript and AI Companion summary."
- "Add a form that schedules a 30-minute Zoom meeting."

To check the data before building, open **Data & integrations → Your integrations → Zoom** and select the connection. Where available, use the following tabs.

- **Explorer** shows the **Permissions** Zoom granted, your **Meetings**, and **Cloud recordings** from the last 28 days.
- **Playground** answers questions about those meetings and recordings.
- **Request** tries a read-only Zoom API call.

### Start automations from Zoom Scheduler bookings

1. Connect Zoom as a shared account with **Read meetings and receive bookings**.
2. Open **Data & integrations → Explore**, filter by **Triggers**, and choose **Zoom bookings**.
3. Select the connected account, create the trigger and link it to the [published automation](/docs/ai/features/workflows/#triggers).

When someone books or cancels on your Zoom Scheduler page, Zoom notifies Reflex and the automation runs. The trigger needs no URL or secret of its own. It is different from the **Zoom** webhook trigger, which receives events from a Zoom app of your own and needs that app's URL and Secret Token. See [Automations and Triggers](/docs/ai/features/workflows/).

## Disconnect Zoom

You can remove Zoom access from Reflex or from Zoom.

**From Reflex (shared account).** Open the **Zoom** card, click **Sign out account**, and confirm. Reflex revokes its access at Zoom and deletes its stored sign-in. Every app that uses the integration stops reading Zoom until someone connects an account again. To detach Zoom from one app but keep the account for the others, use **Remove from app**.

**From Reflex (personal accounts).** Each person disconnects Zoom inside your app. Reflex revokes that person's access at Zoom and deletes their stored sign-in. Other people keep their connections.

**From Zoom.** Sign in to the [Zoom App Marketplace](https://marketplace.zoom.us/), click **Manage → Added Apps**, find the connection you authorized for Reflex, and click **Remove**. Zoom revokes the access right away, and Reflex can no longer read your Zoom account until you connect again. To also delete the stored sign-in, sign out the account in Reflex.

### What happens to your data

- **Sign-in tokens.** Reflex encrypts your Zoom access and refresh tokens before it stores them, and deletes them when you sign out or disconnect.
- **Meeting data.** Reflex reads meetings, recordings, transcripts, and summaries from Zoom when your app or the agent requests them. It does not sync or keep a separate copy of your Zoom account. What you open in a thread or Playground stays in your workspace's history. If your app saves Zoom data to its own database, that data stays in your app until you delete it there.
- **Booking events.** Reflex stores Zoom Scheduler booking events so that they can start your automations, and deletes them automatically after 30 days.

See the [Reflex privacy policy](https://build.reflex.dev/privacy-policy) for details.

## Server-to-Server OAuth

Use a Server-to-Server OAuth app from your own Zoom account when an automation has to run unattended across your whole Zoom account. Open **Data & integrations → Explore → Zoom**. If the form offers connection methods, choose **Advanced**.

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
8. In the Reflex **Zoom** form, paste the values into **Account ID**, **Client ID**, and **Client secret**. Click **Connect**.

These credentials act for the whole Zoom account, so the app has to name a host by email or Zoom user ID to read that person's meetings. In **Explorer**, enter a host email or Zoom user ID to browse that host's records. Keep the client secret out of client-side code. To remove this connection, delete it from the Zoom card in Reflex, then deactivate or delete the Server-to-Server OAuth app in Zoom.

## Support

Email [support@reflex.dev](mailto:support@reflex.dev) for help with the Zoom integration.
