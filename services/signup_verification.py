"""Email ownership before account creation; one-time codes bound to a browser challenge."""
import hashlib
import hmac
import os
import secrets
import time
from contextlib import closing
from providers.brevo_email import send_email
from repositories.sqlite_repository import SQLiteRepository
from services.auth_attempt_service import identity_hash, claim_attempt
from services.password_recovery_service import recovery_ready

REQUEST_MESSAGE = ("Si cette adresse peut être inscrite, un code vous sera envoyé. "
                   "Vérifiez aussi vos indésirables. Si vous avez déjà un compte, connectez-vous ou utilisez la récupération.")
INVALID_MESSAGE = "Code invalide, expiré ou déjà utilisé. Demandez un nouveau code."
EXPIRES_SECONDS = 600


def required(environment=None):
    env = os.environ if environment is None else environment
    # Hosted production cannot accidentally disable this when mail is unavailable.
    return env.get("RENDER") == "true" or env.get("CENLIO_SIGNUP_VERIFICATION") == "1"


def _challenge_hash(challenge):
    return hashlib.sha256(challenge.encode()).hexdigest()


def _code_hash(challenge, code):
    return hmac.new(challenge.encode(), code.encode(), hashlib.sha256).hexdigest()


def request_code(email, database_path, environment=None, sender=None, now=None):
    from services.auth_service import MAX_EMAIL_LENGTH
    env = os.environ if environment is None else environment
    email = str(email).strip().lower()
    if (len(email) > MAX_EMAIL_LENGTH or email.count("@") != 1 or email.startswith("@")
            or email.endswith("@") or any(c.isspace() or ord(c) < 32 for c in email)):
        return False, "Saisissez une adresse courriel valide.", None
    if not recovery_ready(env):
        return False, "La vérification par courriel est momentanément indisponible.", None
    now = int(time.time() if now is None else now)
    if not claim_attempt(email, "signup", database_path, now):
        return False, "Trop de demandes. Réessayez plus tard.", None
    challenge = secrets.token_urlsafe(32)
    code = str(secrets.randbelow(100_000_000)).zfill(8)
    hashed = _challenge_hash(challenge)
    with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
        connection.execute("DELETE FROM signup_challenges WHERE expires_at <= ?", (now,))
        settings = connection.execute("SELECT registrations_open FROM beta_settings WHERE id=1").fetchone()
        if not settings or not settings[0]:
            return False, "Inscriptions momentanément fermées.", None
        if connection.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            return True, REQUEST_MESSAGE, challenge
        connection.execute(
            "INSERT INTO signup_challenges(challenge_hash,identity_hash,code_hash,expires_at) VALUES(?,?,?,?)",
            (hashed, identity_hash(email), _code_hash(challenge, code), now + EXPIRES_SECONDS))
    try:
        transport = send_email if sender is None else sender
        transport(email, "Votre code de vérification Cenlio",
                  f"<p>Votre code d’inscription Cenlio : <strong>{code}</strong>.</p>"
                  "<p>Saisissez-le uniquement sur l’écran où vous avez demandé ce code. "
                  "Il expire dans 10 minutes. Si vous n’êtes pas à l’origine de cette demande, ignorez ce courriel.</p>",
                  environment={**env, "IMMORADAR_ALERT_DELIVERY_ENABLED": "true"})
    except Exception:
        # Neutral response; never log or retain undelivered codes.
        with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
            connection.execute("DELETE FROM signup_challenges WHERE challenge_hash=?", (hashed,))
    return True, REQUEST_MESSAGE, challenge


def consume_in_connection(connection, email, challenge, code, now=None):
    """Must run inside the account-creation transaction. Failed guesses are committed by caller."""
    if (not isinstance(challenge, str) or len(challenge) != 43 or not isinstance(code, str)
            or len(code) != 8 or not code.isascii() or not code.isdigit()):
        return False
    now = int(time.time() if now is None else now)
    hashed = _challenge_hash(challenge)
    row = connection.execute(
        "SELECT identity_hash,code_hash,expires_at,attempts FROM signup_challenges WHERE challenge_hash=?",
        (hashed,)).fetchone()
    if not row or row["expires_at"] <= now or row["attempts"] >= 5 or row["identity_hash"] != identity_hash(email):
        return False
    if not hmac.compare_digest(row["code_hash"], _code_hash(challenge, code)):
        connection.execute("UPDATE signup_challenges SET attempts=attempts+1 WHERE challenge_hash=?", (hashed,))
        return False
    connection.execute("DELETE FROM signup_challenges WHERE identity_hash=?", (row["identity_hash"],))
    return True
