---
tags: DevTools
description: Find Lucidchart diagrams and Lucidspark boards, read their contents, or export a page as an image.
---

# Lucid

Find Lucidchart diagrams and Lucidspark boards, read their contents, or export a page as an image.

## Connect Lucid to your project

In your project, open **Data & integrations → Explore** and select the **Lucid** card.

### Sign in with Lucid

If the card offers **Connect account**, select it and sign in with Lucid. Your app uses the signed-in account's access, limited to the permissions you grant. Enable the saved connection in the app that will use it.

### Use a Lucid API key

1. Open the [Lucid developer portal](https://lucid.app/developer) and select **API keys**. Your Lucid account admin may need to turn on developer tools for you first.
2. Create a key and select the grants your app needs, such as reading documents or creating them.
3. Copy the key before you leave the page. Lucid shows it only once. The key acts as its creator within the grants you selected. Keep it out of client-side code.


Return to the **Lucid** card and select **Paste an API key** if the card has tabs. Paste your API key into **API key**. Select **Connect**, then enable the saved connection in the app that will use it.

## Check the connection

Search for a known document, then open one page in the app. If the title appears but the page is unavailable, check how you connected.

- **Signed in with Lucid** — Open the document with the same account and check its sharing permissions.
- **API key** — Check the key owner’s document access and the key’s grants. If a grant is missing, create a replacement key with that grant and update the connection.
