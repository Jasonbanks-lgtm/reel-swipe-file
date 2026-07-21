"""
Lädt ein einzelnes Instagram-Reel per Link herunter, speichert es lokal
unter downloads/ und legt einen Eintrag in der SQLite-Datenbank an.

Nutzung:
    python download.py <instagram-reel-url>
"""

import sys
from pathlib import Path

import yt_dlp

import db
from paths import DOWNLOAD_DIR


def download_reel(url: str) -> tuple[Path, int]:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "outtmpl": str(DOWNLOAD_DIR / "%(uploader)s_%(id)s.%(ext)s"),
        "format": "mp4/best",
        "quiet": False,
        "noplaylist": True,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filepath = Path(ydl.prepare_filename(info))

    account_name = info.get("uploader") or info.get("channel") or "unknown"

    video_id = db.add_video(account_name=account_name, video_url=url)

    print(f"Heruntergeladen: {filepath}")
    print(f"Account: {account_name}")
    print(f"DB-Eintrag-ID: {video_id}")

    return filepath, video_id


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Nutzung: python download.py <instagram-reel-url>")
        sys.exit(1)

    db.init_db()
    download_reel(sys.argv[1])
