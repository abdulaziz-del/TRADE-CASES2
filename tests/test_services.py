import json
import unittest
from pathlib import Path

from services import assets, version

class ServicesAssetsTest(unittest.TestCase):
    def test_static_parity(self):
        root = Path(__file__).resolve().parents[1]
        for name, content in assets().items():
            self.assertEqual((root / "docs" / name).read_bytes(), content)
        html = (root / "docs/index.html").read_text()
        self.assertIn("services.js?v=" + version(), html)
        self.assertIn("services.css?v=" + version(), html)

    def test_flask_endpoints(self):
        from app import app
        with app.test_client() as client:
            self.assertIn("services.js?v=" + version(), client.get("/").get_data(as_text=True))
            for name, expected in assets().items():
                response = client.get("/" + name)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, expected)
            self.assertEqual(client.get("/services-data.json").json["schema_version"], 1)
            self.assertEqual(client.get("/api/disputes?participant_id=SAU&agreements=GATS").status_code, 200)

if __name__ == "__main__":
    unittest.main()
