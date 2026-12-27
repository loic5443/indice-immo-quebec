"""Private pre-migration gate for an existing Render SQLite database."""
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from migrations.runner import MIGRATIONS_DIRECTORY
from services.backup_service import BackupError, backup_database


def prepare_migration_backup(database_path, *, migration_directory=MIGRATIONS_DIRECTORY):
    """Before the supervisor starts any writer, back up a recognized existing DB.

    Uses only the database's persistent parent, not an arbitrary configured
    backup location. Does not mutate the source, restore, or purge anything.
    Missing database is the normal first-install path; an existing but
    unrecognized/empty database is not treated as a fresh install.
    """
    source = Path(database_path).resolve()
    if not source.exists():
        return {"status": "new_database"}
    if not source.is_file() or source.stat().st_size == 0:
        raise BackupError("Base existante non reconnue.", code="schema_unrecognized")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"schema_migrations", "users", "analyses"}.issubset(tables):
            raise BackupError("Base existante non reconnue.", code="schema_unrecognized")
        applied = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
    if not applied:
        raise BackupError("Schéma existant non reconnu.", code="schema_unrecognized")
    versions = {
        path.stem.split("_", 1)[0]
        for path in Path(migration_directory).glob("[0-9][0-9][0-9][0-9]_*.sql")
    }
    pending = versions - applied
    if not pending:
        return {"status": "no_pending_migrations"}
    directory = (source.parent / "backups").resolve()
    # Refuse even a symlink to an ephemeral or foreign volume.
    if not directory.is_relative_to(source.parent):
        raise BackupError("Le répertoire de sauvegarde doit rester privé sur le disque.",
                          code="destination_conflict")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = directory / f"pre-migration-{stamp}-{uuid4().hex[:8]}.sqlite"
    metadata = backup_database(source, target)
    if metadata.get("schema_version") != max(applied, default=None):
        raise BackupError("Le schéma a changé durant la sauvegarde.", code="schema_changed")
    return {"status": "verified", "schema_version": metadata["schema_version"],
            "pending_migrations": len(pending)}
