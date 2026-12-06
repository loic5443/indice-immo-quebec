import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import Mock

from scripts.recovery_delivery_diagnostics import check_recovery_delivery


ENV = {"IMMORADAR_AUTH_EMAIL_ENABLED": "1", "IMMORADAR_PUBLIC_URL": "https://example.test",
       "BREVO_API_KEY": "private-test-key", "BREVO_SENDER_EMAIL": "sender@example.test"}


class RecoveryDeliveryDiagnosticsTests(unittest.TestCase):
    def test_missing_configuration_never_uses_network(self):
        opener = Mock()
        self.assertEqual(check_recovery_delivery({}, opener=opener), {"status": "not_configured"})
        opener.assert_not_called()

    def test_authentication_failure_is_redacted(self):
        opener = Mock(side_effect=HTTPError("https://api.brevo.com/v3/account", 401, "private-test-key", {}, None))
        result = check_recovery_delivery(ENV, opener=opener)
        self.assertEqual(result, {"status": "credentials_rejected", "http_status": 401})
        self.assertNotIn("private-test-key", json.dumps(result))

    def test_reports_sender_and_relay_without_account_details(self):
        opener = Mock(side_effect=[io.BytesIO(json.dumps({"relay": {"enabled": True}, "email": "private@example.test"}).encode()),
                                   io.BytesIO(json.dumps({"senders": [{"email": "sender@example.test", "active": True}]}).encode())])
        result = check_recovery_delivery(ENV, opener=opener)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["sender_active"])
        self.assertTrue(result["relay_enabled"])
        self.assertNotIn("@", json.dumps(result))
