"""Versioned public assets shared by Flask and GitHub Pages."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from .build_itip import payload

ROOT = Path(__file__).resolve().parent

@lru_cache(maxsize=1)
def assets():
    return {
        "services.js": (ROOT / "core.js").read_bytes() + b"\n" + (ROOT / "itip-core.js").read_bytes() + b"\n" + (ROOT / "explorer.js").read_bytes(),
        "services-data.json": (ROOT / "commitments.json").read_bytes(),
        "services.css": (ROOT / "styles.css").read_bytes(),
        "services-itip.json": payload(),
    }

@lru_cache(maxsize=1)
def version():
    return sha256(b"\0".join(assets().values())).hexdigest()[:16]

def write_assets(output):
    for name, content in assets().items():
        (output / name).write_bytes(content)
