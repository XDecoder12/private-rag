import struct

from fastapi.testclient import TestClient

from app.main import app


def test_installable_dashboard_assets():
    client = TestClient(app)
    for page in ("/ui/", "/ui/login.html"):
        assert 'src="install.js"' in client.get(page).text
    for script in ("install.js", "worker.js"):
        response = client.get("/ui/" + script)
        assert response.status_code == 200
        assert "javascript" in response.headers["content-type"]
    manifest = client.get("/ui/manifest.webmanifest").json()
    assert manifest["scope"] == manifest["start_url"] == "/ui/"
    assert manifest["display"] == "standalone"
    sizes = {icon["src"]: icon["sizes"] for icon in manifest["icons"]}
    sizes["icon-180.png"] = "180x180"
    for file, size in sizes.items():
        icon = client.get("/ui/" + file)
        assert icon.headers["content-type"] == "image/png"
        assert struct.unpack(">II", icon.content[16:24]) == tuple(map(int, size.split("x")))
