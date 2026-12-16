import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, abort, current_app, g, jsonify, request

from .budget import calculate_summary
from .database import DEFAULT_CATEGORIES, connection

api = Blueprint("api", __name__, url_prefix="/api")
REASONS = {
    "job_search": "Búsqueda de empleo", "travel": "Viaje", "emergency": "Emergencia",
    "savings": "Ahorro", "home": "Hogar", "purchase": "Compra",
    "education": "Educación", "event": "Evento", "other": "Otro motivo",
}


def db():
    return connection(current_app.config["DATABASE"])


def payload():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def error(message, status=400):
    return jsonify(error=message), status


@api.errorhandler(404)
def not_found(_):
    return error("No encontramos ese presupuesto o movimiento.", 404)


def amount_value(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r"[0-9]{1,12}", str(value).strip()):
        raise ValueError("El valor debe ser un número entero entre 1 y 999.999.999.999 COP, sin puntos ni decimales.")
    amount = int(value)
    if not 1 <= amount <= 999_999_999_999:
        raise ValueError("El valor debe estar entre 1 y 999.999.999.999 COP.")
    return amount


def iso_date(value):
    if not isinstance(value, str):
        raise ValueError("Escribe una fecha válida.")
    try:
        result = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Escribe una fecha válida.") from None
    if result.isoformat() != value:
        raise ValueError("Escribe una fecha válida (AAAA-MM-DD).")
    return result


def owned(conn, budget_id, write=False):
    row = conn.execute("SELECT * FROM budgets WHERE id=? AND owner_id=?", (budget_id, g.user["id"])).fetchone()
    if not row:
        abort(404)
    if write and row["status"] != "active":
        abort(409, description="Este presupuesto es de solo lectura. Reactívalo desde Configuración para modificarlo.")
    return row


@api.errorhandler(409)
def conflict(exc):
    return error(exc.description, 409)


def budget_values(data):
    reason = data.get("reason_code")
    label = str(data.get("reason_label", "")).strip()
    title = str(data.get("title", "")).strip()
    if not isinstance(reason, str) or reason not in REASONS:
        raise ValueError("Elige el motivo del presupuesto.")
    if reason == "other" and not 3 <= len(label) <= 50:
        raise ValueError("Escribe un motivo de 3 a 50 caracteres.")
    if len(title) > 60:
        raise ValueError("El nombre puede tener hasta 60 caracteres.")
    label = label if reason == "other" else ""
    title = title or (label if reason == "other" else REASONS[reason])
    amount = amount_value(data.get("initial_amount"))
    start, end = iso_date(data.get("start_date")), iso_date(data.get("end_date"))
    if not 0 <= (end - start).days <= 365:
        raise ValueError("La fecha final debe ser igual o posterior al inicio. El período máximo es de 366 días.")
    if data.get("currency", "COP") != "COP":
        raise ValueError("Esta versión usa pesos colombianos (COP).")
    tz = data.get("timezone", g.user["timezone"])
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValueError("Elige una zona horaria válida.") from None
    status = data.get("status", "active")
    if status not in ("active", "completed", "archived"):
        raise ValueError("Elige un estado válido.")
    return title, reason, label, amount, start.isoformat(), end.isoformat(), tz, status


def serialize_budget(row):
    result = dict(row)
    today = datetime.now(ZoneInfo(row["timezone"])).date().isoformat()
    result["today"] = today
    result["period_state"] = "upcoming" if today < row["start_date"] else "ended" if today > row["end_date"] else "current"
    result["reason"] = row["reason_label"] if row["reason_code"] == "other" else REASONS.get(row["reason_code"], "Presupuesto")
    return result


def expense_rows(conn, budget_id):
    return conn.execute("""SELECT e.id,e.expense_date AS date,e.expense_date,e.description,e.category_id,
                           c.name AS category,e.amount FROM expenses e JOIN categories c
                           ON c.id=e.category_id AND c.budget_id=e.budget_id
                           WHERE e.budget_id=? ORDER BY e.expense_date DESC,e.id DESC""", (budget_id,)).fetchall()


@api.get("/me")
def me():
    return jsonify(dict(g.user))


@api.get("/budgets")
def list_budgets():
    with db() as conn:
        rows = conn.execute("""SELECT b.*,COALESCE(SUM(e.amount),0) AS total_spent,
                               b.initial_amount-COALESCE(SUM(e.amount),0) AS remaining
                               FROM budgets b LEFT JOIN expenses e ON e.budget_id=b.id
                               WHERE b.owner_id=? GROUP BY b.id
                               ORDER BY CASE b.status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,b.created_at DESC,b.id DESC""", (g.user["id"],)).fetchall()
    return jsonify(budgets=[serialize_budget(row) for row in rows])


@api.post("/budgets")
def create_budget():
    data = payload()
    try:
        values = budget_values(data)
        planned = data.get("planned_expenses", [])
        if not isinstance(planned, list) or len(planned) > 100:
            raise ValueError("Puedes reservar hasta 100 pagos al crear el presupuesto.")
        clean_planned = []
        for item in planned:
            if not isinstance(item, dict):
                raise ValueError("Revisa los pagos previstos.")
            day = iso_date(item.get("date")).isoformat()
            if not values[4] <= day <= values[5]:
                raise ValueError("Todos los pagos previstos deben estar dentro del período.")
            amount = amount_value(item.get("amount"))
            description = str(item.get("description", "")).strip()
            if len(description) > 120:
                raise ValueError("La descripción puede tener hasta 120 caracteres.")
            clean_planned.append((day, amount, description, item.get("category")))
    except ValueError as exc:
        return error(str(exc))
    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute("""INSERT INTO budgets(owner_id,title,reason_code,reason_label,initial_amount,start_date,end_date,timezone,status,created_at,updated_at)
                              VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (g.user["id"], *values, now, now))
        budget_id = cur.lastrowid
        categories = DEFAULT_CATEGORIES if values[1] != "travel" else ["Alimentación", "Hospedaje", "Transporte", "Entretenimiento", "Compras", "Salud y emergencias", "Otros"]
        conn.executemany("INSERT INTO categories(budget_id,name) VALUES(?,?)", [(budget_id, name) for name in categories])
        category_map = {r["name"]: r["id"] for r in conn.execute("SELECT id,name FROM categories WHERE budget_id=?", (budget_id,))}
        for day, amount, description, category in clean_planned:
            if not isinstance(category, str) or category not in category_map:
                # Raise to roll back the entire creation, including seeded categories.
                abort(400, description="Elige una categoría válida para cada pago previsto.")
            conn.execute("INSERT INTO expenses(budget_id,category_id,expense_date,description,amount,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (budget_id, category_map[category], day, description, amount, now, now))
    return jsonify(id=budget_id), 201


@api.errorhandler(400)
def bad_request(exc):
    return error(exc.description)


@api.get("/budgets/<int:budget_id>")
def get_budget(budget_id):
    # Return one coherent snapshot so a switch cannot mix budgets in the browser.
    with db() as conn:
        conn.execute("BEGIN")
        budget = owned(conn, budget_id)
        expenses = expense_rows(conn, budget_id)
        categories = conn.execute("SELECT id,name FROM categories WHERE budget_id=? AND active=1 ORDER BY id", (budget_id,)).fetchall()
        return jsonify(budget=serialize_budget(budget), categories=[dict(r) for r in categories],
                       expenses=[dict(r) for r in expenses], summary=calculate_summary(budget, expenses))


@api.put("/budgets/<int:budget_id>")
def update_budget(budget_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        budget = owned(conn, budget_id)
        data = {**dict(budget), **payload()}
        try:
            values = budget_values(data)
        except ValueError as exc:
            return error(str(exc))
        if (values[4], values[5]) != (budget["start_date"], budget["end_date"]):
            outside = conn.execute("SELECT 1 FROM expenses WHERE budget_id=? AND (expense_date<? OR expense_date>?) LIMIT 1", (budget_id, values[4], values[5])).fetchone()
            if outside:
                return error("Hay movimientos fuera de esas fechas. Ajusta sus fechas antes de acortar el período.")
        conn.execute("""UPDATE budgets SET title=?,reason_code=?,reason_label=?,initial_amount=?,start_date=?,end_date=?,timezone=?,status=?,updated_at=?
                        WHERE id=? AND owner_id=?""", (*values, datetime.now(timezone.utc).isoformat(), budget_id, g.user["id"]))
    return get_budget(budget_id)


@api.post("/budgets/<int:budget_id>/archive")
def archive_budget(budget_id):
    with db() as conn:
        owned(conn, budget_id)
        conn.execute("UPDATE budgets SET status='archived',updated_at=? WHERE id=? AND owner_id=?", (datetime.now(timezone.utc).isoformat(), budget_id, g.user["id"]))
    return jsonify(message="Presupuesto archivado. Tus movimientos se conservan.")


@api.delete("/budgets/<int:budget_id>")
def delete_budget(budget_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        owned(conn, budget_id)
        if conn.execute("SELECT 1 FROM expenses WHERE budget_id=? LIMIT 1", (budget_id,)).fetchone():
            return error("Este presupuesto tiene movimientos. Puedes archivarlo para conservarlos.", 409)
        conn.execute("DELETE FROM categories WHERE budget_id=?", (budget_id,))
        conn.execute("DELETE FROM budgets WHERE id=? AND owner_id=?", (budget_id, g.user["id"]))
    return jsonify(message="Presupuesto vacío eliminado.")


@api.get("/budgets/<int:budget_id>/summary")
def summary(budget_id):
    with db() as conn:
        conn.execute("BEGIN")
        budget = owned(conn, budget_id)
        return jsonify(calculate_summary(budget, expense_rows(conn, budget_id)))


@api.get("/budgets/<int:budget_id>/expenses")
def list_expenses(budget_id):
    with db() as conn:
        owned(conn, budget_id)
        return jsonify(expenses=[dict(r) for r in expense_rows(conn, budget_id)])


def expense_values(data, budget, conn):
    day = iso_date(data.get("date")).isoformat()
    if not budget["start_date"] <= day <= budget["end_date"]:
        raise ValueError("La fecha del movimiento debe estar dentro del período del presupuesto.")
    amount = amount_value(data.get("amount"))
    category = data.get("category_id")
    if isinstance(category, bool) or not re.fullmatch(r"[0-9]{1,18}", str(category)):
        raise ValueError("Elige una categoría válida.")
    category = int(category)
    if not conn.execute("SELECT 1 FROM categories WHERE id=? AND budget_id=? AND active=1", (category, budget["id"])).fetchone():
        raise ValueError("La categoría no pertenece a este presupuesto.")
    description = str(data.get("description", "")).strip()
    if len(description) > 120:
        raise ValueError("La descripción puede tener hasta 120 caracteres.")
    return day, description, category, amount


@api.post("/budgets/<int:budget_id>/expenses")
def create_expense(budget_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        budget = owned(conn, budget_id, write=True)
        try:
            values = expense_values(payload(), budget, conn)
        except ValueError as exc:
            return error(str(exc))
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute("INSERT INTO expenses(budget_id,expense_date,description,category_id,amount,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (budget_id, *values, now, now))
    return jsonify(id=cur.lastrowid, message="Gasto guardado."), 201


@api.put("/budgets/<int:budget_id>/expenses/<int:expense_id>")
def update_expense(budget_id, expense_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        budget = owned(conn, budget_id, write=True)
        if not conn.execute("SELECT 1 FROM expenses WHERE id=? AND budget_id=?", (expense_id, budget_id)).fetchone():
            abort(404)
        try:
            values = expense_values(payload(), budget, conn)
        except ValueError as exc:
            return error(str(exc))
        conn.execute("UPDATE expenses SET expense_date=?,description=?,category_id=?,amount=?,updated_at=? WHERE id=? AND budget_id=?", (*values, datetime.now(timezone.utc).isoformat(), expense_id, budget_id))
    return jsonify(message="Gasto actualizado.")


@api.delete("/budgets/<int:budget_id>/expenses/<int:expense_id>")
def delete_expense(budget_id, expense_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        owned(conn, budget_id, write=True)
        cur = conn.execute("DELETE FROM expenses WHERE id=? AND budget_id=?", (expense_id, budget_id))
        if not cur.rowcount:
            abort(404)
    return jsonify(message="Gasto eliminado.")


@api.route("/budgets/<int:budget_id>/categories", methods=["GET", "POST"])
def categories(budget_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN")
        owned(conn, budget_id, write=request.method == "POST")
        if request.method == "GET":
            return jsonify(categories=[dict(r) for r in conn.execute("SELECT id,name FROM categories WHERE budget_id=? AND active=1 ORDER BY id", (budget_id,))])
        name = str(payload().get("name", "")).strip()
        if not 1 <= len(name) <= 40:
            return error("Escribe una categoría de 1 a 40 caracteres.")
        if any(r[0].casefold() == name.casefold() for r in conn.execute("SELECT name FROM categories WHERE budget_id=?", (budget_id,))):
            return error("Ya existe una categoría con ese nombre.")
        cur = conn.execute("INSERT INTO categories(budget_id,name) VALUES(?,?)", (budget_id, name))
    return jsonify(id=cur.lastrowid, name=name), 201


@api.put("/budgets/<int:budget_id>/categories/<int:category_id>")
def rename_category(budget_id, category_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        owned(conn, budget_id, write=True)
        name = str(payload().get("name", "")).strip()
        if not 1 <= len(name) <= 40:
            return error("Escribe una categoría de 1 a 40 caracteres.")
        if any(r[0].casefold() == name.casefold() for r in conn.execute("SELECT name FROM categories WHERE budget_id=? AND id<>?", (budget_id, category_id))):
            return error("Ya existe una categoría con ese nombre.")
        cur = conn.execute("UPDATE categories SET name=? WHERE id=? AND budget_id=? AND active=1", (name, category_id, budget_id))
        if not cur.rowcount:
            abort(404)
    return jsonify(id=category_id, name=name)
