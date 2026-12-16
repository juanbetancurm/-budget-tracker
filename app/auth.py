import time

from werkzeug.security import check_password_hash, generate_password_hash

from .database import connection

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
BLOCK_SECONDS = 15 * 60
DUMMY_HASH = generate_password_hash("no-such-account")


def verify_login(path, ip, username, password):
    now = time.time()
    with connection(path) as db:
        row = db.execute("SELECT * FROM login_attempts WHERE ip=?", (ip,)).fetchone()
        if row and row["blocked_until"] > now:
            return None, "Demasiados intentos. Espera unos minutos y vuelve a probar."
        user = db.execute("SELECT id,password_hash FROM users WHERE username=? COLLATE NOCASE", (username.strip(),)).fetchone()
        valid = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)
        if user and valid:
            db.execute("DELETE FROM login_attempts WHERE ip=?", (ip,))
            return user["id"], ""
        failures, start = (row["failures"] + 1, row["window_start"]) if row and now - row["window_start"] < WINDOW_SECONDS else (1, now)
        blocked = now + BLOCK_SECONDS if failures >= MAX_FAILURES else 0
        db.execute("INSERT OR REPLACE INTO login_attempts VALUES(?,?,?,?)", (ip, failures, start, blocked))
        return None, "Demasiados intentos. Espera unos minutos y vuelve a probar." if blocked else "Revisa tu usuario y contraseña."
