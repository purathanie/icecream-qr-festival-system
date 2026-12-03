import sqlite3
from contextlib import contextmanager

DB_PATH = "icecream_fest.db"


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _column_exists(conn, table, column):
    cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
    return column in cols


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS qrcodes (
                code TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'inactive',   -- inactive | active
                name TEXT,
                faculty TEXT,
                phone TEXT,
                registered_at TIMESTAMP,
                owner_id INTEGER DEFAULT 0,                -- bumped each time this code is (re)registered
                code_type TEXT NOT NULL DEFAULT 'ticket',  -- ticket | voucher
                wallet_initial REAL,                       -- voucher: starting balance (e.g. 500)
                wallet_balance REAL                         -- voucher: remaining balance
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                owner_id INTEGER NOT NULL DEFAULT 0,       -- which registration "session" this belongs to
                amount REAL NOT NULL,
                stall TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(code) REFERENCES qrcodes(code)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_purchases_code ON purchases(code)
        """)

        # --- Lightweight migration for existing databases created before
        # these columns existed. Safe to run every startup; each ALTER only
        # fires if the column is missing. Existing data is preserved.
        migrations = [
            ("qrcodes", "owner_id", "INTEGER DEFAULT 0"),
            ("qrcodes", "code_type", "TEXT NOT NULL DEFAULT 'ticket'"),
            ("qrcodes", "wallet_initial", "REAL"),
            ("qrcodes", "wallet_balance", "REAL"),
            ("purchases", "owner_id", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for table, col, decl in migrations:
            if not _column_exists(conn, table, col):
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

        # Backfill: any existing active registrations before this migration
        # get owner_id=1 so their existing purchase history stays attached
        # correctly (purchases already have owner_id=0 by default, so we
        # align both to 1 for already-registered codes only, once).
        conn.execute("""
            UPDATE qrcodes SET owner_id = 1
            WHERE status = 'active' AND (owner_id IS NULL OR owner_id = 0)
        """)
        conn.execute("""
            UPDATE purchases SET owner_id = 1
            WHERE owner_id = 0 AND code IN (
                SELECT code FROM qrcodes WHERE owner_id = 1
            )
        """)


if __name__ == "__main__":
    init_db()
    print("Database initialized/migrated:", DB_PATH)
