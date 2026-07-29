import os
import secrets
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
        videos_ddl = """
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_name TEXT,
                video_url TEXT NOT NULL UNIQUE,
                transcript TEXT,
                shotlist TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        customers_ddl = """
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                address TEXT,
                living_area TEXT,
                plot_area TEXT,
                rooms TEXT,
                year_built TEXT,
                price TEXT,
                features TEXT,
                location_description TEXT,
                notes TEXT,
                expose_pdf_path TEXT,
                filled_at TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        scripts_ddl = """
            CREATE TABLE IF NOT EXISTS scripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                video_id INTEGER NOT NULL,
                script_json TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
    else:
        videos_ddl = """
            CREATE TABLE IF NOT EXISTS videos (
                id SERIAL PRIMARY KEY,
                account_name TEXT,
                video_url TEXT NOT NULL UNIQUE,
                transcript TEXT,
                shotlist TEXT,
                created_at TIMESTAMP DEFAULT now()
            )
            """
        customers_ddl = """
            CREATE TABLE IF NOT EXISTS customers (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                address TEXT,
                living_area TEXT,
                plot_area TEXT,
                rooms TEXT,
                year_built TEXT,
                price TEXT,
                features TEXT,
                location_description TEXT,
                notes TEXT,
                expose_pdf_path TEXT,
                filled_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT now()
            )
            """
        scripts_ddl = """
            CREATE TABLE IF NOT EXISTS scripts (
                id SERIAL PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                video_id INTEGER NOT NULL,
                script_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT now()
            )
            """
    with _engine.begin() as conn:
        conn.execute(text(videos_ddl))
        conn.execute(text(customers_ddl))
        conn.execute(text(scripts_ddl))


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


def create_customer(name: str) -> dict:
    token = secrets.token_urlsafe(16)
    with _engine.begin() as conn:
        if IS_SQLITE:
            conn.execute(
                text("INSERT INTO customers (name, token) VALUES (:name, :token)"),
                {"name": name, "token": token},
            )
            row = conn.execute(
                text("SELECT id, token FROM customers WHERE token = :token"),
                {"token": token},
            ).fetchone()
        else:
            row = conn.execute(
                text(
                    "INSERT INTO customers (name, token) VALUES (:name, :token) "
                    "RETURNING id, token"
                ),
                {"name": name, "token": token},
            ).fetchone()
        return {"id": row[0], "token": row[1]}


def get_customer(customer_id: int):
    with _engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM customers WHERE id = :id"), {"id": customer_id}
        ).mappings().fetchone()
        return dict(row) if row else None


def get_customer_by_token(token: str):
    with _engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM customers WHERE token = :token"), {"token": token}
        ).mappings().fetchone()
        return dict(row) if row else None


def list_customers():
    with _engine.begin() as conn:
        rows = conn.execute(
            text("SELECT * FROM customers ORDER BY created_at DESC")
        ).mappings().fetchall()
        return [dict(row) for row in rows]


def update_customer_datenblatt(
    customer_id: int,
    address: str = "",
    living_area: str = "",
    plot_area: str = "",
    rooms: str = "",
    year_built: str = "",
    price: str = "",
    features: str = "",
    location_description: str = "",
    notes: str = "",
    expose_pdf_path: str | None = None,
):
    now_expr = "datetime('now')" if IS_SQLITE else "now()"
    with _engine.begin() as conn:
        conn.execute(
            text(
                f"""
                UPDATE customers SET
                    address = :address,
                    living_area = :living_area,
                    plot_area = :plot_area,
                    rooms = :rooms,
                    year_built = :year_built,
                    price = :price,
                    features = :features,
                    location_description = :location_description,
                    notes = :notes,
                    expose_pdf_path = :expose_pdf_path,
                    filled_at = {now_expr}
                WHERE id = :id
                """
            ),
            {
                "address": address,
                "living_area": living_area,
                "plot_area": plot_area,
                "rooms": rooms,
                "year_built": year_built,
                "price": price,
                "features": features,
                "location_description": location_description,
                "notes": notes,
                "expose_pdf_path": expose_pdf_path,
                "id": customer_id,
            },
        )


def add_script(customer_id: int, video_id: int, script_json: str) -> int:
    with _engine.begin() as conn:
        if IS_SQLITE:
            conn.execute(
                text(
                    "INSERT INTO scripts (customer_id, video_id, script_json) "
                    "VALUES (:customer_id, :video_id, :script_json)"
                ),
                {"customer_id": customer_id, "video_id": video_id, "script_json": script_json},
            )
            row = conn.execute(text("SELECT last_insert_rowid()")).fetchone()
        else:
            row = conn.execute(
                text(
                    "INSERT INTO scripts (customer_id, video_id, script_json) "
                    "VALUES (:customer_id, :video_id, :script_json) RETURNING id"
                ),
                {"customer_id": customer_id, "video_id": video_id, "script_json": script_json},
            ).fetchone()
        return row[0]


def list_scripts_for_customer(customer_id: int):
    with _engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT * FROM scripts WHERE customer_id = :customer_id "
                "ORDER BY created_at DESC"
            ),
            {"customer_id": customer_id},
        ).mappings().fetchall()
        return [dict(row) for row in rows]


if __name__ == "__main__":
    init_db()
    print(f"Datenbank initialisiert: {DATABASE_URL}")
