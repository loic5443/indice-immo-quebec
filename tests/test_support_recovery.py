import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock

from data.database import create_user, initialize_database
from scripts.support_recovery import run_support_recovery


class SupportRecoveryTests(unittest.TestCase):
    def test_job_sends_once_and_never_exposes_private_data(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "test.sqlite"
            initialize_database(db)
            create_user("Client", "client@example.test", "old-long-password", db)
            env = {"CENLIO_SUPPORT_RECOVERY_EMAIL": "client@example.test", "CENLIO_SUPPORT_RECOVERY_JOB": "test-job-001"}
            requester = Mock(return_value=(True, "generic"))
            opener = Mock(return_value=io.BytesIO(b'{"events":[{"date":"today","event":"delivered","email":"private@example.test","content":"secret"}]}'))
            output = io.StringIO()
            with redirect_stdout(output):
                run_support_recovery(env, db, requester=requester, opener=opener)
                run_support_recovery(env, db, requester=requester, opener=opener)
            requester.assert_called_once_with("client@example.test", db, environment=env)
            self.assertIn("delivered", output.getvalue())
            self.assertNotIn("@", output.getvalue())
            self.assertNotIn("secret", output.getvalue())

    def test_no_job_never_touches_database_or_network(self):
        requester, opener = Mock(), Mock()
        run_support_recovery({}, "does-not-exist.sqlite", requester=requester, opener=opener)
        requester.assert_not_called()
        opener.assert_not_called()
