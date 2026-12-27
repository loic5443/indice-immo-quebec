"""One safe operational cycle: private backup and consented alert delivery."""
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from providers.brevo_email import delivery_status
from services.alert_delivery_service import deliver_alerts_for_all_users
from services.backup_service import backup_database, backup_failure_code
from services.backup_archive import archive_older_backups, backup_storage_warning


def run_operations(database_path, backup_directory, *, environment=None, deliver=deliver_alerts_for_all_users, now=None):
    env = os.environ if environment is None else environment
    now = time.time() if now is None else now
    # Results contain aggregate categorical data only, no account or dossier.
    result = {"backup": "disabled", "alerts": "disabled"}
    if env.get("IMMORADAR_BACKUPS_ENABLED") == "1":
        stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = Path(backup_directory) / f"immoradar-{stamp}-{uuid4().hex[:8]}.sqlite"
        # Free safe capacity before the next native copy and then retain
        # the newest seven raw scheduled backups after successful creation.
        try:
            result["backup_archive"] = archive_older_backups(backup_directory, database_path)
        except Exception:
            result["backup_archive"] = "failed"
        capacity = backup_storage_warning(database_path, backup_directory)
        if capacity != "ok":
            # Do not consume the remaining disk with a native copy when
            # the configured reserve cannot be maintained.
            result["backup"] = "failed"
            result["backup_failure_code"] = "storage_full" if capacity == "low_space" else "space_unknown"
        else:
            try:
                backup_database(database_path, destination)
                result["backup"] = "verified"
            except Exception as error:
                result["backup"] = "failed"
                result["backup_failure_code"] = backup_failure_code(error)
        if result["backup"] == "verified":
            try:
                more = archive_older_backups(backup_directory, database_path)
                if isinstance(result["backup_archive"], dict):
                    result["backup_archive"]["archived"] += more["archived"]
                    result["backup_archive"]["skipped"] += more["skipped"]
            except Exception:
                result["backup_archive"] = "failed"
        result["backup_storage"] = backup_storage_warning(database_path, backup_directory)
    if delivery_status(env) == "ready":
        try:
            outcomes = deliver(database_path, environment=env)
            result["alerts"] = dict(Counter(outcome.status for outcome in outcomes))
            result["delivered"] = sum(outcome.delivered for outcome in outcomes)
        except Exception:
            result["alerts"] = "failed"
    return result
