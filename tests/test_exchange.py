from contextlib import closing
import http.client
import os
from pathlib import Path
import ssl
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import quote_plus


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp.name, "LOCALAPPDATA": tmp.name}):
            import syncow_link as link
        self.link = link
        link.HOME = self.folder
        link.DOWNLOADS = self.folder / "received"
        link.pending.clear()
        tls, _, link.token = link.identity()
        self.server = link.Server(("127.0.0.1", 0), link.Handler)
        self.server.tls = tls
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.context = ssl.create_default_context(cafile=str(self.folder / "certificate.pem"))
        self.context.check_hostname = False

    def request(self, method, path, body=None, name=""):
        headers = {"Authorization": "Bearer " + self.link.token, "X-Name": quote_plus(name)}
        with closing(http.client.HTTPSConnection("127.0.0.1", self.server.server_port,
                                         context=self.context, timeout=5)) as conn:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()

    def test_text(self):
        data = "Привет, Linux".encode()
        self.assertEqual(self.request("POST", "/text", data)[0], 204)
        self.assertIn(("text", data.decode()), list(self.link.events.queue))
        self.link.enqueue("text", "", data)
        status, headers, body = self.request("GET", "/next?hello=1")
        self.assertEqual((status, headers["X-Kind"], body), (200, "text", data))
        self.assertEqual(self.request("GET", "/next?hello=1&ack=" + headers["X-Id"])[0], 204)

    def test_files(self):
        name = "мой файл + 2.bin"
        data = bytes(range(256)) * 1024
        for _ in range(2):
            self.assertEqual(self.request("POST", "/file", data, name)[0], 204)
        self.assertEqual(len(list(self.link.DOWNLOADS.iterdir())), 2)
        path = self.link.DOWNLOADS / name
        self.assertEqual(path.read_bytes(), data)
        self.link.queue_file(path, self.folder)
        path.unlink()
        status, headers, body = self.request("GET", "/next?hello=1")
        self.assertEqual((status, headers["X-Kind"], body), (200, "file", data))
        self.assertEqual(self.request("GET", "/next?hello=1&ack=" + headers["X-Id"])[0], 204)
        self.assertFalse(self.link.pending)
