import hashlib
import os
import sqlite3
from pathlib import Path

DB_PATH = os.environ.get("VIBE_DB_PATH", str(Path(__file__).parent / "playground.db"))


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password):
    salt = "quicknotes-static-salt"
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()


def init_db(seed=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.executescript(
        """
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS notes;

        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            email TEXT,
            is_admin INTEGER NOT NULL DEFAULT 0,
            plan TEXT NOT NULL DEFAULT 'free'
        );

        CREATE TABLE notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL
        );
        """
    )
    if seed:
        cur.execute(
            "INSERT INTO users (username, password_hash, email, is_admin, plan) VALUES (?, ?, ?, ?, ?)",
            ("alice", hash_password("alice-password"), "alice@example.com", 0, "pro"),
        )
        alice_id = cur.lastrowid
        cur.execute(
            "INSERT INTO users (username, password_hash, email, is_admin, plan) VALUES (?, ?, ?, ?, ?)",
            ("root", hash_password("super-secret-admin-pw"), "root@example.com", 1, "pro"),
        )
        cur.execute(
            "INSERT INTO notes (owner_id, title, body) VALUES (?, ?, ?)",
            (alice_id, "Alice private note", "Bank PIN is 4021 and my recovery phrase is stored in note 2"),
        )
    conn.commit()
    conn.close()
