"""Local, opt-in intake of unpublished documents. No drafts enter the public snapshot."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from bs4 import BeautifulSoup

MAX_SIZE = 8 * 1024 * 1024
MAX_TEXT = 500_000


def extract(path):
    with path.open("rb") as handle:
        content = handle.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        raise ValueError("Input exceeds 8 MiB")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise ValueError("File does not have a PDF signature")
        # Operates on local files selected by the operator. It is not a public upload handler.
        with TemporaryDirectory() as dir_path:
            staged = Path(dir_path) / "intake.pdf"
            staged.write_bytes(content)
            process = subprocess.run(
                ["pdftotext","-f","1","-l","100","-enc","UTF-8",str(staged),"-"],
                check=True,capture_output=True,timeout=15,
            )
        text = process.stdout.decode("utf-8")
    elif suffix in {".txt",".csv",".json",".html"}:
        text = content.decode("utf-8-sig", errors="strict")
        if suffix == ".json":
            json.loads(text)
        if suffix == ".html":
            soup = BeautifulSoup(text,"html.parser")
            for tag in soup.select("script,style,iframe,object"):
                tag.decompose()
            text = soup.get_text("\n", strip=True)
    else:
        raise ValueError("Supported local formats are PDF, TXT, CSV, JSON and HTML")
    if not text.strip():
        raise ValueError("No extractable text. Review or OCR this document separately.")
    if len(text) > MAX_TEXT:
        raise ValueError("Extracted text exceeds limit")
    headings = re.findall(r"(?im)^\s*(?:article|chapter|المادة|الفصل)\s+[^\n]{1,100}",text)
    arabic = len(re.findall(r"[\u0600-\u06ff]",text))
    latin = len(re.findall(r"[A-Za-z]",text))
    return dict(sha256=sha256(content).hexdigest(),name=path.name,text=text,headings=headings,
                language="ar" if arabic > latin else "en" if latin else "und",
                status="pending-review",format=suffix)


def store(path, records):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS drafts(sha256 TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO drafts VALUES (?,?)",
                       [(r["sha256"],json.dumps(r,ensure_ascii=False)) for r in records])
        return db.total_changes - before


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path, required=True)
    commands = parser.add_subparsers(dest="command",required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("files",type=Path,nargs="+")
    review = commands.add_parser("review")
    review.add_argument("sha256")
    review.add_argument("--corrections",type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if args.db.resolve().is_relative_to(repo):
        parser.error("Keep the private database outside the repository and hosting roots.")
    args.db.touch(mode=0o600,exist_ok=True)
    if args.command == "stage":
        staged = [extract(path) for path in args.files]
        print(json.dumps({"staged":store(args.db,staged),"files":[{k:v for k,v in row.items() if k!="text"} for row in staged]},ensure_ascii=False))
        return
    with closing(sqlite3.connect(args.db)) as db, db:
        value = db.execute("SELECT payload FROM drafts WHERE sha256=?",(args.sha256,)).fetchone()
        if not value:
            parser.error("Draft not found")
        row = json.loads(value[0])
        if args.corrections:
            corrected = json.loads(args.corrections.read_text(encoding="utf-8"))
            if set(corrected) - {"reviewed_title","reviewed_parties","reviewed_text","notes"}:
                parser.error("Unexpected review field")
            row["review"] = corrected
            row["status"] = "reviewed-draft"
            db.execute("UPDATE drafts SET payload=? WHERE sha256=?",(json.dumps(row,ensure_ascii=False),args.sha256))
        print(json.dumps(row,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
