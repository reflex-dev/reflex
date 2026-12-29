---
tags: Data Infrastructure
description: Browse files, search folders, and share links from Box.
---

# Box

Browse files, search folders, and share links from Box. Choose the identity that should own these requests.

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


Return to the **Box** card and select **Paste an API key** if the card has tabs. Paste the values you copied into **Client ID**, **Client secret**, and **Enterprise ID**. Select **Connect**, then enable the saved connection in the app that will use it.

## Check the connection

Open a test folder from your app and compare a filename with Box. If the listing is empty, check how you connected.

- **Signed in with Box** — Check that the same account can open the folder in Box.
- **Platform App** — Find the service account email under **General Settings** and invite it as a collaborator on the folder. A Box admin must approve any new scopes before they take effect.
