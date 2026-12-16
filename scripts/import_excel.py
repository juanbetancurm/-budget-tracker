#!/usr/bin/env python3
"""Import validated expense rows from the workbook's Registro de gastos sheet."""
import argparse
import hashlib
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import connection

CATEGORY_ALIASES = {
    "entretenimiento y disfrute": "Entretenimiento",
    "otros gastos": "Otros",
}


def fingerprint(day, description, category, amount):
    raw = f"{day}\0{description.strip().casefold()}\0{category.strip().casefold()}\0{int(amount)}"
    return hashlib.sha256(raw.encode()).hexdigest()


def import_workbook(workbook_path, database_path, budget_id):
    book = load_workbook(workbook_path, read_only=True, data_only=True, keep_vba=False)
    if "Registro de gastos" not in book.sheetnames:
        raise SystemExit("No se encontró la hoja «Registro de gastos».")
    sheet = book["Registro de gastos"]
    imported = skipped = 0
    with connection(database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        budget = db.execute("SELECT start_date,end_date,status FROM budgets WHERE id=?", (budget_id,)).fetchone()
        if not budget or budget["status"] != "active":
            book.close()
            raise SystemExit("El presupuesto de destino debe existir y estar activo.")
        categories = {row["name"].casefold(): row["id"] for row in db.execute("SELECT id,name FROM categories WHERE budget_id=? AND active=1", (budget_id,))}
        existing = {fingerprint(row[0], row[1], row[3], row[2]) for row in db.execute("SELECT e.expense_date,e.description,e.amount,c.name FROM expenses e JOIN categories c ON c.id=e.category_id AND c.budget_id=e.budget_id WHERE e.budget_id=?", (budget_id,))}
        for values in sheet.iter_rows(min_row=7, values_only=True):
            row = list(values) + [None] * 5
            raw_date, description, category, _, amount = row[:5]
            if not any((raw_date, description, category, amount)):
                continue
            if isinstance(raw_date, datetime):
                expense_date = raw_date.date()
            elif isinstance(raw_date, date):
                expense_date = raw_date
            else:
                skipped += 1
                continue
            description, category = str(description or "").strip(), str(category or "").strip()
            category = CATEGORY_ALIASES.get(category.casefold(), category)
            if not category or not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount <= 0 or int(amount) != amount:
                skipped += 1
                continue
            day = expense_date.isoformat()
            if not budget["start_date"] <= day <= budget["end_date"] or len(description) > 120 or amount > 999_999_999_999:
                skipped += 1
                continue
            key = category.casefold()
            if key not in categories:
                archived = db.execute("SELECT id FROM categories WHERE budget_id=? AND name=? COLLATE NOCASE", (budget_id, category)).fetchone()
                if archived:
                    db.execute("UPDATE categories SET active=1 WHERE id=? AND budget_id=?", (archived["id"], budget_id))
                    categories[key] = archived["id"]
                else:
                    categories[key] = db.execute("INSERT INTO categories(budget_id,name) VALUES(?,?)", (budget_id, category)).lastrowid
            amount = int(amount)
            digest = fingerprint(day, description, category, amount)
            if digest in existing:
                skipped += 1
                continue
            stamp = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO expenses(budget_id,expense_date,description,category_id,amount,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (budget_id, day, description, categories[key], amount, stamp, stamp))
            existing.add(digest)
            imported += 1
    book.close()
    return imported, skipped


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook")
    parser.add_argument("--database", default="/data/travel_budget.sqlite3")
    parser.add_argument("--budget-id", type=int, required=True, help="ID del presupuesto de destino; sus gastos no se mezclan con otros presupuestos")
    args = parser.parse_args()
    result = import_workbook(args.workbook, args.database, args.budget_id)
    print(f"Importados: {result[0]} · Omitidos o repetidos: {result[1]}")
