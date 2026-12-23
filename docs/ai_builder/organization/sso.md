---
tags: Organization
description: Set up single sign-on (SSO) so your team signs in to Reflex through your company identity provider using SAML or OIDC.
---

# Single Sign-On (SSO)

Use single sign-on (SSO) to let members sign in to Reflex through your company's identity provider. Reflex supports SAML and OIDC. To add and remove members through your directory, configure [directory sync (SCIM)](/docs/ai/organization/provisioning/) separately.

## Before you begin

An organization admin on the Enterprise plan can configure SSO. Open **Organization settings → Domains** and [verify the email domain](/docs/ai/organization/domains/) used by your team. Review **Auto-join** if you also want people with matching email addresses to join the organization.

## Setting up SSO

1. In **Organization settings → Domains**, find **Single sign-on**. If **Enable SSO** is disabled, check that the domain shows **Verified**.
2. Select **Enable SSO**, then **Configure identity provider**. Follow the provider setup steps to exchange the SAML or OIDC settings.
3. Check the **Enabled** status, then have a member with a verified-domain email sign in from a separate browser session. Confirm that the provider returns them to the correct Reflex organization.

## How members sign in

**Enable SSO** makes the identity provider available. **Require SSO** makes that sign-in method mandatory for members on verified domains, with the exceptions you configure.

````md guide-callout warning
### Keep an emergency sign-in available

Before turning on **Require SSO**, open **Break-glass exclusions** and enter the login ID of an organization admin who needs emergency access. Select **Add**. Confirm that this admin can sign in independently of the provider. Keep an excluded admin available when changing roles or removing members.
````

After turning on **Require SSO**, test sign-in with a regular member as well. If someone leaves your company, disable their account in the identity provider and check that SCIM has removed their membership. Without SCIM, [remove them in Reflex](/docs/ai/organization/members/#removing-a-member).

## Disabling SSO

In **Organization settings → Domains → Single sign-on**, select **Disable** and confirm. Members go back to signing in with their usual method, and your provider configuration is removed from Reflex.

Existing members keep their organization access. You can disable SSO even after a plan change.

## Related

- [Verified domains & auto-join](/docs/ai/organization/domains/) — the prerequisite for SSO.
- [Directory sync (SCIM)](/docs/ai/organization/provisioning/) — provision and deprovision members from an identity provider.
- [Members & seats](/docs/ai/organization/members/) — manage who belongs to the organization.
