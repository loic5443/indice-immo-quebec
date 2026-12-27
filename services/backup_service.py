"""Consistent SQLite backups written privately, without copying live DB files."""
import errno
import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


class BackupError(ValueError):
    def __init__(self, message, *, code="unknown"):
        super().__init__(message)
        self.code = code


_BACKUP_CODES = {
    "source_missing", "destination_conflict", "integrity_failed",
    "foreign_keys_failed", "schema_unrecognized", "schema_changed",
    "publish_permission", "publish_storage_full", "publish_unsupported",
    "publish_destination_conflict", "publish_io", "publish_unknown",
    "publish_cross_device", "publish_open_failed", "publish_busy",
    "publish_sqlite_corrupt", "publish_sqlite_error", "publish_read_only",
}
_OS_CODES = {
    getattr(errno, name): code
    for name, code in {
        "EACCES": "permission", "EPERM": "permission", "EROFS": "read_only",
        "ENOSPC": "storage_full", "EDQUOT": "storage_full",
        "EEXIST": "destination_conflict", "ENOENT": "open_failed",
        "ENOTDIR": "open_failed", "ENOTSUP": "unsupported", "EOPNOTSUPP": "unsupported",
        "EXDEV": "cross_device", "EIO": "io",
    }.items()
    if hasattr(errno, name)
}
_SQLITE_CODES = {
    sqlite3.SQLITE_CANTOPEN: "open_failed",
    sqlite3.SQLITE_FULL: "storage_full",
    sqlite3.SQLITE_BUSY: "busy", sqlite3.SQLITE_LOCKED: "busy",
    sqlite3.SQLITE_READONLY: "read_only", sqlite3.SQLITE_PERM: "permission",
    sqlite3.SQLITE_IOERR: "io", sqlite3.SQLITE_CORRUPT: "sqlite_corrupt",
    sqlite3.SQLITE_NOTADB: "sqlite_corrupt",
}


def backup_failure_code(error):
    """Return one fixed diagnostic category, never exception text, paths, or rows."""
    if isinstance(error, BackupError):
        return error.code if isinstance(error.code, str) and error.code in _BACKUP_CODES else "unknown"
    if isinstance(error, sqlite3.Error):
        raw = getattr(error, "sqlite_errorcode", None)
        return _SQLITE_CODES.get(raw & 0xFF, "sqlite_error") if isinstance(raw, int) else "sqlite_error"
    if isinstance(error, OSError):
        return _OS_CODES.get(error.errno, "unknown")
    return "unknown"


def verify_backup(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise BackupError("La sauvegarde est introuvable.", code="source_missing")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("La sauvegarde SQLite est invalide.", code="integrity_failed")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise BackupError("La sauvegarde contient une référence invalide.", code="foreign_keys_failed")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"schema_migrations", "users", "analyses"}.issubset(tables):
            raise BackupError("Ce fichier n’est pas une base Cenlio reconnue.", code="schema_unrecognized")
        version = connection.execute("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1").fetchone()
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"integrity": "ok", "schema_version": version[0] if version else None, "sha256": digest.hexdigest()}


def backup_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file():
        raise BackupError("La source doit exister.", code="source_missing")
    if source == destination or destination.exists():
        raise BackupError("La destination doit être un nouveau fichier.", code="destination_conflict")
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".immoradar-backup-", dir=destination.parent)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader, closing(sqlite3.connect(temporary)) as writer:
            reader.backup(writer)
        metadata = verify_backup(temporary)
        os.chmod(temporary, 0o600)
        # Exclusive destination creation avoids replacing an existing backup.
        try:
            os.link(temporary, destination)
        except OSError as error:
            raise BackupError("Impossible de publier la sauvegarde vérifiée.",
                              code="publish_" + backup_failure_code(error)) from None
        return metadata
    finally:
        temporary.unlink(missing_ok=True)
