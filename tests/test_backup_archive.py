import gzip
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data.database import initialize_database
from services.backup_archive import archive_older_backups, backup_storage_warning
from services.backup_service import backup_database
from services.operations_service import run_operations


class BackupArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.live = self.root / "live.sqlite"
        initialize_database(self.live)
        self.backups = self.root / "backups"
        self.backups.mkdir()
        self.raw = []
        for day in range(1, 9):
            path = self.backups / f"immoradar-202612{day:02}T000000Z-abcdef01.sqlite"
            backup_database(self.live, path)
            self.raw.append(path)

    def test_verified_gzip_bytes_preserved_seven_newest_raw(self):
        old = self.raw[0]
        data = old.read_bytes()
        result = archive_older_backups(self.backups, self.live)
        self.assertEqual(result, {"archived": 1, "skipped": 0})
        self.assertFalse(old.exists())
        target = old.with_name(old.name + ".gz")
        self.assertEqual(gzip.decompress(target.read_bytes()), data)
        self.assertEqual(hashlib.sha256(gzip.decompress(target.read_bytes())).digest(), hashlib.sha256(data).digest())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertTrue(all(x.exists() for x in self.raw[1:]))
        self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)

    def test_unrecognized_symlink_and_existing_incomplete_archive_untouched(self):
        unknown = self.backups / "predeploy-private.sqlite"
        shutil.copyfile(self.live, unknown)
        symlink = self.backups / "immoradar-20261101T000000Z-abcdef01.sqlite"
        symlink.symlink_to(self.live)
        target = self.raw[0].with_name(self.raw[0].name + ".gz")
        target.write_bytes(b"incomplete")
        before = self.raw[0].read_bytes()
        self.assertEqual(archive_older_backups(self.backups, self.live), {"archived": 0, "skipped": 1})
        self.assertEqual(self.raw[0].read_bytes(), before)
        self.assertEqual(target.read_bytes(), b"incomplete")
        self.assertTrue(unknown.exists())
        self.assertTrue(symlink.is_symlink())

    def test_failed_exclusive_publish_retains_source_and_cleans_partial(self):
        before = self.raw[0].read_bytes()
        with patch("services.backup_archive.os.link", side_effect=OSError("private path")):
            self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertEqual(self.raw[0].read_bytes(), before)
        self.assertFalse(list(self.backups.glob("*.gz")))
        self.assertFalse(list(self.backups.glob(".cenlio-archive-*")))

    def test_failed_durability_keeps_both_copies(self):
        before = self.raw[0].read_bytes()
        with patch("services.backup_archive._sync_directory", side_effect=OSError("private path")):
            self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertEqual(self.raw[0].read_bytes(), before)
        self.assertEqual(gzip.decompress(self.raw[0].with_name(self.raw[0].name + ".gz").read_bytes()), before)

    def test_incomplete_gzip_verification_keeps_original(self):
        before = self.raw[0].read_bytes()
        with patch("services.backup_archive.gzip.open", side_effect=EOFError("truncated")):
            self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertEqual(self.raw[0].read_bytes(), before)
        self.assertFalse(list(self.backups.glob("*.gz")))
        self.assertFalse(list(self.backups.glob(".cenlio-archive-*")))

    def test_changed_source_retained(self):
        original_copy = shutil.copyfileobj
        def change(src, dst, size):
            original_copy(src, dst, size)
            with self.raw[0].open("ab") as stream:
                stream.write(b"changed")
        with patch("services.backup_archive.shutil.copyfileobj", side_effect=change):
            self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertTrue(self.raw[0].read_bytes().endswith(b"changed"))
        self.assertFalse(list(self.backups.glob("*.gz")))

    def test_corrupt_or_sidecar_backup_not_archived(self):
        self.raw[0].write_bytes(b"not-sqlite")
        self.assertEqual(archive_older_backups(self.backups, self.live)["skipped"], 1)
        self.assertEqual(self.raw[0].read_bytes(), b"not-sqlite")
        self.raw[0].unlink()
        backup_database(self.live, self.raw[0])
        Path(str(self.raw[0]) + "-wal").write_bytes(b"sidecar")
        self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertTrue(self.raw[0].exists())

    def test_low_space_warning_and_no_loss(self):
        with patch("services.backup_archive.shutil.disk_usage", return_value=shutil._ntuple_diskusage(100, 99, 1)):
            self.assertEqual(backup_storage_warning(self.live, self.backups), "low_space")
            self.assertEqual(archive_older_backups(self.backups, self.live)["archived"], 0)
        self.assertTrue(all(x.exists() for x in self.raw))

    def test_operations_does_not_attempt_copy_when_storage_low(self):
        with patch("services.backup_archive.shutil.disk_usage", return_value=shutil._ntuple_diskusage(100, 99, 1)), patch("services.operations_service.backup_database") as copy:
            result = run_operations(self.live, self.backups, environment={"IMMORADAR_BACKUPS_ENABLED":"1"}, now=1798416000)
        self.assertEqual(result["backup"], "failed")
        self.assertEqual(result["backup_failure_code"], "storage_full")
        self.assertEqual(result["backup_storage"], "low_space")
        copy.assert_not_called()
        self.assertTrue(all(x.exists() for x in self.raw))

    def test_operations_creates_new_backup_and_archives_older(self):
        result = run_operations(self.live, self.backups, environment={"IMMORADAR_BACKUPS_ENABLED":"1"}, now=1798416000)
        self.assertEqual(result["backup"], "verified")
        self.assertEqual(result["backup_archive"]["archived"], 2)
        self.assertEqual(len(list(self.backups.glob("*.sqlite"))), 7)
        self.assertEqual(len(list(self.backups.glob("*.gz"))), 2)
