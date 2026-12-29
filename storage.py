import json
import os
import sqlite3
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("BLACKCANVAS_DATA_DIR", str(BASE_DIR / "data"))).expanduser().resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "blackcanvas.db"

DEFAULT_PROMPTS = [
    ("Cosmic Royalty Portrait", "AfroNova", "Create a bold portrait where cosmic elegance meets street-art energy. Feature a regal Black subject, luminous celestial textures, deep violet and gold tones, and gallery-quality detail.", 1),
    ("Soft Morning Reflection", "Quiet Nova", "A contemplative Black figure in soft window light, surrounded by calm neutral tones, subtle texture, and generous negative space. The mood is intimate, grounded, and quietly powerful.", 0),
    ("Neon City Expression", "GraffitiX", "An explosive urban portrait blending layered graffiti marks, neon color, expressive typography, torn-paper texture, and the energy of a midnight city wall.", 1),
    ("Studio Process Reel", "Content", "Write a 30-second TikTok concept showing an artwork move from blank canvas to final reveal. Include a strong opening hook, three visual beats, on-screen text, and a natural call to action.", 0),
    ("Artwork Pricing Check", "Business", "Help me price an original artwork. Consider dimensions, materials, hours worked, experience, uniqueness, packaging, platform fees, and a healthy profit margin.", 0),
    ("Collection Story Builder", "AfroNova", "Develop a concise story for a cohesive art collection exploring Black identity, imagined futures, ancestry, and self-defined power.", 0),
]


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def apply_dec29_listings(db):
    marker = "migration_teepublic_20261229"
    if db.execute("SELECT 1 FROM studio_settings WHERE key=?", (marker,)).fetchone():
        return
    for artwork_id, title, digest, slug in (
        (435, "Cottage Where the Garden Roars", "16afbc9312916f3569b5dd1ff87f298aaec65df55ebfd26097ac0d2f39fe3d88",
         "104684094-cottage-where-the-garden-roars-flower-cottage-art"),
        (437, "Red Street Under a Yellow Moon", "619de276909d59fe6926ed1aa57644ffb8242de39c1cd8db0fb13e760824b214",
         "104683777-red-street-under-a-yellow-moon-graffiti-city-art"),
    ):
        db.execute("UPDATE artworks SET listing_url=? WHERE id=? AND title=? AND image_hash=? "
                   "AND gallery_visible=1 AND listing_url=''",
                   (f"https://www.teepublic.com/t-shirt/{slug}?store_id=3844956", artwork_id, title, digest))
    db.execute("INSERT OR IGNORE INTO studio_settings(key,value) VALUES (?, '1')", (marker,))


def initialize() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS prompts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                text TEXT NOT NULL,
                favorite INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manual',
                reviewed INTEGER NOT NULL DEFAULT 1,
                UNIQUE(title, text)
            );
            CREATE TABLE IF NOT EXISTS styles (
                name TEXT PRIMARY KEY,
                content TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS artworks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                collection TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                favorite INTEGER NOT NULL DEFAULT 0,
                dimensions TEXT NOT NULL DEFAULT '',
                medium TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL DEFAULT 0,
                sale_status TEXT NOT NULL DEFAULT 'In progress',
                sale_price REAL NOT NULL DEFAULT 0,
                sold_date TEXT NOT NULL DEFAULT '',
                sales_channel TEXT NOT NULL DEFAULT '',
                buyer_name TEXT NOT NULL DEFAULT '',
                sale_notes TEXT NOT NULL DEFAULT '',
                fulfillment_status TEXT NOT NULL DEFAULT 'Not started',
                shipping_carrier TEXT NOT NULL DEFAULT '',
                tracking_number TEXT NOT NULL DEFAULT '',
                pricing_data TEXT NOT NULL DEFAULT '{}',
                gallery_visible INTEGER NOT NULL DEFAULT 0,
                listing_url TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL,
                image_hash TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS style_updates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                style_name TEXT NOT NULL,
                source_text TEXT NOT NULL,
                suggestions TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                expense_date TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(description, category, amount, expense_date, notes)
            );
            CREATE TABLE IF NOT EXISTS studio_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT 'New conversation',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS agent_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                activity_type TEXT NOT NULL,
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                estimated_cost REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Completed',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS inquiries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                artwork_id INTEGER,
                inquiry_type TEXT NOT NULL DEFAULT 'Artwork inquiry',
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                budget TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'New',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(artwork_id) REFERENCES artworks(id)
            );
        """)
        prompt_columns = {row[1] for row in db.execute("PRAGMA table_info(prompts)")}
        if "source" not in prompt_columns:
            db.execute("ALTER TABLE prompts ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'")
        if "reviewed" not in prompt_columns:
            db.execute("ALTER TABLE prompts ADD COLUMN reviewed INTEGER NOT NULL DEFAULT 1")
        artwork_columns = {row[1] for row in db.execute("PRAGMA table_info(artworks)")}
        if "dimensions" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN dimensions TEXT NOT NULL DEFAULT ''")
        if "medium" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN medium TEXT NOT NULL DEFAULT ''")
        if "price" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN price REAL NOT NULL DEFAULT 0")
        if "sale_status" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN sale_status TEXT NOT NULL DEFAULT 'In progress'")
        if "sale_price" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN sale_price REAL NOT NULL DEFAULT 0")
        if "sold_date" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN sold_date TEXT NOT NULL DEFAULT ''")
        if "sales_channel" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN sales_channel TEXT NOT NULL DEFAULT ''")
        if "buyer_name" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN buyer_name TEXT NOT NULL DEFAULT ''")
        if "sale_notes" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN sale_notes TEXT NOT NULL DEFAULT ''")
        if "fulfillment_status" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN fulfillment_status TEXT NOT NULL DEFAULT 'Not started'")
        if "shipping_carrier" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN shipping_carrier TEXT NOT NULL DEFAULT ''")
        if "tracking_number" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN tracking_number TEXT NOT NULL DEFAULT ''")
        if "pricing_data" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN pricing_data TEXT NOT NULL DEFAULT '{}'")
        if "gallery_visible" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN gallery_visible INTEGER NOT NULL DEFAULT 0")
            db.execute("UPDATE artworks SET gallery_visible = 1 WHERE sale_status IN ('Ready to list', 'Listed')")
        if "listing_url" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN listing_url TEXT NOT NULL DEFAULT ''")
        if "image_hash" not in artwork_columns:
            db.execute("ALTER TABLE artworks ADD COLUMN image_hash TEXT NOT NULL DEFAULT ''")
        if os.environ.get("BLACKCANVAS_PUBLIC_GALLERY_ONLY", "").lower() in {"1","true","yes","on"}:
            apply_dec29_listings(db)
        db.execute("UPDATE prompts SET source = 'chatgpt', reviewed = 0 WHERE category = 'ChatGPT Import' AND source = 'manual'")
        db.execute("UPDATE prompts SET source = 'drive', reviewed = 0 WHERE category = 'Imported' AND source = 'manual'")
        if db.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] == 0:
            db.executemany("INSERT INTO prompts(title, category, text, favorite) VALUES (?, ?, ?, ?)", DEFAULT_PROMPTS)


def rows(query: str, values: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(row) for row in db.execute(query, values).fetchall()]


def execute(query: str, values: tuple[Any, ...] = ()) -> int:
    with connect() as db:
        cursor = db.execute(query, values)
        return int(cursor.lastrowid)


def backup_data() -> dict[str, Any]:
    styles = rows("SELECT name, content FROM styles ORDER BY name")
    return {
        "version": 2,
        "prompts": rows("SELECT id, title, category, text, favorite, source, reviewed FROM prompts ORDER BY id"),
        "styles": {item["name"]: json.loads(item["content"]) for item in styles},
        "artworks": rows("SELECT id, title, collection, tags, notes, favorite, dimensions, medium, price, sale_status, sale_price, sold_date, sales_channel, buyer_name, sale_notes, fulfillment_status, shipping_carrier, tracking_number, pricing_data, gallery_visible, listing_url, filename, created_at FROM artworks ORDER BY id"),
        "style_updates": rows("SELECT id, style_name, source_text, suggestions, status, created_at FROM style_updates ORDER BY id"),
        "conversations": rows("SELECT id, title, created_at, updated_at FROM conversations ORDER BY id"),
        "chat_messages": rows("SELECT id, conversation_id, role, text, metadata, created_at FROM chat_messages ORDER BY id"),
        "expenses": rows("SELECT id, description, category, amount, expense_date, notes, created_at FROM expenses ORDER BY id"),
        "inquiries": rows("SELECT id, artwork_id, inquiry_type, name, email, message, budget, status, created_at FROM inquiries ORDER BY id"),
        "studio_settings": rows("SELECT key, value FROM studio_settings ORDER BY key"),
    }
