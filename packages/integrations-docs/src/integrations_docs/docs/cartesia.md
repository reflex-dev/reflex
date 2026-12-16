---
tags: AI
description: Generate spoken audio from text with a Cartesia voice.
---

# Cartesia

Generate spoken audio from text with a Cartesia voice.

## Connect Cartesia

1. Create a key under [API Keys](https://play.cartesia.ai/keys) in the Cartesia Playground.
2. In your project, open **Data & integrations → Explore → Cartesia**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a text field and a Generate audio button. Use Cartesia to read the text and put the result in an audio player.
```

In **Preview**, try “Order 104 is ready.” Play it back and check that the number is audible. If a request succeeds but playback fails, check the audio format the player receives.
