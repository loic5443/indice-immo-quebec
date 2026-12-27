"""Lossless, exclusive archival of older verified scheduled SQLite backups."""
import gzip
import hashlib
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from services.backup_service import verify_backup

_RAW_NAME = re.compile(r"immoradar-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}\.sqlite\Z")
_KEEP_RAW = 7
_MIN_FREE = 64 * 1024 * 1024
_CHUNK = 1024 * 1024


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("unsafe backup type")
    return info


def _same(path, before):
    return _identity(_regular(path)) == _identity(before)


def _digest(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(_CHUNK), b""):
        result.update(chunk)
    return result.hexdigest()


def _sync_directory(path):
    # On Render (Linux), make the directory entry durable before removing
    # the original. On unsupported filesystems fail closed, keeping the raw.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _archive_one(source, active_database):
    before = _regular(source)
    if active_database is not None and source.samefile(active_database):
        return False
    if any(Path(str(source) + suffix).exists() or Path(str(source) + suffix).is_symlink()
           for suffix in ("-wal", "-shm", "-journal")):
        return False
    target = source.with_name(source.name + ".gz")
    if target.exists() or target.is_symlink():
        return False
    # Avoid risking a full disk even if the backup is incompressible.
    if shutil.disk_usage(source.parent).free < before.st_size + _MIN_FREE:
        return False
    metadata = verify_backup(source)
    if not metadata.get("schema_version") or not _same(source, before):
        return False
    fd, name = tempfile.mkstemp(prefix=".cenlio-archive-", suffix=".partial", dir=source.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            source_fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(source_fd, "rb") as original:
                if _identity(os.fstat(original.fileno())) != _identity(before):
                    return False
                with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as zipped:
                    shutil.copyfileobj(original, zipped, _CHUNK)
            output.flush()
            os.fsync(output.fileno())
        if temporary.stat().st_size >= before.st_size:
            return False
        with gzip.open(temporary, "rb") as zipped:
            if _digest(zipped) != metadata["sha256"]:
                return False
        if not _same(source, before):
            return False
        os.link(temporary, target)  # Exclusive: never overwrite an archive.
        _sync_directory(source.parent)
        # Reverify the actual published bytes and raw identity immediately
        # before unlink. Any failure leaves the raw backup in place.
        if target.is_symlink() or not target.samefile(temporary):
            return False
        with gzip.open(target, "rb") as zipped:
            if _digest(zipped) != metadata["sha256"]:
                return False
        source_fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(source_fd, "rb") as original:
            if _identity(os.fstat(original.fileno())) != _identity(before) or _digest(original) != metadata["sha256"]:
                return False
        if not _same(source, before):
            return False
        source.unlink()
        _sync_directory(source.parent)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def archive_older_backups(directory, active_database=None):
    """Keep the newest seven scheduled raw files; never expire gzip archives."""
    directory = Path(directory)
    result = {"archived": 0, "skipped": 0}
    if not directory.exists() or directory.is_symlink() or not directory.is_dir():
        return result
    # Do not consider unrecognized names, arbitrary SQLite files or archives.
    raw = sorted((path for path in directory.iterdir()
                  if _RAW_NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()),
                 key=lambda path: path.name, reverse=True)
    for source in raw[_KEEP_RAW:]:
        try:
            archived = _archive_one(source, active_database)
        except Exception:
            archived = False  # No raw deletion before verified durable publish.
        result["archived" if archived else "skipped"] += 1
    return result


def backup_storage_warning(database_path, directory):
    try:
        database = Path(database_path)
        directory = Path(directory)
        target = directory if directory.exists() else directory.parent
        free = shutil.disk_usage(target).free
        size = database.stat().st_size
        return "low_space" if free < max(size + _MIN_FREE, size * 2) else "ok"
    except OSError:
        return "space_unknown"
