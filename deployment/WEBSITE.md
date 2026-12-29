# Website login pilot

Use a dedicated ngrok HTTPS endpoint and a trusted Windows host. Only the login
page, its CSS and its login script are public. The origin trusts the last
X-Forwarded-For and X-Forwarded-Proto values added by the local ngrok agent.
Do not insert another proxy or rewrite Host. Local processes can forge those
headers, so IP restrictions supplement mandatory account authentication.
See https://ngrok.com/docs/gateway/endpoints/http for upstream headers.

## Before first use

1. Back up the central access.sqlite3 using a consistent SQLite backup. Website
   initialization adds website_* tables and revocation triggers. Ensure that
   ngrok processing login and application traffic is approved. Use synthetic
   data until browser testing passes. Turn off ngrok request inspection.
2. Start the local administrator dashboard with the updated Python code.
   Sign in at http://127.0.0.1:8000/ui/#devices and open Accounts on a registered
   device or email entry. Website access defaults to OFF for every account.
   Use Website access to choose ANY, a comma-separated list of public IPs or
   CIDRs, or OFF. Saving signs out existing website sessions for that account.
   The parent entry must allow dashboard access and the assigned role.
   The parent email or hotspot address is an account grouping, not proof of
   email ownership or a public IP restriction. No firewall sync is needed.
3. From PowerShell at the project root, set RAG_PUBLIC_HOST to the assigned
   bare ngrok hostname, without scheme, port or path. Run in a dedicated window.

       $env:RAG_PUBLIC_HOST = 'replace-with-assigned-host.ngrok-free.app'
       .\.venv\Scripts\python.exe -B -m deployment.website

4. Only after approval, connect the dedicated ngrok HTTPS endpoint to
   http://127.0.0.1:8445 with the original host preserved and inspection disabled.
   Never forward the local admin, hotspot, JWT, storage or inference ports.
   Use a fresh browser to check login, denial from unapproved networks,
   permitted documents, uploads, logout, revocation and rate limits. Check the
   existing desktop client separately. This is a single-host pilot.

Sessions expire after 30 minutes idle or eight hours total. Limits count all
login attempts, including successes, per account (5/5 min), IP (10/min) and
globally (100/min). Upload requests require Content-Length and are limited to
8 MiB including multipart overhead. Logout and expiry block subsequent requests,
not operations already in progress. Administrators can use document management
online. Account and firewall controls remain outside the website.

Stop ngrok and the dedicated website process to take the site offline. Existing
local, hotspot and JWT launchers are independent. Revoke grants before restarting
if sessions must be invalidated. Do not restore an old database over newer users.
