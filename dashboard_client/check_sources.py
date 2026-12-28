"""Check the served workspace through the same pinned HTTPS route as the desktop client."""
import sys

import httpx

from gateway import CENTRAL, TLS


def main():
    checks = (
        ("/ui/", 'id="sourceList"', "Sources panel"),
        ("/ui/workspace.js", "payload.document_ids", "Selection sent to chat"),
        ("/ui/workspace.js", "doc.selectable", "Shared library status fix"),
    )
    ok = True
    with httpx.Client(verify=TLS, trust_env=False, timeout=8, headers={"Cache-Control": "no-cache"}) as client:
        pages = {}
        for path, marker, label in checks:
            if path not in pages:
                try:
                    response = client.get(CENTRAL + path)
                except httpx.HTTPError as exc:
                    print(f"Cannot verify dashboard ({type(exc).__name__}). Check Wi-Fi, host and certificate.")
                    return 2
                if response.status_code != 200:
                    print(f"Cannot verify {path} (HTTP {response.status_code}). Check access on the host.")
                    return 2
                pages[path] = response.text
            present = marker in pages[path]
            print(f"{label}: {'present' if present else 'missing'}")
            ok = ok and present
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
