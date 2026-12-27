"""Private professional annual pilot: exact recipient, one opaque code and account binding."""
import hashlib
import secrets
import time
from contextlib import closing

from repositories.sqlite_repository import SQLiteRepository

PILOT_LIMIT = 5
PILOT_AMOUNT = 99900
PILOT_LABEL = "999 $ CA par an"
PILOT_METADATA = "approved_999_v1"


def _hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _require_admin(connection, actor_id):
    actor = connection.execute("SELECT role FROM users WHERE id=?", (actor_id,)).fetchone()
    if not actor or actor["role"] != "admin":
        raise PermissionError("Accès Administration refusé.")


def issue_invitation(actor_id, email, database_path):
    """Issue/reissue a pending private grant; return code only once to the admin."""
    email = str(email or "").strip().lower()
    if (len(email) > 254 or email.count("@") != 1 or email.startswith("@")
            or email.endswith("@") or any(c.isspace() for c in email)):
        raise ValueError("Adresse courriel invalide.")
    code = secrets.token_urlsafe(24)
    with closing(SQLiteRepository(database_path)._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _require_admin(db, actor_id)
        existing = db.execute("SELECT user_id FROM professional_pilot_grants WHERE email=?", (email,)).fetchone()
        if existing and existing["user_id"] is not None:
            raise ValueError("Cette invitation est déjà associée à un compte.")
        if not existing and db.execute("SELECT COUNT(*) FROM professional_pilot_grants").fetchone()[0] >= PILOT_LIMIT:
            raise ValueError("Les cinq invitations pilotes sont déjà attribuées.")
        db.execute(
            "INSERT INTO professional_pilot_grants(email,code_hash,granted_by,granted_at) VALUES(?,?,?,?) "
            "ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash, granted_by=excluded.granted_by, granted_at=excluded.granted_at",
            (email, _hash(code), actor_id, int(time.time())),
        )
        db.execute("INSERT INTO admin_audit_log(actor_id,action) VALUES(?,?)", (actor_id, "professional_pilot_invitation_issued"))
    return code


def revoke_pending(actor_id, email, database_path):
    """Remove a pending invitation, never an already redeemed subscription right."""
    with closing(SQLiteRepository(database_path)._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _require_admin(db, actor_id)
        changed = db.execute("DELETE FROM professional_pilot_grants WHERE email=? AND user_id IS NULL",
                             (str(email or "").strip().lower(),)).rowcount
        if changed:
            db.execute("INSERT INTO admin_audit_log(actor_id,action) VALUES(?,?)", (actor_id, "professional_pilot_invitation_revoked"))
    return bool(changed)


def admin_summary(actor_id, database_path):
    with closing(SQLiteRepository(database_path)._connect()) as db:
        _require_admin(db, actor_id)
        return {"pending": db.execute("SELECT COUNT(*) FROM professional_pilot_grants WHERE user_id IS NULL").fetchone()[0],
                "redeemed": db.execute("SELECT COUNT(*) FROM professional_pilot_grants WHERE user_id IS NOT NULL").fetchone()[0]}


def eligible_in_connection(connection, user_id):
    return bool(connection.execute(
        "SELECT 1 FROM professional_pilot_grants g JOIN users u ON u.id=g.user_id "
        "WHERE g.user_id=? AND g.redeemed_at IS NOT NULL AND g.email=u.email COLLATE NOCASE",
        (user_id,),
    ).fetchone())


def eligible(user_id, database_path):
    with closing(SQLiteRepository(database_path)._connect()) as db:
        return eligible_in_connection(db, user_id)


def redeem_invitation(user_id, code, database_path):
    """Atomically bind the exact-email recipient's token to their own account."""
    code = str(code or "").strip()
    if not code or len(code) > 100:
        return False
    with closing(SQLiteRepository(database_path)._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        user = db.execute("SELECT email,role FROM users WHERE id=?", (user_id,)).fetchone()
        if not user or user["role"] == "admin":
            return False
        if eligible_in_connection(db, user_id):
            return True
        return db.execute(
            "UPDATE professional_pilot_grants SET user_id=?,redeemed_at=?,code_hash=NULL "
            "WHERE email=? COLLATE NOCASE AND code_hash=? AND user_id IS NULL",
            (user_id, int(time.time()), user["email"], _hash(code)),
        ).rowcount == 1
