#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
import ssl
from pathlib import Path
import urllib.request

GITHUB_API_LATEST = "https://api.github.com/repos/FortAwesome/Font-Awesome/releases/latest"
GITHUB_API_TAG = "https://api.github.com/repos/FortAwesome/Font-Awesome/releases/tags/{tag}"

def build_ssl_context():
    """
    Use certifi CA bundle if available to avoid macOS Python SSL CA issues.
    """
    try:
        import certifi
        cafile = certifi.where()
        return ssl.create_default_context(cafile=cafile)
    except Exception:
        # fallback to system default
        return ssl.create_default_context()

SSL_CONTEXT = build_ssl_context()

def http_get_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "fa-downloader/1.0",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, context=SSL_CONTEXT) as r:
        return json.loads(r.read().decode("utf-8"))

def download_file(url: str, out_path: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "fa-downloader/1.0"})
    with urllib.request.urlopen(req, context=SSL_CONTEXT) as r, open(out_path, "wb") as f:
        shutil.copyfileobj(r, f)

def safe_rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)

def copy_dir(src: Path, dst: Path) -> None:
    safe_rmtree(dst)
    shutil.copytree(src, dst)

def main():
    parser = argparse.ArgumentParser(description="Download & vendor Font Awesome Free (web.zip) locally.")
    parser.add_argument(
        "--dest",
        default="/Volumes/ssd/env/project_root/static/img/fontawesome",
        help="Destination directory to place css/ and webfonts/",
    )
    parser.add_argument(
        "--tag",
        default="",
        help="Optional release tag (e.g., 6.5.2). If omitted, uses latest release.",
    )
    args = parser.parse_args()

    dest = Path(args.dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    api_url = GITHUB_API_TAG.format(tag=args.tag) if args.tag else GITHUB_API_LATEST
    release = http_get_json(api_url)

    assets = release.get("assets", [])
    web_asset = None
    for a in assets:
        name = (a.get("name") or "").lower()
        if name.startswith("fontawesome-free-") and name.endswith("-web.zip"):
            web_asset = a
            break

    if not web_asset:
        print("❌ '*-web.zip' asset not found in this release.", file=sys.stderr)
        sys.exit(1)

    zip_url = web_asset["browser_download_url"]
    version = release.get("tag_name") or (args.tag or "unknown")
    print(f"➡️  Release: {version}")
    print(f"⬇️  Downloading: {zip_url}")

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        zip_path = td_path / "fontawesome-web.zip"
        download_file(zip_url, zip_path)

        extract_dir = td_path / "extract"
        extract_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(extract_dir)

        # find extracted root folder that contains css/ and webfonts/
        root = None
        for p in extract_dir.iterdir():
            if p.is_dir() and (p / "css").exists() and (p / "webfonts").exists():
                root = p
                break

        if root is None:
            print("❌ Unexpected zip structure: css/ or webfonts/ not found.", file=sys.stderr)
            sys.exit(1)

        css_src = root / "css"
        webfonts_src = root / "webfonts"

        print(f"📁 Installing into: {dest}")
        copy_dir(css_src, dest / "css")
        copy_dir(webfonts_src, dest / "webfonts")

    print("✅ Done. Local Font Awesome is ready:")
    print(f"   - {dest / 'css'}")
    print(f"   - {dest / 'webfonts'}")

if __name__ == "__main__":
    main()
