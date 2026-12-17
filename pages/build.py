"""Build the GitHub Pages site from the Flask template and official WTO data."""
import csv
from hashlib import sha256
import io
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def build(output):
    os.environ["WTO_AUTO_FETCH"] = "0"
    os.environ.setdefault("WTO_OFFICIAL_DATA", str(ROOT / "data/wto_disputes_official.json"))
    from app import app

    output.mkdir(parents=True, exist_ok=True)
    digest = sha256()

    def write(name, payload):
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        digest.update(content)
        (output / name).write_bytes(content)

    with app.test_client() as client:
        def get(path):
            response = client.get("/api/" + path)
            if not response.is_json or response.status_code != 200:
                raise RuntimeError(f"Failed to build {path}: HTTP {response.status_code}")
            return response.get_json()

        html = client.get("/").get_data(as_text=True)
        marker = "<script>\n"
        if html.count(marker) != 1:
            raise RuntimeError("Expected one main script in the Flask page")
        html = html.replace(marker, '<script src="./pages.js"></script>\n<script>\nconst fetch = tradePages.request;\n')
        html = html.replace("window.open('/api/export/", "tradePages.download('/api/export/")
        shutil.copyfile(ROOT / "pages" / "pages.js", output / "pages.js")
        config = json.loads((ROOT / "pages" / "config.json").read_text(encoding="utf-8"))
        backend = config["aiBackend"]
        if backend is not None:
            url = urlsplit(backend)
            if (url.scheme != "https" or not url.hostname or url.username or url.password
                    or url.path not in ("", "/") or url.query or url.fragment):
                raise ValueError("aiBackend must be an HTTPS origin without credentials")
        write("config.json", {"aiBackend": backend})

        routes = {name: get(name) for name in (
            "parties", "agreements", "sectors", "measure-types", "stats", "saudi-watch", "sources"
        )}
        health = get("health")
        cases = get("disputes?sort_by=ds&per_page=10000")["disputes"]
        if not health["official_data_loaded"] or len(cases) != health["total_disputes"]:
            raise RuntimeError("The official WTO dataset did not load completely")
        countries = sorted({member["id"] for member in routes["parties"]["members"]} | routes["parties"]["groups"].keys())
        profiles = {}
        for country in countries:
            profile = get("country/" + country)
            for role in ("as_complainant", "as_respondent", "as_third_party", "as_other_participant"):
                profile[role]["cases"] = [case["ds_number"] for case in profile[role]["cases"]]
            profiles[country] = profile
        routes["saudi-watch"]["disputes"] = [
            (case["ds_number"], case["_sa_role"]) for case in routes["saudi-watch"]["disputes"]
        ]

        export = client.get("/api/export/csv?sort_by=ds&per_page=10000")
        if export.status_code != 200:
            raise RuntimeError("Failed to build CSV export")
        header, *rows = csv.reader(io.StringIO(export.get_data(as_text=True)))
        write("disputes.json", cases)
        write("routes.json", routes)
        write("saudi-intelligence.json", get("saudi-intelligence"))
        write("itad.json", get("itad"))
        write("countries.json", profiles)
        write("csv.json", {"header": header, "rows": {row[0]: row for row in rows}})
        similar = {}
        for case in cases:
            ds = case["ds_number"]
            result = client.post("/api/ai/similar", json={"ds_number": ds})
            if result.status_code != 200:
                raise RuntimeError(f"Failed to build related cases for {ds}")
            similar[ds] = result.get_json()
        for result in similar.values():
            for match in result["similar"]:
                match["shared_agreements"].sort()
        write("similar.json", similar)
        shutil.copyfile(ROOT / "saudi_watch" / "watch.js", output / "saudi-watch.js")
        shutil.copyfile(ROOT / "itad" / "explorer.js", output / "itad.js")
        with client.get("/itad-intake.xlsx") as template:
            if template.status_code != 200:
                raise RuntimeError("Failed to build the ITAD intake template")
            (output / "itad-intake.xlsx").write_bytes(template.data)
            digest.update(template.data)
        digest.update((output / "itad.js").read_bytes())
        digest.update((output / "pages.js").read_bytes())
        digest.update((output / "saudi-watch.js").read_bytes())
        version = digest.hexdigest()[:16]
        html = html.replace('src="./pages.js"', f'src="./pages.js?v={version}"', 1)
        html = html.replace('src="./saudi-watch.js"', f'src="./saudi-watch.js?v={version}"', 1)
        html = html.replace('src="./itad.js"', f'src="./itad.js?v={version}"', 1)
        from services import write_assets
        write_assets(output)
        (output / "index.html").write_text(html, encoding="utf-8")
        (output / ".nojekyll").touch()
        print(f"Built GitHub Pages site with {len(cases)} official WTO disputes")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
