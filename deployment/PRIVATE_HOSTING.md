# Private browser access for Private RAG

This guide covers the optional Cloudflare Access deployment. For the separate website gateway, see [Website login](WEBSITE.md). Both assume an existing central host. The machine-specific launchers in `output/local-dashboard/` are excluded from Git.

## Upgrading the shared dashboard

Before starting an existing legacy installation, preserve the private file
`output/local-dashboard/legacy-access.local.json`. It contains an `owner`
username and a `devices` object mapping approved hotspot addresses to labels.
Only entries marked legacy in SQLite can use this owner exception. New
installations without this file have no legacy exception. For a first import
also retain the original private `device-access.json`. Keep both outside Git.

In the host's existing `shared.py`, include `/access/request` and `/access/grants` alongside `/access/me` in the authenticated viewer path list. Keep the existing identity and device checks. The application handles POST requests for access and GET requests for the signed-in viewer's own grant statuses. Keep `/access/requests` and `/access/decision` admin-only. Restart the shared launcher after updating it.

Students and employees can see document names. Both roles need shared access or an individual approval to retrieve content. Review existing sharing settings before rollout because employees previously had automatic access. Administrators can review pending requests at `/ui/#requests`.

## Local dashboard

Open [Device access on the central laptop](http://127.0.0.1:8000/ui/#devices) and sign in as Admin. The Windows shortcut opens the same protected page. The frontend and API both require administrator access. Each administrator can grant full administration to others, delete accounts and manage documents. Give this role only to trusted administrators.

- **Add device** accepts an IPv4 client on the current hotspot. Select roles and record the one-time passwords. Approve the host's Windows elevation prompt when the active IP list changes. If cancelled, app permissions are saved and **Sync firewall** retries the Windows changes. Revocation still blocks the app.
- **Accounts** adds a login, resets a password or deletes a login. Enable the matching role on the card. Resetting a password invalidates the old password and signs out that account. Old Windows password helper files may contain obsolete values after a reset.
- **Allow access** pauses or restores an entry. Save to revoke sessions. Re-enabling requires a fresh login. Deleting an entry removes its assigned users, access grants and sessions. It preserves the document library and the local owner account. The two original devices retain their legacy owner-login behavior while Admin is enabled.
- **Add email** records a person in the local application allowlist and creates their dashboard login. This does not invite them, publish a URL, contact a provider or open a Windows port. Email entries apply only to the separate identity gateway. There is no automatic migration of hotspot credentials.
- Windows firewall rules apply to the hotspot listener. For browser access the identity provider and the dashboard's local email allowlist are independent layers. A hotspot IP block does not revoke a separate email entry. Disable both entries if a person has both.

## Proposed route after approval

Browser → Cloudflare Access with organizational multi-factor authentication → Cloudflare Tunnel → identity gateway on Windows loopback → dashboard login → local application.

The origin validates the signed application assertion, issuer, audience, expiry and email before checking the local allowlist. A valid assertion alone cannot open the application for an unlisted or suspended person. Sessions and roles are tied to the verified email. Email identifies a person, not a particular physical device.

Cloudflare would handle traffic including prompts, uploads, answers, login requests and generated credentials. Review data classification, TLS termination, logging, geography and retention before use. Storage and inference stay on the laptop. The laptop must stay awake with its services running. If third-party processing is prohibited, keep the current private network deployment.

## Deployment checklist for an authorized operator

1. Obtain an approved domain, provider tenant, identity provider and policy for this dataset. Use a dedicated hostname in the approved domain. Keep the admin recovery path on the Windows host.
2. Create a [self-hosted Access application](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/) covering the whole hostname, including login, API and static paths. Configure [Access policies](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/) for named users or an approved group with MFA at the identity provider. Exclude bypass rules, broad domain grants and service-token access. Use a short session lifetime. Disable edge caching for the entire hostname.
3. In the local dashboard choose **Add email** and enter a test user's exact verified email. Start with Student. Share the generated login privately. Adding local users does not edit the provider's policy.
4. Configure these process variables for the dedicated origin. Use the bare application hostname for RAG_PUBLIC_HOST, the team subdomain only for RAG_ACCESS_TEAM, the application's audience tag for RAG_ACCESS_AUD, and 1 for RAG_ENABLE_IDENTITY_GATEWAY. Keep provider secrets outside Git. Run the project virtual environment's Python with `-B -m deployment.identity_gateway` from this checkout. The origin listens only on 127.0.0.1 port 8444. The service uses the provider's public signing keys for [JWT validation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/). Do not enable untrusted proxy headers.
5. After verification use a [named tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/) on this host. Route only the protected hostname to loopback HTTP port 8444, preserving the hostname. Reject unmatched routes. Do not target port 8000, 8443, Ollama, SQLite or Qdrant. No inbound public firewall opening or router port forwarding is needed.
6. Pilot with synthetic data. Confirm unsigned requests fail at the origin, an unapproved browser cannot see the dashboard login, a locally unlisted identity gets denied, and an approved user must still sign in. Verify wrong-role rejection, access revocation in an open session, document permissions, upload limits and long-running answers. Confirm the normal hotspot still works before considering real data.
7. To withdraw external access, disable the tunnel route, stop the connector and loopback gateway, revoke provider sessions and disable relevant email entries. Keep the Access policy until the route is gone. Local Windows access remains available.

The isolated tests exercise application behavior with simulated tokens. Actual provider configuration, MFA, network routing, timeout limits and external browser behavior require a separately approved pilot.
