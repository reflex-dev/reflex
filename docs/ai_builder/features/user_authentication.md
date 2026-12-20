---
tags: Platform
description: Let people sign in to your app with their Reflex account, choose who is allowed in, and see who has signed up.
---

# User Authentication

Use **Auth** to let people sign in to an app with a Reflex account. You can control who gets in, customize the sign-in page, and review who has used the app. Signing in identifies a person. Your app still decides which records that person may read or change.

````md guide-callout note
### Plan availability

Restricting **Who can sign in** is an Enterprise feature. If the options are unavailable on your plan, check with your organization admin or [contact sales](https://reflex.dev/pricing/).
````

## Add sign-in to your app

In the app’s thread, ask the agent to add sign-in.

```text prompt
Let people sign in to this app with their Reflex account, and show their name once they do.
```

You can also open the app under **Apps**, select **Auth**, and choose **Add sign-in to this app**. In a thread, use **+** → **Auth** for the app. If you work in a draft, review the sign-in changes when you [save to main](/docs/ai/features/apps-and-threads/#review-and-save).

````md guide-frame 960
![The Auth tab for an app without sign-in and the Add sign-in to this app button.](/docs/platform-guides/auth.png)

Open Auth for the app you want to protect, then add sign-in.
````

The app uses OpenID Connect through `reflex-enterprise`. Reflex sets `OIDC_ISSUER_URI` and `OIDC_CLIENT_ID`. You can check both values and the **Sign-in return URLs** under **Auth**. This setup requires no client secret.

````md guide-callout warning
### Anyone with a Reflex account can sign in by default

Before sharing a private app, choose who can sign in and test the restriction with a second account.
````

## Choose who can sign in

The **Who can sign in** setting decides which accounts the app will admit:

| Setting | Who gets in |
| --- | --- |
| **Anyone** | Anyone with a Reflex account |
| **Project members** | Anyone with access to this app's project, including teams granted access |
| **Invite only** | The addresses you invite, plus anyone who can edit the app |
| **Just the team** | Only people who can edit the app |

````md guide-frame 960
![Who can sign in offers Anyone, Project members, Invite only, and Just the team.](/docs/platform-guides/auth-options.png)

Choose who can sign in before you share the app’s URL.
````

Choose **Project members** if everyone in a project should have access. Choose **Just the team** if access should follow edit permission on this app. These settings follow membership changes automatically.

Narrowing access signs everyone out. Anyone who still qualifies can sign back in and may skip the consent screen if they previously approved the app.

## Invite specific people

Under **Invite only**, add an address to the list and that person can sign in the next time they try. They do not need a Reflex account first: signing in creates one, and the invite is matched on the address.

The list shows when each invite was created and whether it has been taken up. Withdrawing an invite removes it and ends whatever session it admitted.

Under **Invite only**, a person who can edit the app can still sign in after their invite is withdrawn. Block that person to revoke access regardless of how they qualify.

## See who has signed in

The **Users** section lists people who have granted the app access to their identity. A person can appear here before completing sign-in.

- **Person** — their name and email.
- **First consented** — when they first approved this app.
- **Last active** — their most recent token activity, which is as often a silent refresh as a sign-in.
- **Status** — whether they are blocked.

Search by email to find a person. **Export CSV** downloads the full list with each person’s Reflex user ID, email, name, consent and activity timestamps, and block status.

### Test your access settings

Open the app in a separate browser profile. Sign in with an allowed test account and check that it appears under **Users**. For a restricted app, try a second account outside the allowed group. Confirm it cannot open the app. An editor can still sign in under **Invite only**, so choose a non-editor for the second test.

## Block someone

Under **Users**, block a person to prevent future sign-ins even if they qualify through a role or invitation. Unblocking lets them sign in again.

````md guide-callout warning
### A block can take up to 30 minutes to reach a running session

Reflex revokes the session immediately. An app with a cached identity may continue to allow access until it checks again.
````

## Customize the sign-in page

People sign in on a Reflex-hosted page. The **Sign-in page** section decides what that page says about your app:

- **Display name** — defaults to the app's name.
- **Note** — optional, shown under the heading. Use it for something the person needs to know before they sign in, such as which address to use.
- **Logo** — shown beside the name.

````md guide-frame 960
![Sign-in page settings for the display name, note, logo and Save button.](/docs/platform-guides/app-brand.png)

Check the app name, note, and logo that people will see when signing in.
````

## How long people stay signed in

Access expires after an hour and is renewed silently, so nobody is asked to sign in hourly.

````md guide-callout warning
### A session lasts at most 7 days

The renewal credential is stored in a browser cookie that expires after 7 days, so a session survives at most a week without a fresh trip through the sign-in page, even when the app renews its access token.
````

Signing out of your app clears its own session only. It does not sign the person out of Reflex, or out of any other app they are using.

## Read the signed-in user in your app

Use the signed-in person’s name or picture in the interface. Check their identity on the server before reading or changing their records.

**To show it**, the common claims are Vars on `User`, usable anywhere in a component:

```python
import reflex as rx
from reflex_enterprise.auth import User

rx.hstack(rx.avatar(src=User.picture), rx.text(User.name))
```

`User.name`, `User.email`, `User.sub` and `User.picture` are all available.

**To act on it**, `await User.current()` returns the claims as a dictionary inside an event handler, or `None` when nobody is signed in:

```python
import reflex_enterprise as rxe
from reflex_enterprise.auth import User


@rxe.event
async def add_note(self, form_data: dict):
    user = await User.current() or {}
    owner = user.get("sub")
```

Key your data on `sub` rather than on the email address, so a person who changes their address keeps their data.

Any other claim you want to render needs a computed var on an `AuthUserState` subclass. See [Authentication](/docs/enterprise/auth/example-app/) for that and for authorizing handlers.

````md guide-callout warning
### Decide what somebody may do in backend code, never in the browser

Knowing who a person is and deciding what they may see are two different things. Anything the browser sends can be changed by whoever is using it, so a check that runs in the frontend keeps a page out of sight without keeping the data out of reach. Read the identity server-side and filter there.

````

```text prompt
Only return the current user's own records, filtered on the server by their sub. Do not rely on the frontend to hide other people's rows.
```

## Remove sign-in

Select **Remove sign-in** under **Auth** to disable Reflex sign-in and sign out current users. The app keeps its user list if you add sign-in again.

## Troubleshooting

````md guide-accordion
### Someone cannot sign in

Check **Who can sign in** first. Under **Invite only**, their address has to be on the list, and the match is on the address they sign in with rather than one they forward from. Under **Project members**, they need access to the project. **Just the team** requires edit access to this app. Check **Users** to see whether the person is blocked.

### Someone you blocked is still using the app

Expected for up to 30 minutes, for the reason above. Their next token refresh is refused.

### Sign-in only works in one environment

Open **Auth** and check **Sign-in return URLs**. Reflex uses the app's current preview and deployment addresses at sign-in. If the app was renamed or gained a custom domain, try the current address instead of an old bookmark.

### The tab says sign-in is configured but withdrawn

The app holds the settings while the broker will not complete a login for it, which is what a half-finished removal leaves. Select **Repair**. Nothing is lost and the user list is untouched.

### The Auth tab says the app uses its own sign-in

An identity provider is already connected. To switch to Reflex accounts, use **Remove from app** on the provider's connection for this app, then return to **Auth**. Keep the shared project integration if other apps depend on it.
````

## Request organization and team information

For an app that needs the signed-in member’s organization role or teams, an organization administrator must allow apps to read that information. Each person still consents when the app asks. Use those claims in server-side access checks. See [Policies and Limits](/docs/ai/organization/policies-and-limits/#allow-apps-to-read-organization-membership).

## Related

- [Secrets](/docs/ai/features/secrets/) — store credentials your app needs at runtime.
- [Managing project access](/docs/ai/organization/project-access/) — decide who counts as a project member.
- [Deploy your app](/docs/ai/app-lifecycle/deploy-app/) — sign-in works on the deployed app and in **Preview**.
