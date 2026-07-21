import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

DB_PATH = Path(__file__).parent / "swipefile.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DB_PATH}")

# Railway/Render/Heroku liefern oft "postgres://", SQLAlchemy will "postgresql://"
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

_engine: Engine = create_engine(DATABASE_URL, future=True)
IS_SQLITE = _engine.dialect.name == "sqlite"


def init_db():
    if IS_SQLITE:
        ddl = """
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_name TEXT,
                video_url TEXT NOT NULL UNIQUE,
                transcript TEXT,
                shotlist TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
    else:
        ddl = """
            CREATE TABLE IF NOT EXISTS videos (
                id SERIAL PRIMARY KEY,
                account_name TEXT,
                video_url TEXT NOT NULL UNIQUE,
                transcript TEXT,
                shotlist TEXT,
                created_at TIMESTAMP DEFAULT now()
            )
            """
    with _engine.begin() as conn:
        conn.execute(text(ddl))


def add_video(account_name: str, video_url: str) -> int:
    with _engine.begin() as conn:
        if IS_SQLITE:
            conn.execute(
                text(
                    "INSERT OR IGNORE INTO videos (account_name, video_url) "
                    "VALUES (:account_name, :video_url)"
                ),
                {"account_name": account_name, "video_url": video_url},
            )
            row = conn.execute(
                text("SELECT id FROM videos WHERE video_url = :video_url"),
                {"video_url": video_url},
            ).fetchone()
        else:
            row = conn.execute(
                text(
                    """
                    INSERT INTO videos (account_name, video_url)
                    VALUES (:account_name, :video_url)
                    ON CONFLICT (video_url) DO UPDATE SET video_url = EXCLUDED.video_url
                    RETURNING id
                    """
                ),
                {"account_name": account_name, "video_url": video_url},
            ).fetchone()
        return row[0]


def update_transcript(video_id: int, transcript: str):
    with _engine.begin() as conn:
        conn.execute(
            text("UPDATE videos SET transcript = :transcript WHERE id = :id"),
            {"transcript": transcript, "id": video_id},
        )


def update_shotlist(video_id: int, shotlist: str):
    with _engine.begin() as conn:
        conn.execute(
            text("UPDATE videos SET shotlist = :shotlist WHERE id = :id"),
            {"shotlist": shotlist, "id": video_id},
        )


def get_video(video_id: int):
    with _engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM videos WHERE id = :id"), {"id": video_id}
        ).mappings().fetchone()
        return dict(row) if row else None


def list_videos():
    with _engine.begin() as conn:
        rows = conn.execute(
            text("SELECT * FROM videos ORDER BY created_at DESC")
        ).mappings().fetchall()
        return [dict(row) for row in rows]


if __name__ == "__main__":
    init_db()
    print(f"Datenbank initialisiert: {DATABASE_URL}")
