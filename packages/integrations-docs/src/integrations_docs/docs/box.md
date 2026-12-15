---
tags: Data Infrastructure
description: Connect your apps to Box to browse, search, upload, and download files and folders.
---
# Box Integration

The **Box Integration** allows your app to connect to [Box](https://www.box.com/) to work with the files and folders stored there. Once connected, your app can browse folders, search content, upload and download files, and manage shared links.

## What You Can Do

With Box, your app can:
- **Browse folders** and list the files in them.
- **Search content** by name or by text inside documents.
- **Upload and download files** from your app.
- **Create shared links** and read comments and metadata.

## Connect Box to your project

In your project, open **Data & integrations → Explore** and select the **Box** card.

### Sign in with Box

If the card offers **Connect account**, select it and sign in with Box. Your app uses the signed-in account's access, limited to the permissions you grant. Enable the saved connection in the app that will use it.

### Use a Box Platform App

1. Open the [Box Developer Console](https://app.box.com/developers/console) and click **Create Platform App**.
2. Choose **Custom App**, then **Server Authentication (Client Credentials Grant)**.
3. On **Configuration**, set the application scopes your app needs, such as reading and writing files, and save.
4. Copy the **Client ID** and **Client Secret** from **Configuration**, and the **Enterprise ID** from **General Settings**.
5. On **Authorization**, submit the app for approval. A Box admin has to authorize it in the Admin Console before it can get a token.

> 💡 The app acts as its own service account, which starts with an empty Box. Invite that account as a collaborator on each folder the app should see. Its email is on the app's **General Settings** tab.

Return to the **Box** card and select **Paste an API key** if the card has tabs. Paste the values you copied into **Client ID**, **Client secret**, and **Enterprise ID**. Select **Connect**, then enable the saved connection in the app that will use it.

#### Notes for a Box Platform App

* **Keep your client secret secure:** Never expose it in client-side code.
* **An empty folder list is usually a sharing gap:** If the app sees no files, check that the service account was invited to the folder.
* **Re-authorize after changing scopes:** A Box admin has to authorize the app again for new scopes to take effect.
