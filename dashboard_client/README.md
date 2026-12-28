# Private RAG dashboard client

Use this folder as the frontend entry point. It connects to the existing central dashboard on Vandan's laptop. It has no Qdrant service, model downloads, file store or offline upload queue.

## Windows and VS Code

For Windows x64, extract the desktop ZIP and open Private RAG.exe. It includes its own Python runtime, selects a free loopback port and opens your browser. Keep its window open while using the dashboard. The standalone app is unsigned. Only run a verified copy from the owner.

For source use, install Python 3.11 or newer with Tk. Run Start dashboard.cmd from the extracted folder. The first launch installs the client packages into a virtual environment. If running from a terminal instead, install requirements.txt in a virtual environment and run python desktop.py for the launcher or python gateway.py for the fixed address http://127.0.0.1:8080/ui/. Do not start an independent backend from another checkout.

The default upstream is https://10.162.44.65:8443. This requires a route to the laptop and a source address allowed by its firewall and application. The public certificate in dashboard.crt is used only by this client. Never distribute the host's password files or private keys. Only use a client obtained directly from the owner. Never enter admin credentials on an untrusted device.

## Hosting the dashboard

Deploy the Python gateway as a web service behind an HTTPS reverse proxy. A static file host alone cannot run it. Use a trusted host since it handles credentials and document bytes. The browser uses a single origin for the UI, access, documents, health and chat. Set RAG_DASHBOARD_ORIGIN to the exact public HTTPS origin without a path. Preserve the incoming Host header, pass Content-Length, disable request body caching and disk buffering, and allow 51 MiB requests and long indexing times. Bind the Python process only to the private reverse proxy interface. For a proxy on the same machine run the following from the client directory.

    python -m uvicorn gateway:app --host 127.0.0.1 --port 8080 --no-access-log

Configure a private route from the hosting service to the laptop first, for example a managed VPN or a private tunnel terminating on the laptop. Explicitly allow the gateway's source IP in the laptop firewall and shared.py. Keep the origin matching the server certificate. If the central address changes, update its listener, Host check, firewall, certificate and RAG_CENTRAL_ORIGIN together. RAG_CA_FILE can select a replacement public CA in DER format. Do not expose Qdrant, Ollama or the owner-only localhost port. Existing student accounts are bound to their Wi-Fi addresses. A hosted gateway with one source IP needs account policy changes for multiple student accounts.

## Verification

An authorized upload should appear in the central dashboard Library, in the host project's data/uploads/ folder with an ID prefix, and in ongc_knowledge_base. Refresh Library to see another person's uploads. An interrupted upload may have reached the server. Check the library before retrying. If the laptop is offline, this client returns an error and never writes to another database.

## Verify source selection on Windows

The desktop client proxies the central host's UI and API. Updating a client checkout alone cannot update the page. On an allowed machine with the client dependencies installed, run this from the repository root with the client or project Python environment active.

    python dashboard_client/check_sources.py

This checks the served HTML and JavaScript over the configured HTTPS route without sending credentials or fetching documents. Exit 0 means all three UI markers are present. Exit 1 means at least one was missing. Exit 2 means the host could not be verified. A sign-in page served instead of the workspace can also hide the markers.

On the central machine, verify the running process uses the intended checkout and that the shared HTTPS service serves its app/web folder. Restart the host application after deploying backend changes. Rebuild the host image if it contains a copy of the source. Keep the existing certificate, firewall, allowed IPs and shared storage. Reopen the client and press Ctrl+F5. The repository client forwards pages dynamically. A separately packaged build may differ.

After sign-in, use New chat or Choose sources in Documents. Check the collection name above the list. The library may display additional documents without access or without an index. Test one existing indexed document and one new upload separately, checking the filename and page in each answer. A selection is local to a chat in one browser and clears on reload. The shared library and access rules are managed by the server.
