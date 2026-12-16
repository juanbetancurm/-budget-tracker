import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import click
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix

from .database import connection, initialize
from .routes import api


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE=os.environ.get("DATABASE_PATH", "/data/travel_budget.sqlite3"),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 12,
        MAX_CONTENT_LENGTH=1024 * 1024,
        TESTING=False,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        if app.config["TESTING"]:
            app.config["SECRET_KEY"] = "test-only-secret"
        else:
            raise RuntimeError("Configura SECRET_KEY en el entorno antes de iniciar la aplicación.")

    if os.environ.get("TRUST_PROXY", "false").lower() == "true" and not app.config["TESTING"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    initialize(app.config["DATABASE"], app.config.get("ADMIN_PASSWORD"))
    app.register_blueprint(api)

    @app.before_request
    def protect_all_but_login_and_health():
        if request.endpoint in {"login", "health", "static"} or request.endpoint is None:
            return None
        with connection(app.config["DATABASE"]) as db:
            g.user = db.execute("SELECT id,username,display_name,timezone FROM users WHERE id=?", (session.get("user_id"),)).fetchone()
        if not g.user:
            if request.path.startswith("/api/"):
                return jsonify(error="Debes iniciar sesión."), 401
            return redirect(url_for("login"))
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            if not sent or sent != session.get("csrf_token"):
                return jsonify(error="La sesión venció. Actualiza la página e inténtalo de nuevo."), 400
        return None

    @app.get("/health")
    def health():
        try:
            with connection(app.config["DATABASE"]) as db:
                db.execute("SELECT 1")
            return jsonify(status="ok")
        except Exception:
            return jsonify(status="error"), 503

    @app.after_request
    def security_headers(response):
        if request.endpoint != "static":
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("user_id"):
            return redirect(url_for("index"))
        if request.method == "GET":
            return render_template("login.html", csrf_token=session.setdefault("login_csrf", os.urandom(24).hex()))
        csrf = request.form.get("csrf_token", "")
        if not csrf or csrf != session.get("login_csrf"):
            return render_template("login.html", error="La página venció. Vuelve a intentarlo.", csrf_token=session.setdefault("login_csrf", os.urandom(24).hex())), 400
        from .auth import verify_login
        user_id, message = verify_login(app.config["DATABASE"], request.remote_addr or "unknown", request.form.get("username", "admin"), request.form.get("password", ""))
        if not user_id:
            return render_template("login.html", error=message, csrf_token=session["login_csrf"]), 401
        session.clear()
        session.permanent = True
        session["user_id"] = user_id
        session["csrf_token"] = os.urandom(32).hex()
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def index():
        return render_template("index.html", csrf_token=session["csrf_token"], user=g.user)

    @app.cli.command("create-user")
    @click.option("--username", prompt=True)
    @click.option("--name", prompt="Nombre para mostrar")
    @click.password_option(confirmation_prompt=True)
    def create_user(username, name, password):
        """Create a private account; public registration is intentionally disabled."""
        username, name = username.strip().lower(), name.strip()
        if not re.fullmatch(r"[a-z0-9@._+-]{3,100}", username) or not 1 <= len(name) <= 60 or len(password) < 12:
            raise click.ClickException("Usuario: 3–100 caracteres; nombre: 1–60; contraseña: mínimo 12.")
        try:
            with connection(app.config["DATABASE"]) as db:
                db.execute("INSERT INTO users(username,display_name,password_hash,created_at) VALUES(?,?,?,?)", (username, name, generate_password_hash(password), datetime.now(timezone.utc).isoformat()))
        except sqlite3.IntegrityError:
            raise click.ClickException("Ese usuario ya existe.") from None
        click.echo("Cuenta creada. Sus presupuestos serán privados.")

    @app.cli.command("reset-password")
    @click.option("--username", prompt=True)
    @click.password_option(confirmation_prompt=True)
    def reset_password(username, password):
        """Reset an account credential through trusted server access."""
        if len(password) < 12:
            raise click.ClickException("La contraseña debe tener al menos 12 caracteres.")
        with connection(app.config["DATABASE"]) as db:
            result = db.execute("UPDATE users SET password_hash=? WHERE username=? COLLATE NOCASE", (generate_password_hash(password), username.strip()))
            if not result.rowcount:
                raise click.ClickException("No encontramos esa cuenta.")
        click.echo("Contraseña actualizada.")

    return app
