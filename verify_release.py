"""Validate a generated market-board artifact before publishing it."""
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from PIL import Image


def verify(folder):
    png = folder / "dashboard.png"
    digest = sha256(png.read_bytes()).hexdigest()
    if (folder / "dashboard.sha256").read_text().strip() != digest:
        raise ValueError("Wrong image checksum")
    with Image.open(png) as image:
        if image.mode != "L" or image.size != (600, 800):
            raise ValueError("Wrong image format")
        if image.crop((285, 402, 338, 455)).getextrema() != (255, 255):
            raise ValueError("Kindle cursor corridor is occupied")
    embedded = b64encode(png.read_bytes())
    for filename in ("index.html", "reader.html"):
        page = (folder / filename).read_bytes()
        if embedded not in page or "台北日曆".encode() in page:
            raise ValueError("Wrong embedded board: " + filename)
    record = {
        "renderer": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sha256": digest,
    }
    (folder / "release.json").write_text(json.dumps(record), encoding="utf-8")
    print(json.dumps(record))


if __name__ == "__main__":
    verify(Path("preview/markets"))
