import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

DEFAULT_CATEGORIES = [
    "Vivienda", "Alimentación", "Servicios", "Transporte",
    "Salud", "Búsqueda de empleo", "Otros",
]

SCHEMA = [
    """CREATE TABLE users (
        id INTEGER PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
        display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
        timezone TEXT NOT NULL DEFAULT 'America/Bogota', created_at TEXT NOT NULL
    )""",
    """CREATE TABLE budgets (
        id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
        title TEXT NOT NULL, reason_code TEXT NOT NULL, reason_label TEXT NOT NULL DEFAULT '',
        initial_amount INTEGER NOT NULL CHECK(initial_amount > 0),
        currency TEXT NOT NULL DEFAULT 'COP' CHECK(currency = 'COP'),
        start_date TEXT NOT NULL, end_date TEXT NOT NULL, timezone TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','archived')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE categories (
        id INTEGER PRIMARY KEY, budget_id INTEGER NOT NULL REFERENCES budgets(id),
        name TEXT NOT NULL COLLATE NOCASE, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
        UNIQUE(budget_id, name), UNIQUE(budget_id, id)
    )""",
    """CREATE TABLE expenses (
        id INTEGER PRIMARY KEY, budget_id INTEGER NOT NULL REFERENCES budgets(id),
        category_id INTEGER NOT NULL, expense_date TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', amount INTEGER NOT NULL CHECK(amount > 0),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        FOREIGN KEY(budget_id, category_id) REFERENCES categories(budget_id, id)
    )""",
    "CREATE INDEX idx_budgets_owner ON budgets(owner_id, status, start_date)",
    "CREATE INDEX idx_expenses_budget_date ON expenses(budget_id, expense_date)",
    "CREATE INDEX idx_expenses_budget_category ON expenses(budget_id, category_id)",
    """CREATE TABLE IF NOT EXISTS login_attempts (
        ip TEXT PRIMARY KEY, failures INTEGER NOT NULL,
        window_start REAL NOT NULL, blocked_until REAL NOT NULL DEFAULT 0
    )""",
]


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 30000")
    return db


@contextmanager
def connection(path):
    db = connect(path)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path, initial_password=None):
    """Create a workspace or migrate the original travel DB without losing data."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        # Serialize concurrent Gunicorn startup and migration attempts.
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 1:
            return
        if version != 0:
            raise RuntimeError("Versión de base de datos no compatible.")
        username = os.environ.get("ADMIN_USERNAME", "admin").strip().lower()
        display_name = os.environ.get("ADMIN_DISPLAY_NAME", "Mi cuenta").strip()
        if not re.fullmatch(r"[a-z0-9@._+-]{3,100}", username) or not 1 <= len(display_name) <= 60:
            raise RuntimeError("Revisa ADMIN_USERNAME (3–100 caracteres) y ADMIN_DISPLAY_NAME (1–60 caracteres).")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        legacy = "settings" in tables
        settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone() if legacy else None
        password_hash = settings["password_hash"] if settings else None
        if not password_hash:
            if not initial_password or len(initial_password) < 12:
                raise RuntimeError("Define ADMIN_PASSWORD con al menos 12 caracteres en la primera ejecución.")
            password_hash = generate_password_hash(initial_password)
        if legacy:
            # A second read connection can back up while this holds the writer reservation.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
            backup_path = Path(path).parent / "backups" / f"before-general-{stamp}.sqlite3"
            backup_path.parent.mkdir(exist_ok=True)
            with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(backup_path)) as target:
                source.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("No se pudo verificar la copia previa a la migración.")
            os.chmod(backup_path, 0o600)
            db.execute("ALTER TABLE expenses RENAME TO legacy_expenses")
            db.execute("ALTER TABLE categories RENAME TO legacy_categories")
        for statement in SCHEMA:
            db.execute(statement)
        now = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO users(id,username,display_name,password_hash,created_at) VALUES(1,?,?,?,?)",
                   (username, display_name, password_hash, now))
        if legacy:
            db.execute("""INSERT INTO budgets(id,owner_id,title,reason_code,initial_amount,start_date,end_date,timezone,created_at,updated_at)
                          VALUES(1,1,'Mi viaje','travel',?,?,?,?,?,?)""",
                       (settings["initial_budget"], settings["trip_start"], settings["trip_end"], settings["timezone"], now, now))
            db.execute("INSERT INTO categories(id,budget_id,name,active) SELECT id,1,name,active FROM legacy_categories")
            missing = db.execute("SELECT DISTINCT category_id FROM legacy_expenses WHERE category_id NOT IN (SELECT id FROM categories)").fetchall()
            for row in missing:
                db.execute("INSERT INTO categories(id,budget_id,name) VALUES(?,1,?)", (row[0], f"Sin categoría {row[0]}"))
            db.execute("""INSERT INTO expenses(id,budget_id,category_id,expense_date,description,amount,created_at,updated_at)
                          SELECT id,1,category_id,expense_date,description,amount,created_at,updated_at FROM legacy_expenses""")
            before = tuple(db.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM legacy_expenses").fetchone())
            after = tuple(db.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM expenses").fetchone())
            if before != after or db.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("La migración no conserva los movimientos originales.")
        db.execute("PRAGMA user_version = 1")
