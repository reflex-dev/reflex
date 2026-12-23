---
tags: Organization
description: Verify a company email domain so teammates automatically join your Reflex organization.
---

# Verified Domains & Auto-Join

Verify a company email domain to let people with matching addresses join automatically or sign in through your identity provider. On the Enterprise plan, an organization admin can open **Organization settings → Domains** to start.

For example, verifying `acme.example.com` lets people with addresses like `alex@acme.example.com` join when **Auto-join** is enabled. To point a published app at a web address, follow [Custom Domains](/docs/hosting/custom-domains/).

## How it works

1. Claim a domain your company owns.
2. Prove ownership by adding a DNS record.
3. Once verified, people with an email on that domain join automatically, including both new sign-ups and existing Reflex users.

## Claiming and verifying a domain

Select **Add domain** and enter the domain to claim, such as `acme.example.com`. It appears with a **Pending** status and a set of DNS instructions.

To verify ownership, add the **TXT record** shown (its Type, Name, and Value) with your DNS provider, where you manage your domain. Return to the pending domain in Reflex and select **Verify**. Check for **Verified** before setting up single sign-on.

````md guide-frame
![A pending domain with the TXT record to add at your DNS provider and the Verify button.](/docs/platform-guides/org-domain.png)

Copy the TXT record into your DNS provider, then return here to verify ownership.
````

````md guide-callout tip
### DNS changes take a little time

After you add the record, it can take a few minutes to propagate. If verification fails at first, wait and try again.
````

Only one organization can verify a given domain.

## Auto-join

Once a domain is verified, **auto-join** is on by default:

- **New people** who sign up with an email on the domain join the organization automatically.
- **Existing Reflex users** with a matching email are added too.

Turn auto-join **off** with the toggle to stop adding new people while keeping the domain verified. Use this to pause onboarding without removing the domain.

### Syncing existing members

If a domain shows **Sync incomplete**, some existing users on it haven't been added yet. Select **Sync members**, then check the member list for the people you expected to join.

### When you're out of seats

If auto-join would add someone but the organization has no free [seats](/docs/ai/organization/members/), their status under **Organization settings → Members** is **Awaiting seat**. When a seat is available, select **Activate**. Then grant [project access](/docs/ai/organization/project-access/) directly or through a team.

## Removing a domain

Select **Remove domain** on its card, then **Remove** to confirm. New people on that domain stop joining automatically, but existing members keep their access. You can claim the domain again later.

## Domains and single sign-on

A verified domain is also required for [single sign-on](/docs/ai/organization/sso/). To have your team sign in through your identity provider, verify the domain first, then set up SSO. The Single sign-on card sits on this page, below your domains.

## Related

- [Single sign-on (SSO)](/docs/ai/organization/sso/) — sign in through your identity provider.
- [Members & seats](/docs/ai/organization/members/) — seats and the awaiting-a-seat queue.
