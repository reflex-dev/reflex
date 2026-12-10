---
tags: Communication
description: Connect your apps to Zoom to find meetings, open recordings, transcripts, and summaries, schedule meetings, and start workflows from Zoom Scheduler bookings.
---

# Zoom Integration

The **Zoom Integration** connects the apps you build in Reflex Build to [Zoom](https://zoom.us/). Sign in with your Zoom account through the **Reflex Build** Zoom app, or let each person who uses your app sign in with their own. Once connected, your app can list meetings, show who attended, open recordings, transcripts, and AI Companion summaries, and schedule meetings.

## What You Can Do

With Zoom, your app can:
- List a user's scheduled meetings and cloud recordings.
- See who attended a past meeting.
- Open recording files, transcripts, and **AI Companion** meeting summaries.
- Schedule, change, and cancel meetings, if you grant **Read and manage meetings**.
- Start a workflow when someone books or cancels on your Zoom Scheduler page, if you grant **Read meetings and receive bookings**.

## Prerequisites

- A [Reflex Build](https://build.reflex.dev/) account, and an app you can edit.
- A Zoom account. Recordings, transcripts, and summaries exist only if your Zoom plan includes them and you turn on cloud recording, audio transcripts, or AI Companion meeting summaries in Zoom.
- Bookings need a [Zoom Scheduler](https://www.zoom.com/en/products/scheduler/) page.

## Adding the App

Choose whose Zoom account the app uses.

### Shared account

The app reads one Zoom account, yours or a team account, for everyone who uses it.

1. In Reflex Build, open your app's **Integrations** tab and select the **Zoom** card.
2. Choose **Shared account**.
3. Pick an access level:
   - **Read meetings and materials**: read your meetings, who attended, and their recordings, transcripts, and summaries. It can't change anything.
   - **Read and manage meetings**: everything above, plus schedule, update, and delete meetings. It can't change account settings.
   - **Read meetings and receive bookings**: read access, plus start workflows when someone books or cancels on your Zoom Scheduler page. It can't change anything.
4. Click **Connect Zoom account**. Sign in to Zoom, review the permissions, and click **Allow**.

The card shows the account as **Connected**. Every app in the project that uses this Zoom integration can read this account. Reflex Build keeps the sign-in itself, so no Zoom key is stored in your app's code.

### Personal accounts

Each person who uses your app signs in with their own Zoom account and sees only the meetings that account can access.

1. Open your app's **Integrations** tab and select the **Zoom** card.
2. Choose **Personal accounts** and click **Build personal Zoom sign-in**.

Reflex Build adds a Zoom sign-in step to your app. It starts with read access. If your app schedules or changes meetings, it asks each person before it requests the manage permissions.

## Usage

Describe what you want in the chat, for example:

- "Show my upcoming Zoom meetings with a join button."
- "List last week's recorded meetings and show each transcript and AI Companion summary."
- "Add a form that schedules a 30-minute Zoom meeting."

To check a connection before you build, open **Data & integrations → Connections → Zoom** and select the connection.
- **Explorer** shows the **Permissions** Zoom granted, your **Meetings**, and **Cloud recordings** from the last 28 days.
- **Playground** answers questions about those meetings and recordings.
- **Request** tries a read-only Zoom API call.

### Start workflows from Zoom Scheduler bookings

1. Connect Zoom as a shared account with **Read meetings and receive bookings**.
2. In your app's workflows, add a trigger and choose **Zoom bookings**.

When someone books or cancels on your Zoom Scheduler page, Zoom notifies Reflex Build and the workflow runs. The trigger needs no URL or secret of its own. It is different from the **Zoom** webhook trigger, which receives events from a Zoom app of your own and needs that app's URL and Secret Token. See [Workflows](/docs/ai/features/workflows/).

## Removing the App

You can remove Zoom access from Reflex Build or from Zoom.

**From Reflex Build (shared account).** Open the **Zoom** card, click **Sign out account**, and confirm. Reflex Build revokes its access at Zoom and deletes its stored sign-in. Every app that uses the integration stops reading Zoom until someone connects an account again. To detach Zoom from one app but keep the account for the others, use **Remove from app**.

**From Reflex Build (personal accounts).** Each person disconnects Zoom inside your app. Reflex Build revokes that person's access at Zoom and deletes their stored sign-in. Other people keep their connections.

**From Zoom.** Sign in to the [Zoom App Marketplace](https://marketplace.zoom.us/), click **Manage → Added Apps**, find **Reflex Build**, and click **Remove**. Zoom revokes the access right away, and Reflex Build can no longer read your Zoom account until you connect again. To also delete the stored sign-in, sign out the account in Reflex Build.

### What happens to your data

- **Sign-in tokens.** Reflex Build encrypts your Zoom access and refresh tokens before it stores them, and deletes them when you sign out or disconnect.
- **Meeting data.** Reflex Build reads meetings, recordings, transcripts, and summaries from Zoom when your app or the Builder asks for them. It does not sync or keep a separate copy of your Zoom account. What you open in the Builder's chat or Playground stays in your workspace's history. If your app saves Zoom data to its own database, that data stays in your app until you delete it there.
- **Booking events.** Reflex Build stores Zoom Scheduler booking events so that they can start your workflows, and deletes them automatically after 30 days.

See the [Reflex Build privacy policy](https://build.reflex.dev/privacy-policy) for details.

## Advanced: Server-to-Server OAuth

Use a Server-to-Server OAuth app from your own Zoom account when a workflow has to run unattended across your whole Zoom account. Choose **Advanced** on the Zoom card.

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
8. In Reflex Build, open the **Zoom** card, choose **Advanced**, and paste the values into **Account ID**, **Client ID**, and **Client secret**. Click **Connect**.

These credentials act for the whole Zoom account, so the app has to name a host by email or Zoom user ID to read that person's meetings. In **Explorer**, enter a host email or Zoom user ID to browse that host's records. Keep the client secret out of client-side code. To remove this connection, delete it from the Zoom card in Reflex Build, then deactivate or delete the Server-to-Server OAuth app in Zoom.

## Support

Email [support@reflex.dev](mailto:support@reflex.dev) for help with the Zoom integration.
