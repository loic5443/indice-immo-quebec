import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from data.database import initialize_database
from scripts.usage_report import usage_report


class UsageReportTests(unittest.TestCase):
    def test_distinct_opt_in_sessions_and_periods_without_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.execute("CREATE TABLE usage_sessions(day TEXT,session TEXT,event TEXT)")
                connection.executemany("INSERT INTO usage_sessions VALUES(?,?,?)", [
                    ("2026-12-06", "private-session", "visit"),
                    ("2026-12-05", "private-session", "visit"),
                    ("2026-12-01", "other-private-session", "visit"),
                    ("2026-11-01", "old-session", "visit")])
            result = usage_report(db, datetime(2026,12,6,tzinfo=timezone.utc))
            self.assertEqual(result["sessions"]["7_days"]["visit"], 2)
            self.assertEqual(result["sessions"]["30_days"]["visit"], 2)
            self.assertEqual(result["sessions"]["90_days"]["visit"], 3)
            self.assertNotIn("private-session", json.dumps(result))

    def test_unmeasured_database_does_not_invent_visitors(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            result = usage_report(db)
            self.assertEqual(result["sessions"]["7_days"], {})
            self.assertEqual(result["saved_analyses"], 0)
