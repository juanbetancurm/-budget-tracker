import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from app.budget import calculate_summary
from app.database import connection, initialize
from scripts.backup_db import backup
from scripts.restore_db import restore

PASSWORD = "correct-horse-battery"


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "test.sqlite3")
        self.config = {"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE": self.path,
                       "ADMIN_PASSWORD": PASSWORD, "SESSION_COOKIE_SECURE": False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.login()
        self.budget_id = self.create_budget()["id"]
        self.prefix = f"/api/budgets/{self.budget_id}"
        self.category_id = self.api(self.prefix).json["categories"][0]["id"]

    def tearDown(self):
        self.temp.cleanup()

    def login(self, client=None, username="admin", password=PASSWORD):
        client = client or self.client
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess["login_csrf"]
        result = client.post("/login", data={"csrf_token": token, "username": username, "password": password})
        self.assertEqual(result.status_code, 302)
        return client

    def api(self, path, method="get", client=None, **kwargs):
        client = client or self.client
        with client.session_transaction() as sess:
            token = sess["csrf_token"]
        kwargs.setdefault("headers", {})["X-CSRF-Token"] = token
        return getattr(client, method)(path, **kwargs)

    def budget_data(self, **overrides):
        return {"title": "Mis dos meses", "reason_code": "job_search", "initial_amount": 5000000,
                "currency": "COP", "start_date": "2026-12-16", "end_date": "2027-02-15", "timezone": "America/Bogota", **overrides}

    def create_budget(self, client=None, **overrides):
        result = self.api("/api/budgets", "post", client=client, json=self.budget_data(**overrides))
        self.assertEqual(result.status_code, 201, result.json)
        return result.json

    def expense(self, **overrides):
        return self.api(self.prefix + "/expenses", "post", json={"date": "2026-12-16", "amount": 100000,
                       "category_id": self.category_id, "description": "Arriendo", **overrides})

    def second_user(self):
        result = self.app.test_cli_runner().invoke(args=["create-user", "--username", "andres", "--name", "Andrés", "--password", PASSWORD])
        self.assertEqual(result.exit_code, 0, result.output)
        return self.login(self.app.test_client(), "andres")

    def test_authentication_csrf_health_and_headers(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get("/").status_code, 302)
        self.assertEqual(anonymous.get("/api/budgets").status_code, 401)
        self.assertEqual(anonymous.get("/api/me").status_code, 401)
        self.assertEqual(anonymous.get("/health").json, {"status": "ok"})
        self.assertEqual(self.client.post("/api/budgets", json=self.budget_data()).status_code, 400)
        self.assertEqual(self.client.post("/logout").status_code, 400)
        page = self.client.get("/")
        self.assertIn("default-src 'self'", page.headers["Content-Security-Policy"])
        self.assertEqual(page.headers["X-Frame-Options"], "DENY")
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertIn("HttpOnly", page.headers.get("Set-Cookie", ""))
        self.assertEqual(self.api("/logout", "post").status_code, 302)
        self.assertEqual(self.client.get("/api/budgets").status_code, 401)

    def test_login_rate_limit_and_generic_errors(self):
        client = self.app.test_client()
        self.assertEqual(client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code, 400)
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess["login_csrf"]
        messages = []
        for i in range(5):
            r = client.post("/login", data={"csrf_token": token, "username": "missing" if i % 2 else "admin", "password": "wrong"})
            self.assertEqual(r.status_code, 401)
            messages.append(r.get_data(as_text=True))
        self.assertIn("Revisa tu usuario y contraseña", messages[0])
        self.assertIn("Revisa tu usuario y contraseña", messages[1])
        self.assertIn("Demasiados intentos", messages[4])
        self.assertEqual(client.post("/login", data={"csrf_token": token, "username": "admin", "password": PASSWORD}).status_code, 401)

    def test_each_user_has_private_budgets_and_credentials(self):
        other = self.second_user()
        self.assertEqual(self.api("/api/budgets", client=other).json["budgets"], [])
        own = self.create_budget(client=other, title="Plan de Andrés")
        self.assertNotEqual(own["id"], self.budget_id)
        self.assertEqual(self.api("/api/me", client=other).json["display_name"], "Andrés")
        self.assertEqual(len(self.api("/api/budgets").json["budgets"]), 1)
        with connection(self.path) as conn:
            hashes = [r[0] for r in conn.execute("SELECT password_hash FROM users")]
        self.assertTrue(all(h != PASSWORD and check_password_hash(h, PASSWORD) for h in hashes))
        self.assertNotEqual(hashes[0], hashes[1])

    def test_all_foreign_budget_operations_are_rejected(self):
        eid = self.expense().json["id"]
        other = self.second_user()
        operations = [(self.prefix, "get", None), (self.prefix, "put", {"title": "Stolen"}),
                      (self.prefix, "delete", None), (self.prefix + "/archive", "post", {}),
                      (self.prefix + "/summary", "get", None), (self.prefix + "/expenses", "get", None),
                      (self.prefix + "/expenses", "post", {}), (self.prefix + f"/expenses/{eid}", "put", {}),
                      (self.prefix + f"/expenses/{eid}", "delete", None), (self.prefix + "/categories", "get", None),
                      (self.prefix + "/categories", "post", {"name": "Hack"}),
                      (self.prefix + f"/categories/{self.category_id}", "put", {"name": "Hack"})]
        for path, method, data in operations:
            with self.subTest(path=path, method=method):
                self.assertEqual(self.api(path, method, client=other, **({"json": data} if data is not None else {})).status_code, 404)
        self.assertEqual(self.api(self.prefix).json["summary"]["total_spent"], 100000)

    def test_crud_and_summary_reconcile(self):
        first = self.expense(amount=150000).json["id"]
        future = self.expense(amount=200000, date="2027-01-16").json["id"]
        snapshot = self.api(self.prefix).json
        s = snapshot["summary"]
        self.assertEqual(s["remaining"], 4650000)
        self.assertEqual(s["total_spent"], 350000)
        self.assertEqual(sum(c["amount"] for c in s["categories"]), 350000)
        self.assertEqual(sum(d["amount"] for d in s["daily"]), 350000)
        self.assertEqual(s["trip_days"], 62)
        self.assertEqual(self.api(self.prefix + f"/expenses/{first}", "put", json={"date": "2026-12-17", "amount": 100000, "category_id": self.category_id, "description": "Nuevo"}).status_code, 200)
        self.assertEqual(self.api(self.prefix + f"/expenses/{future}", "delete").status_code, 200)
        self.assertEqual(self.api(self.prefix + "/summary").json["total_spent"], 100000)
        self.assertEqual(self.api(self.prefix + f"/expenses/{future}", "delete").status_code, 404)

    def test_cross_budget_expenses_and_categories_cannot_mix(self):
        other_id = self.create_budget()["id"]
        other_prefix = f"/api/budgets/{other_id}"
        category = self.api(other_prefix).json["categories"][0]["id"]
        self.assertEqual(self.expense(category_id=category).status_code, 400)
        eid = self.expense().json["id"]
        self.assertEqual(self.api(other_prefix + f"/expenses/{eid}", "delete").status_code, 404)
        self.assertEqual(self.api(other_prefix + f"/expenses/{eid}", "put", json={}).status_code, 404)
        self.assertEqual(self.api(other_prefix).json["summary"]["total_spent"], 0)
        with self.assertRaises(sqlite3.IntegrityError), connection(self.path) as conn:
            conn.execute("INSERT INTO expenses(budget_id,category_id,expense_date,amount,created_at,updated_at) VALUES(?,?,?,1,'now','now')", (self.budget_id, category, "2026-12-16"))

    def test_validation_of_money_dates_and_untrusted_json(self):
        for value in [0, -1, True, 1.2, "12.5", "1.000", "1000000000000", None, [], {}]:
            with self.subTest(value=value):
                self.assertEqual(self.expense(amount=value).status_code, 400)
                self.assertEqual(self.api("/api/budgets", "post", json=self.budget_data(initial_amount=value)).status_code, 400)
        for value in ["2026-02-30", "20261216", "2026-12-15", "2027-02-16", None]:
            self.assertEqual(self.expense(date=value).status_code, 400)
        self.assertEqual(self.expense(category_id=True).status_code, 400)
        self.assertEqual(self.expense(category_id="9" * 40).status_code, 400)
        self.assertEqual(self.expense(description="a" * 121).status_code, 400)
        for body in [[], None, "hello", {"reason_code": {}}, self.budget_data(timezone="Not/AZone"), self.budget_data(currency="USD"), self.budget_data(end_date="2026-01-01"), self.budget_data(end_date="2029-01-01")]:
            self.assertEqual(self.api("/api/budgets", "post", json=body).status_code, 400)

    def test_every_reason_and_custom_reason_validation(self):
        from app.routes import REASONS
        for reason in REASONS:
            self.create_budget(reason_code=reason, reason_label="Mi proyecto" if reason == "other" else "")
        for label in ["", "ab", "a" * 51]:
            self.assertEqual(self.api("/api/budgets", "post", json=self.budget_data(reason_code="other", reason_label=label)).status_code, 400)
        self.assertEqual(self.api(self.prefix, "put", json={"initial_amount": 3000000, "title": "Mi plan actualizado"}).json["budget"]["initial_amount"], 3000000)

    def test_known_payments_are_created_atomically_and_count_once(self):
        created = self.create_budget(planned_expenses=[{"date": "2027-01-01", "amount": "900000", "description": "Arriendo enero", "category": "Vivienda"}, {"date": "2027-02-01", "amount": 900000, "description": "Arriendo febrero", "category": "Vivienda"}])
        snapshot = self.api(f"/api/budgets/{created['id']}").json
        self.assertEqual(snapshot["summary"]["total_spent"], 1800000)
        self.assertEqual(snapshot["summary"]["remaining"], 3200000)
        self.assertEqual(len(snapshot["expenses"]), 2)
        before = len(self.api("/api/budgets").json["budgets"])
        bad = self.api("/api/budgets", "post", json=self.budget_data(planned_expenses=[{"date": "2027-01-01", "amount": 1000, "category": "Foreign"}]))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(len(self.api("/api/budgets").json["budgets"]), before)
        bad = self.api("/api/budgets", "post", json=self.budget_data(planned_expenses=[{"date": "2027-01-01", "amount": 1000, "category": {}}]))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(len(self.api("/api/budgets").json["budgets"]), before)

    def test_edit_dates_cannot_strand_expenses_and_edit_amount_preserves_them(self):
        self.expense(date="2027-02-15", amount=200000)
        self.assertEqual(self.api(self.prefix, "put", json={"end_date": "2027-02-14"}).status_code, 400)
        snapshot = self.api(self.prefix, "put", json={"initial_amount": 100000}).json
        self.assertEqual(snapshot["summary"]["remaining"], -100000)
        self.assertEqual(snapshot["summary"]["percent_used"], 200)
        self.assertEqual(snapshot["summary"]["recommended_daily"], 0)
        self.assertTrue(snapshot["summary"]["warning"])
        self.assertEqual(len(snapshot["expenses"]), 1)

    def test_archive_and_complete_are_read_only_but_reactivation_is_possible(self):
        eid = self.expense().json["id"]
        self.assertEqual(self.api(self.prefix, "delete").status_code, 409)
        self.assertEqual(self.api(self.prefix + "/archive", "post").status_code, 200)
        self.assertEqual(self.api(self.prefix).json["budget"]["status"], "archived")
        self.assertEqual(self.expense().status_code, 409)
        self.assertEqual(self.api(self.prefix + f"/expenses/{eid}", "delete").status_code, 409)
        self.assertEqual(self.api(self.prefix + "/categories", "post", json={"name": "New"}).status_code, 409)
        self.assertEqual(self.api(self.prefix, "put", json={"status": "completed"}).status_code, 200)
        self.assertEqual(self.expense().status_code, 409)
        self.assertEqual(self.api(self.prefix, "put", json={"status": "active"}).status_code, 200)
        self.assertEqual(self.expense().status_code, 201)

    def test_empty_budget_can_be_removed(self):
        self.assertEqual(self.api(self.prefix, "delete").status_code, 200)
        self.assertEqual(self.api(self.prefix).status_code, 404)

    def test_category_rename_preserves_history_and_names_are_scoped(self):
        self.expense()
        self.assertEqual(self.api(self.prefix + f"/categories/{self.category_id}", "put", json={"name": "Arriendo"}).status_code, 200)
        self.assertEqual(self.api(self.prefix).json["expenses"][0]["category"], "Arriendo")
        self.assertEqual(self.api(self.prefix + "/categories", "post", json={"name": "arriendo"}).status_code, 400)
        other_id = self.create_budget()["id"]
        self.assertEqual(self.api(f"/api/budgets/{other_id}/categories", "post", json={"name": "Arriendo"}).status_code, 201)

    def test_dates_before_during_after_and_future_payments(self):
        settings = {"initial_amount": 1000, "start_date": "2026-11-07", "end_date": "2026-11-16", "timezone": "America/Bogota"}
        future = [{"amount": 200, "expense_date": "2026-11-16", "category": "Arriendo"}]
        before = calculate_summary(settings, future, date(2026, 11, 1))
        self.assertEqual(before["remaining_days"], 10)
        self.assertEqual(before["recommended_daily"], 80)
        self.assertEqual(before["period_state"], "upcoming")
        self.assertEqual(before["future_reserved"], 200)
        self.assertEqual(before["total_spent"], 200)
        self.assertEqual(calculate_summary(settings, [], date(2026, 11, 7))["remaining_days"], 10)
        self.assertEqual(calculate_summary(settings, [], date(2026, 11, 16))["remaining_days"], 1)
        after = calculate_summary(settings, [], date(2026, 11, 17))
        self.assertEqual(after["remaining_days"], 0)
        self.assertEqual(after["recommended_daily"], 0)
        self.assertTrue(after["warning"])
        self.assertEqual(after["period_state"], "ended")

    def test_timezone_controls_today(self):
        from datetime import datetime as real_datetime, timezone
        from unittest.mock import patch
        settings = {"initial_amount": 1000, "start_date": "2026-12-16", "end_date": "2026-12-17", "timezone": "America/Bogota"}
        instant = real_datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
        with patch("app.budget.datetime") as clock:
            clock.now.side_effect = lambda tz: instant.astimezone(tz)
            self.assertEqual(calculate_summary(settings, [])["today"], "2026-12-16")
            settings["timezone"] = "Europe/Madrid"
            self.assertEqual(calculate_summary(settings, [])["today"], "2026-12-17")

    def test_backup_restore_and_reinitialization_preserve_multiple_users(self):
        self.expense()
        other = self.second_user()
        self.create_budget(client=other)
        target, restored = os.path.join(self.temp.name, "backup.sqlite3"), os.path.join(self.temp.name, "restored.sqlite3")
        backup(self.path, target)
        restore(target, restored)
        initialize(restored)
        again = create_app({**self.config, "DATABASE": restored})
        with connection(restored) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM budgets").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT SUM(amount) FROM expenses").fetchone()[0], 100000)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(again.test_client().get("/health").status_code, 200)

    def test_concurrent_initialization_is_idempotent(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: initialize(self.path, PASSWORD), range(4)))
        with connection(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM budgets").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0], 7)

    def test_password_reset_and_account_provisioning(self):
        runner = self.app.test_cli_runner()
        self.assertNotEqual(runner.invoke(args=["create-user", "--username", "bad", "--name", "Bad", "--password", "short"]).exit_code, 0)
        self.assertNotEqual(runner.invoke(args=["create-user", "--username", "admin", "--name", "Duplicate", "--password", PASSWORD]).exit_code, 0)
        result = runner.invoke(args=["reset-password", "--username", "admin", "--password", "a-new-private-password"])
        self.assertEqual(result.exit_code, 0)
        self.login(self.app.test_client(), password="a-new-private-password")

    def test_excel_import_is_scoped_and_does_not_duplicate_records(self):
        from datetime import datetime
        from openpyxl import Workbook
        from scripts.import_excel import import_workbook
        path = os.path.join(self.temp.name, "travel.xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Registro de gastos"
        for index, row in enumerate([
            [datetime(2026, 12, 16), "Bus", "Transporte", None, 10000],
            [datetime(2026, 12, 16), "Bus", "Transporte", None, 10000],
            [datetime(2026, 12, 15), "Fuera del período", "Otros", None, 20000],
            [datetime(2026, 12, 17), "Fracción de peso", "Otros", None, 12.5],
        ], 7):
            for column, value in enumerate(row, 1):
                sheet.cell(index, column, value)
        workbook.save(path)
        workbook.close()
        self.assertEqual(import_workbook(path, self.path, self.budget_id), (1, 3))
        self.assertEqual(import_workbook(path, self.path, self.budget_id), (0, 4))
        other = self.create_budget()["id"]
        self.assertEqual(import_workbook(path, self.path, other), (1, 3))
        self.assertEqual(self.api(self.prefix + "/summary").json["total_spent"], 10000)
        self.assertEqual(self.api(f"/api/budgets/{other}/summary").json["total_spent"], 10000)


class MigrationTests(unittest.TestCase):
    def test_original_travel_data_is_backed_up_preserved_and_retry_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "old.sqlite3")
            hashed = generate_password_hash(PASSWORD)
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE settings(id INTEGER PRIMARY KEY, initial_budget INTEGER, trip_start TEXT, trip_end TEXT, timezone TEXT, currency TEXT, password_hash TEXT);
                    CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE, active INTEGER DEFAULT 1);
                    CREATE TABLE expenses(id INTEGER PRIMARY KEY,expense_date TEXT,description TEXT,category_id INTEGER REFERENCES categories(id),amount INTEGER,created_at TEXT,updated_at TEXT);
                    INSERT INTO categories VALUES(4,'Alimentación',1);
                    INSERT INTO categories VALUES(9,'Transporte',1);
                    INSERT INTO expenses VALUES(7,'2026-11-07','Cena',4,125000,'original-created','original-updated');
                    INSERT INTO expenses VALUES(8,'2026-11-08','Bus',9,75000,'stamp','stamp');
                """)
                conn.execute("INSERT INTO settings VALUES(1,5000000,'2026-11-07','2026-11-16','America/Bogota','COP',?)", (hashed,))
            initialize(path)
            initialize(path)
            backups = list(Path(folder, "backups").glob("*.sqlite3"))
            self.assertEqual(len(backups), 1)
            with closing(sqlite3.connect(backups[0])) as original:
                self.assertEqual(original.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertEqual(original.execute("SELECT SUM(amount) FROM expenses").fetchone()[0], 200000)
            with connection(path) as conn:
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT password_hash FROM users").fetchone()[0], hashed)
                self.assertEqual(conn.execute("SELECT title FROM budgets").fetchone()[0], "Mi viaje")
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM budgets").fetchone()[0], 1)
                self.assertEqual(tuple(conn.execute("SELECT COUNT(*),SUM(amount) FROM expenses").fetchone()), (2, 200000))
                self.assertEqual(tuple(conn.execute("SELECT category_id,created_at,updated_at FROM expenses WHERE id=7").fetchone()), (4, "original-created", "original-updated"))
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM legacy_expenses").fetchone()[0], 2)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
