---
tags: Communication
description: Connect a Twilio account to send SMS or place calls from your app.
---

# Twilio

Use Twilio to send a delivery update or place a call from an app. A message can incur charges, so start with a single recipient you control.

## Connect Twilio

1. Open the [Twilio Console](https://console.twilio.com/). Select the account that owns the sending number and copy its **Account SID** and **Auth Token**. Keep the token out of client-side code and use separate credentials for development and production.
2. In your project, open **Data & integrations → Explore → Twilio**.
3. Enter the SID starting with `AC` in **Account sid** and the matching token in **Auth token**. Select **Connect** and enable the saved connection in your app.

## Check delivery

Ask the agent to show the recipient and message before sending, require a confirmation, and display the Twilio message SID afterward. Use an SMS-capable sender and your own verified number for the test. Include the country code.

Look up the SID in the Twilio messaging logs to check delivery. If Twilio rejects the request, check the sender’s messaging capabilities and any recipient restrictions on the account.
