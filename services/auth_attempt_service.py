"""Atomic, bounded identity and shared-service throttles without raw identifiers."""
import hashlib
import time
from contextlib import closing

from repositories.sqlite_repository import SQLiteRepository


LIMITS = {"login": (10, 900), "reset": (3, 900), "signup": (3, 900),
          "register": (10, 900), "redeem": (10, 900)}
SITE_LIMITS = {"login": (120, 60), "register": (60, 60), "redeem": (60, 60),
               "reset": (20, 900), "signup": (20, 900)}


def identity_hash(email):
    return hashlib.sha256(str(email).strip().lower().encode()).hexdigest()


def claim_attempt(email, purpose, database_path, now=None):
    limit, window = LIMITS[purpose]
    now = int(time.time() if now is None else now)
    scopes = [(identity_hash(email), purpose, limit, window)]
    shared_limit, shared_window = SITE_LIMITS[purpose]
    # Separate purpose namespace means an email cannot collide with a site bucket.
    scopes.append(("site", "site_" + purpose, shared_limit, shared_window))
    if purpose in {"signup", "reset"}:
        scopes.append(("site", "site_transactional_email", 80, 86400))
    with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM auth_attempt_windows WHERE window_start < ?", (now - 86400,))
        updates = []
        for key, scoped_purpose, cap, seconds in scopes:
            row = connection.execute(
                "SELECT window_start,attempts FROM auth_attempt_windows WHERE identity_hash=? AND purpose=?",
                (key, scoped_purpose)).fetchone()
            if row is None or now >= row[0] + seconds:
                updates.append((key, scoped_purpose, now, 1))
            elif row[1] >= cap:
                return False
            else:
                updates.append((key, scoped_purpose, row[0], row[1] + 1))
        connection.executemany(
            "INSERT INTO auth_attempt_windows VALUES(?,?,?,?) ON CONFLICT(identity_hash,purpose) "
            "DO UPDATE SET window_start=excluded.window_start,attempts=excluded.attempts", updates)
        return True


def clear_login_attempts(email, database_path):
    with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
        connection.execute("DELETE FROM auth_attempt_windows WHERE identity_hash=? AND purpose='login'", (identity_hash(email),))
