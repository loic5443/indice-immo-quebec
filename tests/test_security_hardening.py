"""Independent-audit regression cases; fictional accounts and mocked mail only."""
import csv
from contextlib import closing
import io
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.auth_attempt_service import claim_attempt
from services.auth_service import authenticate_user
from services.beta_service import register_beta_user, create_invitation, revoke_invitation
from services.comparable_csv import MAX_CSV_ROWS, CSV_COLUMNS, validate_csv_rows
from services.signup_verification import request_code, REQUEST_MESSAGE
from services.password_recovery_service import redeem_recovery

ENV = {"IMMORADAR_AUTH_EMAIL_ENABLED":"1", "IMMORADAR_PUBLIC_URL":"https://example.test",
       "BREVO_API_KEY":"fictional", "BREVO_SENDER_EMAIL":"test@example.test"}


class SecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name)/"security.sqlite"
        initialize_database(self.db)
        self.sender = Mock()

    def issue(self, email="new@example.test"):
        ok, msg, challenge = request_code(email, self.db, ENV, self.sender)
        self.assertTrue(ok)
        self.assertEqual(msg, REQUEST_MESSAGE)
        code = re.search(r"<strong>([0-9]{8})</strong>", self.sender.call_args.args[2]).group(1)
        return challenge, code

    def create(self, email, challenge, code):
        with patch.dict(os.environ, {"CENLIO_SIGNUP_VERIFICATION":"1"}):
            return register_beta_user("Fictional", email, "synthetic-password-123", self.db,
                                      verification_challenge=challenge, verification_code=code)

    def test_nonverified_signup_is_blocked_and_verified_signup_works(self):
        self.assertFalse(self.create("new@example.test", None, None)[0])
        self.assertIsNone(SQLiteRepository(self.db).get_user_by_email("new@example.test"))
        challenge, code = self.issue()
        self.assertFalse(self.create("someone-else@example.test", challenge, code)[0])
        self.assertTrue(self.create("new@example.test", challenge, code)[0])
        self.assertIsNotNone(authenticate_user("new@example.test","synthetic-password-123",self.db))
        self.assertFalse(self.create("new@example.test", challenge, code)[0])
        with closing(SQLiteRepository(self.db)._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM signup_challenges").fetchone()[0], 0)

    def test_wrong_guesses_are_durable_and_secrets_are_hashed(self):
        challenge, code = self.issue()
        wrong = "00000000" if code != "00000000" else "11111111"
        with closing(SQLiteRepository(self.db)._connect()) as c:
            row=c.execute("SELECT * FROM signup_challenges").fetchone()
            self.assertNotIn(challenge, tuple(row))
            self.assertNotIn(code, tuple(row))
            self.assertNotIn("new@example.test", tuple(row))
        for _ in range(5):
            self.assertFalse(self.create("new@example.test", challenge, wrong)[0])
        self.assertFalse(self.create("new@example.test", challenge, code)[0])
        self.assertIsNone(SQLiteRepository(self.db).get_user_by_email("new@example.test"))

    def test_existing_addresses_do_not_get_signup_codes(self):
        self.assertTrue(create_user("Existing", "existing@example.test", "synthetic-password", self.db)[0])
        ok, message, _ = request_code("existing@example.test", self.db, ENV, self.sender)
        self.assertTrue(ok)
        self.assertEqual(message, REQUEST_MESSAGE)
        self.sender.assert_not_called()

    def test_signup_delivery_failure_does_not_create_account_or_valid_code(self):
        self.sender.side_effect=RuntimeError("not available")
        ok, msg, _ = request_code("new@example.test",self.db,ENV,self.sender)
        self.assertTrue(ok)
        self.assertEqual(msg, REQUEST_MESSAGE)
        with closing(SQLiteRepository(self.db)._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM signup_challenges").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT count(*) FROM users").fetchone()[0],0)

    def test_production_requires_verification_even_when_mail_not_configured(self):
        with patch.dict(os.environ, {"RENDER":"true", "IMMORADAR_AUTH_EMAIL_ENABLED":"0"}):
            self.assertFalse(register_beta_user("Fictional","new@example.test","password-synthetic",self.db)[0])

    def test_invitation_mutations_require_admin_at_service_boundary(self):
        self.assertTrue(create_user("Fictional","ordinary@example.test","synthetic-password",self.db)[0])
        with self.assertRaises(PermissionError): create_invitation(1,self.db)
        with self.assertRaises(PermissionError): revoke_invitation(1,1,self.db)

    def test_shared_throttle_covers_different_identities(self):
        for i in range(20):
            self.assertTrue(claim_attempt(f"fake{i}@example.test","signup",self.db,now=1000))
        self.assertFalse(claim_attempt("extra@example.test","signup",self.db,now=1000))
        self.assertTrue(claim_attempt("extra@example.test","signup",self.db,now=1900))

    def test_invalid_recovery_token_is_rejected_before_password_hashing(self):
        with patch("services.password_recovery_service._hash_password") as expensive:
            self.assertFalse(redeem_recovery("S"*43, "synthetic-password", "synthetic-password", self.db)[0])
            expensive.assert_not_called()

    def test_csv_input_is_bounded(self):
        o=io.StringIO(); writer=csv.DictWriter(o, fieldnames=CSV_COLUMNS); writer.writeheader()
        row=dict.fromkeys(CSV_COLUMNS,"")
        row.update(property_type="house",sale_date="2026-09-10",sale_price="300000",living_area="100",
                   declared_closed_sale="true",usage_right_confirmed="true")
        for i in range(MAX_CSV_ROWS+1):
            writer.writerow(row | {"address":f"Fiction {i}"})
        valid, errors=validate_csv_rows(o.getvalue(),True,True)
        self.assertEqual(valid,[])
        self.assertIn("500",errors[0]["error"])
        self.assertEqual(validate_csv_rows("x"*1048577,True,True)[0],[])

    def test_csp_allows_only_pinned_inline_scripts_and_self(self):
        from base64 import b64encode
        from hashlib import sha256
        from html.parser import HTMLParser
        from fastapi.testclient import TestClient
        from importlib.util import find_spec
        from services.deployment_api import app

        class InlineScripts(HTMLParser):
            def __init__(self):
                super().__init__()
                self.current = None
                self.bodies = []
            def handle_starttag(self, tag, attrs):
                if tag == "script" and not dict(attrs).get("src") and dict(attrs).get("type") != "application/ld+json":
                    self.current = []
            def handle_data(self, data):
                if self.current is not None:
                    self.current.append(data)
            def handle_endtag(self, tag):
                if tag == "script" and self.current is not None:
                    self.bodies.append("".join(self.current))
                    self.current = None
        parser=InlineScripts()
        client=TestClient(app)
        for uri in ("/conditions","/confidentialite","/createurs","/professionnels","/dossiers-ia-entrepreneurs-quebec",
                    "/valeur-propriete-quebec","/exemples","/exemples/valeur","/budget-achat-maison-quebec","/comparer-offres-hypothecaires-quebec"):
            response=client.get(uri); self.assertEqual(response.status_code,200); parser.feed(response.text)
        index=Path(find_spec("streamlit").origin).parent/"static"/"index.html"
        parser.feed(index.read_text())
        self.assertTrue(parser.bodies)
        for filename in ("deployment/RenderCaddyfile","deployment/Caddyfile"):
            config=Path(filename).read_text()
            self.assertIn("script-src 'self'",config)
            self.assertNotIn("'unsafe-inline'",config)
            self.assertNotIn("'unsafe-eval'",config)
            for body in parser.bodies:
                digest=b64encode(sha256(body.encode()).digest()).decode()
                self.assertIn("'sha256-"+digest+"'",config)
