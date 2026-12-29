import errno
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from data.database import create_user, initialize_database
from migrations import runner
from migrations.runner import MIGRATIONS_DIRECTORY, applied_migrations
from scripts import render_server
from services.backup_service import BackupError, backup_database, backup_failure_code, verify_backup
from services.deployment_backup import prepare_migration_backup
from services.operations_service import run_operations


class DeploymentBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "application.sqlite"
        self.directory = self.root / "migrations"
        self.directory.mkdir()
        for path in MIGRATIONS_DIRECTORY.glob("*.sql"):
            shutil.copyfile(path, self.directory / path.name)
        (self.directory / "9999_future.sql").write_text("CREATE TABLE future_table(id INTEGER);")


    def _deployed_0042_fixture(self):
        old = self.root / "deployed_migrations"
        old.mkdir()
        for path in MIGRATIONS_DIRECTORY.glob("*.sql"):
            if path.name < "0043":
                shutil.copyfile(path, old / path.name)
        with patch.object(runner, "MIGRATIONS_DIRECTORY", old):
            self.assertEqual(initialize_database(self.source)[-1], "0042")
        self.assertTrue(create_user("Fictional", "backup-test@example.test",
                                    "fictional-test-password", self.source)[0])

    def test_actual_0043_upgrade_is_preceded_by_verified_0042_backup(self):
        self._deployed_0042_fixture()
        before = self.source.read_bytes()
        outcome = prepare_migration_backup(self.source)
        self.assertEqual(outcome, {"status": "verified", "schema_version": "0042",
                                   "pending_migrations": 2})
        self.assertEqual(self.source.read_bytes(), before)
        copy = next((self.root / "backups").glob("pre-migration-*.sqlite"))
        self.assertEqual(verify_backup(copy)["schema_version"], "0042")
        self.assertEqual(initialize_database(self.source), ["0043", "0044"])
        self.assertEqual(initialize_database(self.source), [])
        with closing(sqlite3.connect(self.source)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM professional_pilot_grants").fetchone()[0], 0)
        with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='professional_pilot_grants'").fetchone())

    def test_actual_0043_pending_backup_failure_blocks_without_schema_or_data_changes(self):
        self._deployed_0042_fixture()
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id))")
            db.execute("INSERT INTO fixture VALUES(1, 1000000)")
        before = self.source.read_bytes()
        with self.assertRaises(BackupError) as caught:
            prepare_migration_backup(self.source)
        self.assertEqual(backup_failure_code(caught.exception), "foreign_keys_failed")
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(applied_migrations(self.source)[-1], "0042")
        with closing(sqlite3.connect(self.source.as_uri() + "?mode=ro", uri=True)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='professional_pilot_grants'").fetchone())
        self.assertFalse(list((self.root / "backups").glob("*.sqlite")))

    def test_fresh_install_does_not_create_backup_or_source(self):
        self.assertEqual(prepare_migration_backup(self.source, migration_directory=self.directory),
                         {"status": "new_database"})
        self.assertFalse(self.source.exists())
        self.assertFalse((self.root / "backups").exists())

    def test_no_pending_migrations_does_not_make_copies(self):
        initialize_database(self.source)
        self.assertEqual(prepare_migration_backup(self.source), {"status": "no_pending_migrations"})
        self.assertFalse((self.root / "backups").exists())

    def test_existing_database_is_verified_before_any_schema_changes(self):
        initialize_database(self.source)
        before = self.source.read_bytes()
        expected_version = applied_migrations(self.source)[-1]
        outcome = prepare_migration_backup(self.source, migration_directory=self.directory)
        self.assertEqual(outcome, {"status": "verified", "schema_version": expected_version,
                                   "pending_migrations": 1})
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(applied_migrations(self.source)[-1], expected_version)
        files = list((self.root / "backups").glob("pre-migration-*.sqlite"))
        self.assertEqual(len(files), 1)
        self.assertEqual(verify_backup(files[0])["schema_version"], expected_version)
        self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)

    def test_foreign_key_violation_refuses_migration_without_deleting_any_rows(self):
        initialize_database(self.source)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id))")
            db.execute("INSERT INTO fixture VALUES(1, 1000000)")
        before = self.source.read_bytes()
        with self.assertRaises(BackupError) as caught:
            prepare_migration_backup(self.source, migration_directory=self.directory)
        self.assertEqual(backup_failure_code(caught.exception), "foreign_keys_failed")
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(list((self.root / "backups").glob("*.sqlite")))
        self.assertFalse(list((self.root / "backups").glob(".immoradar-backup-*")))

    def test_existing_unrecognized_database_is_not_treated_as_new_install(self):
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("CREATE TABLE unrelated(id INTEGER)")
        before = self.source.read_bytes()
        with self.assertRaises(BackupError) as caught:
            prepare_migration_backup(self.source, migration_directory=self.directory)
        self.assertEqual(backup_failure_code(caught.exception), "schema_unrecognized")
        self.assertEqual(self.source.read_bytes(), before)


    def test_corrupt_database_is_refused_without_rewriting_source(self):
        self.source.write_bytes(b"not-a-sqlite-database")
        before = self.source.read_bytes()
        with self.assertRaises(sqlite3.Error) as caught:
            prepare_migration_backup(self.source, migration_directory=self.directory)
        self.assertEqual(backup_failure_code(caught.exception), "sqlite_corrupt")
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse((self.root / "backups").exists())

    def test_backup_symlink_outside_private_disk_is_refused(self):
        initialize_database(self.source)
        before = self.source.read_bytes()
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / "backups").symlink_to(Path(outside), target_is_directory=True)
            except OSError:
                self.skipTest("symlink creation unavailable")
            with self.assertRaises(BackupError) as caught:
                prepare_migration_backup(self.source, migration_directory=self.directory)
            self.assertEqual(backup_failure_code(caught.exception), "destination_conflict")
            self.assertEqual(list(Path(outside).iterdir()), [])
            self.assertEqual(self.source.read_bytes(), before)

    def test_publish_failure_does_not_leave_partial_backup(self):
        initialize_database(self.source)
        target = self.root / "copy.sqlite"
        before = self.source.read_bytes()
        with patch("services.backup_service.os.link", side_effect=PermissionError(errno.EPERM, "private path")):
            with self.assertRaises(BackupError) as caught:
                backup_database(self.source, target)
        self.assertEqual(backup_failure_code(caught.exception), "publish_permission")
        self.assertFalse(target.exists())
        self.assertFalse(list(self.root.glob(".immoradar-backup-*")))
        self.assertEqual(self.source.read_bytes(), before)

    def test_periodic_report_exposes_fixed_reason_not_private_exception_text(self):
        initialize_database(self.source)
        with patch("services.operations_service.backup_database",
                   side_effect=OSError(errno.ENOSPC, "private path or name")):
            result = run_operations(self.source, self.root / "backup",
                                    environment={"IMMORADAR_BACKUPS_ENABLED": "1"})
        self.assertEqual(result, {"backup": "failed", "alerts": "disabled",
                                  "backup_failure_code": "storage_full",
                                  "backup_archive": {"archived": 0, "skipped": 0},
                                  "backup_storage": "ok"})
        self.assertNotIn("private", str(result))

    def test_render_startup_never_calls_migrations_when_backup_fails(self):
        config = {"RENDER": "true", "IMMORADAR_DATABASE_PATH": str(self.source)}
        with patch.dict(os.environ, {}, clear=True), patch(
            "scripts.render_server.runtime_environment", return_value=config), patch(
            "scripts.render_server.prepare_directory_and_drop_privileges"), patch(
            "services.deployment_backup.prepare_migration_backup",
            side_effect=BackupError("a private path", code="foreign_keys_failed")), patch(
            "data.database.initialize_database") as initialize, patch(
            "scripts.render_server.supervise") as supervise, patch("builtins.print") as output:
            result = render_server.main()
        self.assertEqual(result, 1)
        initialize.assert_not_called()
        supervise.assert_not_called()
        self.assertNotIn("private path", str(output.call_args))
        self.assertIn("foreign_keys_failed", str(output.call_args))
