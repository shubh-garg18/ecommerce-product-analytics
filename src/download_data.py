"""Download the REES46 cosmetics-shop event files from Kaggle into data/raw/.

Auth: env KAGGLE_API_TOKEN, ~/.kaggle/access_token, or legacy ~/.kaggle/kaggle.json.
Without credentials, download the zip manually from the dataset page and place the
five CSVs in data/raw/.
"""
import base64
import hashlib
import json
import os
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DATASET = "mkechinov/ecommerce-events-history-in-cosmetics-shop"
URL = f"https://www.kaggle.com/api/v1/datasets/download/{DATASET}"
EXPECTED = {"2019-Oct.csv", "2019-Nov.csv", "2019-Dec.csv", "2020-Jan.csv", "2020-Feb.csv"}


def auth_header():
    token = os.getenv("KAGGLE_API_TOKEN")
    token_file = Path.home() / ".kaggle" / "access_token"
    legacy = Path.home() / ".kaggle" / "kaggle.json"
    if not token and token_file.exists():
        token = token_file.read_text().strip()
    if token:
        return f"Bearer {token}"
    if legacy.exists():
        cred = json.loads(legacy.read_text())
        return "Basic " + base64.b64encode(f"{cred['username']}:{cred['key']}".encode()).decode()
    raise SystemExit("No Kaggle credentials found (see module docstring).")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main():
    zip_path = RAW_DIR / "_download" / "cosmetics.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if not zip_path.exists():
        req = urllib.request.Request(URL, headers={"Authorization": auth_header()})
        with urllib.request.urlopen(req) as resp, open(zip_path, "wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(chunk)
    with zipfile.ZipFile(zip_path) as z:
        names = {i.filename for i in z.infolist()}
        if names != EXPECTED:
            raise SystemExit(f"Unexpected archive contents: {sorted(names)}")
        z.extractall(RAW_DIR)
    for name in sorted(EXPECTED):
        with open(RAW_DIR / name, "rb") as f:
            rows = sum(1 for _ in f) - 1
        print(f"{name}  rows={rows:,}  sha256={sha256(RAW_DIR / name)}")


if __name__ == "__main__":
    main()
