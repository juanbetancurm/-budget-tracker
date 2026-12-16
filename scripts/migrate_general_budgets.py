#!/usr/bin/env python3
"""Back up, migrate, and verify the persistent database before starting workers."""
import os
import argparse
import sys
from pathlib import Path

# Support direct execution in the container and from the repository directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import connection, initialize


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=os.environ.get("DATABASE_PATH", "/data/travel_budget.sqlite3"))
    path = parser.parse_args().database
    initialize(path, os.environ.get("ADMIN_PASSWORD"))
    with connection(path) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise SystemExit("La verificación de la base no pasó. No inicies la aplicación.")
        print("Esquema", db.execute("PRAGMA user_version").fetchone()[0], "· integridad verificada")
        print("Usuarios:", db.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        print("Presupuestos:", db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0])
        print("Movimientos:", db.execute("SELECT COUNT(*) FROM expenses").fetchone()[0])
