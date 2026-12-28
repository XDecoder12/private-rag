import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import httpx
import gateway


class ClientChecks(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(gateway.app,base_url="http://127.0.0.1:8080")

    def test_offline(self):
        with patch.object(httpx.AsyncClient,"request",side_effect=httpx.ConnectError("offline")) as upstream:
            response=self.client.post("/documents/upload?corpus=research",files={"file":("sample.txt",b"example")})
            self.assertEqual(response.status_code,503)
            upstream.assert_awaited_once()
            self.assertEqual(upstream.call_args.args[1],gateway.CENTRAL+"/documents/upload")
            self.assertEqual(upstream.call_args.kwargs["params"],[("corpus","research")])

    def test_untrusted_origin(self):
        self.assertEqual(self.client.post("/access/login",headers={"origin":"https://other.invalid"}).status_code,403)
        self.assertEqual(self.client.get("/ui/",headers={"host":"other.invalid"}).status_code,403)

    def test_hosted(self):
        with patch.object(gateway,"PUBLIC","https://dashboard.example"), patch.object(
            httpx.AsyncClient,"request",return_value=httpx.Response(200,headers={"set-cookie":"rag_session=abc; Secure; HttpOnly"})
        ) as upstream:
            c=TestClient(gateway.app,base_url="https://dashboard.example")
            r=c.post("/access/login",json={},headers={"origin":"https://dashboard.example"})
            self.assertEqual(r.status_code,200)
            self.assertIn("Secure",r.headers["set-cookie"])
            self.assertEqual(upstream.call_args.args[1],gateway.CENTRAL+"/access/login")


if __name__=="__main__":
    unittest.main()
