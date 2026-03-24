import sqlite3
import json
import os

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "army.db")


def get_connection():
    """Return a new SQLite connection with row factory."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------------
# Initialise — call once before the server starts
# ---------------------------------------------------------------------------
def init():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT    NOT NULL UNIQUE,
            password   TEXT    NOT NULL,
            created_at TEXT    DEFAULT (datetime('now'))
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS army_data (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            age       INTEGER,
            height    REAL,
            weight    REAL,
            education TEXT,
            running   REAL,
            pushups   INTEGER,
            situps    INTEGER,
            eligible  INTEGER DEFAULT 0
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT,
            original_name TEXT,
            stored_name   TEXT,
            mimetype      TEXT,
            size_bytes    INTEGER,
            verified      INTEGER DEFAULT 0,
            uploaded_at   TEXT    DEFAULT (datetime('now'))
        )
    """)

    # Seed army_data from JSON on first run
    cur.execute("SELECT COUNT(*) FROM army_data")
    row_count = cur.fetchone()[0]

    if row_count == 0:
        json_path = os.path.join(DATA_DIR, "armyData.json")
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                records = json.load(f)
            for r in records:
                cur.execute(
                    "INSERT INTO army_data (age, height, weight, education, running, pushups, situps, eligible) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (r["age"], r["height"], r["weight"], r["education"],
                     r["running"], r["pushups"], r["situps"], 1 if r.get("eligible") else 0),
                )
            print(f"Seeded {len(records)} records into army_data table.")

    conn.commit()
    conn.close()
    print("Database initialised — data/army.db")


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def get_user(username):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ?", (username,))
    row = cur.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def create_user(username, hashed_password):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hashed_password))
    conn.commit()
    conn.close()


def get_all_army_data():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM army_data")
    rows = cur.fetchall()
    conn.close()
    results = []
    for row in rows:
        d = dict(row)
        d["eligible"] = d["eligible"] == 1
        results.append(d)
    return results


def insert_document(doc):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO documents (username, original_name, stored_name, mimetype, size_bytes) VALUES (?,?,?,?,?)",
        (doc["username"], doc["original_name"], doc["stored_name"], doc["mimetype"], doc["size_bytes"]),
    )
    conn.commit()
    conn.close()


def mark_doc_verified(stored_name):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE documents SET verified = 1 WHERE stored_name = ?", (stored_name,))
    conn.commit()
    conn.close()


def get_document(stored_name):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM documents WHERE stored_name = ?", (stored_name,))
    row = cur.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def insert_army_data(candidate):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO army_data (age, height, weight, education, running, pushups, situps, eligible) VALUES (?,?,?,?,?,?,?,?)",
        (
            candidate.get("age", 0),
            candidate.get("height", 0.0),
            candidate.get("weight", 0.0),
            candidate.get("education", ""),
            candidate.get("running", 0.0),
            candidate.get("pushups", 0),
            candidate.get("situps", 0),
            1 if candidate.get("eligible") else 0
        )
    )
    conn.commit()
    conn.close()
