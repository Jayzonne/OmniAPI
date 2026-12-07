"""Base de données locale (SQLite) : réglages, plugins, données, journal, clés d'API."""

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "omniapi.db"

_lock = threading.RLock()
_conn = None


def conn():
    global _conn
    with _lock:
        if _conn is None:
            DATA_DIR.mkdir(exist_ok=True)
            _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _init(_conn)
        return _conn


def _init(c):
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT
        );
        CREATE TABLE IF NOT EXISTS plugins (
            id TEXT PRIMARY KEY,
            enabled INTEGER DEFAULT 0,
            interval_minutes INTEGER,
            lookback_days INTEGER DEFAULT 3,
            config TEXT DEFAULT '{}',
            state TEXT DEFAULT '{}',
            last_run TEXT,
            last_status TEXT,
            last_message TEXT
        );
        CREATE TABLE IF NOT EXISTS records (
            plugin TEXT, metric TEXT, day TEXT, value REAL,
            measured_at TEXT, updated_at TEXT,
            PRIMARY KEY (plugin, metric, day)
        );
        CREATE TABLE IF NOT EXISTS items (
            plugin TEXT, kind TEXT, item_key TEXT, day TEXT, payload TEXT, received_at TEXT,
            PRIMARY KEY (plugin, kind, item_key)
        );
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plugin TEXT, started_at TEXT, finished_at TEXT,
            status TEXT, message TEXT, records INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, key TEXT UNIQUE, created_at TEXT, last_used TEXT
        );
        """
    )
    c.commit()


def now():
    return datetime.now().isoformat(timespec="seconds")


def q(sql, params=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, params).fetchall()]


def x(sql, params=()):
    with _lock:
        cur = conn().execute(sql, params)
        conn().commit()
        return cur


# ---------- réglages ----------

def get_setting(key, default=None):
    rows = q("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(rows[0]["value"]) if rows else default


def set_setting(key, value):
    x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
      (key, json.dumps(value)))


# ---------- plugins ----------

def plugin_row(pid, default_interval=60):
    rows = q("SELECT * FROM plugins WHERE id=?", (pid,))
    if not rows:
        x("INSERT INTO plugins(id, interval_minutes, enabled) VALUES(?,?,1)", (pid, default_interval))
        rows = q("SELECT * FROM plugins WHERE id=?", (pid,))
    r = rows[0]
    r["config"] = json.loads(r["config"] or "{}")
    r["state"] = json.loads(r["state"] or "{}")
    return r


def update_plugin(pid, **fields):
    for k in ("config", "state"):
        if k in fields:
            fields[k] = json.dumps(fields[k])
    sets = ", ".join(f"{k}=?" for k in fields)
    x(f"UPDATE plugins SET {sets} WHERE id=?", (*fields.values(), pid))


# ---------- données ----------

def upsert_records(plugin, records):
    """records : liste de dict {metric, day, value, measured_at?}"""
    n = 0
    with _lock:
        c = conn()
        for r in records:
            if r.get("value") is None:
                continue
            c.execute(
                """INSERT INTO records(plugin, metric, day, value, measured_at, updated_at)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(plugin, metric, day) DO UPDATE SET
                   value=excluded.value, measured_at=excluded.measured_at, updated_at=excluded.updated_at""",
                (plugin, r["metric"], r["day"], float(r["value"]), r.get("measured_at"), now()),
            )
            n += 1
        c.commit()
    return n


def upsert_items(plugin, kind, items):
    """items : liste de (item_key, day, payload_dict). Évite les doublons quand une source renvoie les mêmes données."""
    with _lock:
        c = conn()
        for key, day, payload in items:
            c.execute(
                """INSERT INTO items(plugin, kind, item_key, day, payload, received_at) VALUES(?,?,?,?,?,?)
                   ON CONFLICT(plugin, kind, item_key) DO UPDATE SET day=excluded.day, payload=excluded.payload,
                   received_at=excluded.received_at""",
                (plugin, kind, key, day, json.dumps(payload), now()),
            )
        c.commit()


def items_for(plugin, kind, days):
    if not days:
        return []
    marks = ",".join("?" * len(days))
    rows = q(f"SELECT day, payload FROM items WHERE plugin=? AND kind=? AND day IN ({marks})",
             (plugin, kind, *days))
    return [(r["day"], json.loads(r["payload"])) for r in rows]


# ---------- journal ----------

def start_run(plugin):
    return x("INSERT INTO runs(plugin, started_at, status) VALUES(?,?,?)", (plugin, now(), "en cours")).lastrowid


def end_run(run_id, status, message, records=0):
    x("UPDATE runs SET finished_at=?, status=?, message=?, records=? WHERE id=?",
      (now(), status, message, records, run_id))
    x("DELETE FROM runs WHERE id < (SELECT MAX(id) - 500 FROM runs)")
