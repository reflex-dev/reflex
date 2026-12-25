# Custom Domains

Add a domain you control to a published app. Custom domains are available on the Pro and Enterprise plans. On Google Cloud Run, custom domains are incompatible with [`full_deploy`](/docs/hosting/config-file/#full-deploy). Serve the frontend from the Reflex CDN to use a custom domain.

## Add the Domain

1. Open **Apps** in the project and select your app.
2. In **Production**, select **Add your domain** in the **Domains** row. For an app deployed from the CLI, open **Custom domain**.
3. Enter the domain, such as `app.example.com` or `example.com`.
4. Select **Add domain**.

````md guide-frame
![Custom domain for a CLI deployment, with the domain field, DNS changes and verification steps.](/docs/platform-guides/domains.png)

This example shows the Custom domain screen for a CLI deployment. Enter the exact hostname visitors will use, including any subdomain.
````

An app serves one custom domain. To reach it from both `example.com` and `www.example.com`, add one of them here and set up a redirect for the other at your DNS provider.

## Change DNS Records

After the domain is added, Reflex shows the records that domain needs, with a copy button for each name and value. Add them at the DNS provider that manages the domain.

| Record | Type | What it does |
|---|---|---|
| Routing record | `CNAME` for a subdomain, `A` for a root domain | Sends visitors of the domain to your app. |
| Certificate record | `CNAME` on `_acme-challenge.<your domain>` | Lets Cloudflare issue and renew the HTTPS certificate. |
| Ownership record | `TXT` | Proves you own the domain. Only needed to verify before the routing record is live. |

A root domain such as `example.com` cannot hold a `CNAME`, so Reflex shows an `A` record for it. If your DNS provider supports `ALIAS` or CNAME flattening at the root, a `CNAME` to the value shown for subdomains also works.

- Copy the name and value exactly.
- Some DNS providers automatically append the root domain to the name; avoid entering it twice.
- If the domain already has an `A` or `CNAME` record for the same name, replace it rather than adding a second one.
- If the domain's DNS is hosted on Cloudflare, set the routing record to **DNS only** (grey cloud), so it points at Reflex directly rather than through your own proxy.

Use the records shown in the dashboard for your app rather than values from an example or another deployment.

## Verify

The **Verification** step checks your DNS and Cloudflare's status and says what is still missing: each record shows whether it was found, is not there yet, or is set to a different value. Use **Check now** to re-run the check after changing records. DNS changes usually appear within minutes, sometimes up to a few hours.

Common states:

- **No DNS records found yet**: the records have not been added, or have not propagated yet.
- **Currently points to ...**: the domain still has a record pointing at other hosting. Replace it with the routing record shown.
- **Waiting for Cloudflare to confirm ownership**: the records are in place and verification is in progress.
- **Cloudflare needs the certificate record**: ownership is confirmed but the `_acme-challenge` record is missing, so no HTTPS certificate can be issued.
- **Cloudflare refused this hostname**: the domain is already attached to another Cloudflare account. Remove it there, then remove and re-add it here.

Once the domain is verified, deploy the app again to activate it. The verified domain then appears on the app's **Deployment** page.

If you are stuck, **Get help** in the Verification step opens a support chat and copies a summary of the check for you to paste in.
