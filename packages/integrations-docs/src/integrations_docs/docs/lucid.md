---
tags: DevTools
description: Connect your apps to Lucid to search, read, create, and export Lucidchart and Lucidspark documents.
---
# Lucid Integration

The **Lucid Integration** allows your app to connect to [Lucid](https://lucid.co/) to work with Lucidchart diagrams and Lucidspark boards. Once connected, your app can list documents, read what a diagram contains, export pages as images, and create new documents.

## What You Can Do

With Lucid, your app can:
- **Search documents** by keyword, product, or date.
- **Read a diagram's contents**: its pages, shapes, and lines.
- **Export a page as an image** to show a diagram inside your app.
- **Create documents** and organize them in folders.

## Connect Lucid to your project

In your project, open **Data & integrations → Explore** and select the **Lucid** card.

### Sign in with Lucid

If the card offers **Connect account**, select it and sign in with Lucid. Your app uses the signed-in account's access, limited to the permissions you grant. Enable the saved connection in the app that will use it.

### Use a Lucid API key

1. Open the [Lucid developer portal](https://lucid.app/developer) and select **API keys**. Your Lucid account admin may need to turn on developer tools for you first.
2. Create a key and select the grants your app needs, such as reading documents or creating them.
3. Copy the key now: Lucid shows it only once.

> 💡 A key acts as the person who created it, and only with the grants it was given. Create it from the account whose documents your app should see.

Return to the **Lucid** card and select **Paste an API key** if the card has tabs. Paste your API key into **API key**. Select **Connect**, then enable the saved connection in the app that will use it.

#### Notes for a Lucid API key

* **Keep your key secure:** Never expose your Lucid API key in client-side code.
* **A missing grant looks like a refusal:** If the app can list documents but not read or create them, create a new key with the grants it needs and update the Lucid connection in Reflex Build. Lucid does not let you change the grants of an existing key.
* **Share it across projects:** Move the connection to your organization to reuse one Lucid key in every project.
