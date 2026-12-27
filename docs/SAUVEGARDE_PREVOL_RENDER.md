# Sauvegarde privée avant la mise en ligne

Guide de contrôle technique pour les mises en ligne de Cenlio. Une mise en ligne
avec migration doit attendre une sauvegarde native vérifiée de la base en service.
Le signal générique `backup:failed` ne suffit pas à identifier la cause.

## Intervention minimale sur le serveur actuellement en service

Accéder au Shell du service Cenlio dans son espace Render autorisé. Ne pas
employer un autre service, une tâche ponctuelle (elle ne monte pas le disque),
un transfert externe ni le mécanisme de restauration intégrale du disque.
Exécuter depuis le répertoire de l'application (Docker `/app`).
Cette procédure utilise **la version actuelle** de `backup_database`,
n'affiche que des agrégats techniques et reste sur le disque persistant.
Elle abandonne elle-même les privilèges root du Shell si nécessaire,
pour tester les permissions réelles du processus applicatif.

```sh
cd /app
python - <<'PY'
import errno, json, os, pwd, shutil, sqlite3, sys, uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from data.database import DATABASE_PATH
from services.backup_service import BackupError, backup_database, verify_backup

def report(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)

def stop(reason):
    report(status="blocked", reason=reason)
    sys.exit(1)

if os.geteuid() == 0:
    a = pwd.getpwnam("app")
    os.initgroups(a.pw_name, a.pw_gid)
    os.setgid(a.pw_gid)
    os.setuid(a.pw_uid)

mount = Path("/app/var")
source = Path(DATABASE_PATH).resolve()
if not os.path.ismount(mount):
    stop("persistent_mount_missing")
if not source.is_relative_to(mount) or not source.is_file() or source.stat().st_size == 0:
    stop("production_db_missing_or_unexpected")
if not os.access(source, os.R_OK):
    stop("source_not_readable_by_app")

strict_codes = {
    "La sauvegarde est introuvable.": "source_missing",
    "La sauvegarde SQLite est invalide.": "integrity_failed",
    "La sauvegarde contient une référence invalide.": "foreign_keys_failed",
    "Ce fichier n’est pas une base Cenlio reconnue.": "schema_unrecognized",
    "La source doit exister et la destination doit être un nouveau fichier.": "path_conflict",
}
os_codes = {
    errno.EACCES: "permission", errno.EPERM: "permission",
    errno.EROFS: "read_only", errno.ENOSPC: "storage_full",
    errno.EDQUOT: "storage_full", errno.EXDEV: "cross_device",
    errno.ENOTSUP: "unsupported", errno.EIO: "io",
}
def diagnose(error):
    if isinstance(error, BackupError):
        return strict_codes.get(str(error), "backup_invalid")
    if isinstance(error, sqlite3.Error):
        name = getattr(error, "sqlite_errorname", "")
        if isinstance(name, str) and name.startswith("SQLITE_") and name[7:].replace("_", "").isalnum():
            return name
        return "sqlite_error"
    if isinstance(error, OSError):
        return os_codes.get(error.errno, "os_error")
    return "unexpected_backup_failure"

directory = (source.parent / "backups").resolve()
if not directory.is_relative_to(mount):
    stop("backup_path_outside_disk")
if directory.exists() and not directory.is_dir():
    stop("backup_path_not_directory")
configured = Path(os.environ.get("IMMORADAR_BACKUP_DIRECTORY", str(directory))).resolve()
report(configured_backup_on_disk=configured.is_relative_to(mount),
       configured_backup_matches_default=configured == directory,
       existing_backup_dir_writable=directory.is_dir() and os.access(directory, os.W_OK | os.X_OK))
try:
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        integrity_ok = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        if not integrity_ok:
            stop("integrity_failed")
        fk_count = sum(1 for _ in db.execute("PRAGMA foreign_key_check"))
        schema = db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        db_bytes = db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA page_count").fetchone()[0]
    free_bytes = shutil.disk_usage(mount).free
    safe_schema = schema if isinstance(schema, str) and len(schema) == 4 and schema.isdigit() else "unrecognized"
    report(integrity="ok", foreign_key_violations=fk_count, schema_version=safe_schema,
           sqlite_bytes=db_bytes, disk_free_bytes=free_bytes)
    if fk_count:
        stop("foreign_keys_failed")
    if schema != "0042":
        stop("unexpected_schema")
    if free_bytes < db_bytes + 1024 * 1024:
        stop("insufficient_free_space")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = directory / ("predeploy-" + stamp + "-" + uuid.uuid4().hex[:8] + ".sqlite")
    metadata = backup_database(source, destination)
    again = verify_backup(destination)
    if metadata != again or metadata["schema_version"] != "0042":
        stop("backup_verification_mismatch")
    report(status="verified", integrity="ok", schema_version=metadata["schema_version"],
           copy_file=destination.name, copy_bytes=destination.stat().st_size,
           permissions=oct(destination.stat().st_mode & 0o777))
except Exception as error:
    stop(diagnose(error))
PY
```

Seule une sortie `status=verified`, `integrity=ok`, `schema_version=0042` après
la création de la copie sous `/app/var/backups` permet de continuer la mise en
ligne approuvée. Vérifier l'heure de la copie et conserver celle-ci. Le code ne
doit pas être exécuté depuis le poste local, une instance de build, un autre
service ni contre une base de test.

Si l'intégrité échoue, **arrêter**, ne pas remplacer la base par un snapshot ni
la réparer automatiquement. Si le nombre de violations de clés étrangères est
non nul, **arrêter**, conserver la base en l'état; ne pas afficher lignes, noms
ni identifiants, ne supprimer aucune référence. Une éventuelle copie
d'incident non conforme ne constitue pas une sauvegarde approuvée pour
migration. Les permissions ou la capacité du disque peuvent être diagnostiquées
sans changer les propriétaires, supprimer d'anciennes copies, redimensionner
le disque ou engager des frais. Une correction doit être fondée sur un diagnostic vérifié.

## Proposition de durcissement séparée

- Faire remonter un code technique fixe pour chaque échec du travailleur
  et de la commande de sauvegarde, sans message d'exception brut.
- Sur Render, avant d'exécuter `initialize_database`, détecter les migrations
  réellement en attente d'une base **existante**, dans une connexion en lecture
  seule, et créer une autre copie native vérifiée dans le parent persistant.
- Refuser le démarrage si la copie ne peut être validée; aucune migration ne
  démarre. Une installation neuve sans fichier peut s'initialiser normalement.
- Le garde-fou ne remplace pas la sauvegarde manuelle pré-déploiement : avec un
  disque Render, l'ancienne instance s'arrête avant la nouvelle. Un échec du
  garde-fou signifie une indisponibilité possible; il faut garder l'ancien
  déploiement disponible et ne jamais restaurer/écraser automatiquement des
  données clients.
- Ce garde-fou ne change pas le schéma; sa publication et sa mise en ligne
  suivent la procédure habituelle de révision.


## Si le prévol s'arrête

Choisir une seule suite d'après le diagnostic observé, sans modifier le fichier
SQLite en service :

| Diagnostic | Suite sûre |
| --- | --- |
| `permission` ou destination inaccessible | Vérifier l'UID/GID et les permissions du processus applicatif, puis choisir au besoin un **nouveau** sous-répertoire privé accessible à l'utilisateur `app`, sur le même disque persistant. Pas de chmod global ni d'écrasement des anciennes copies. |
| `storage_full` / espace insuffisant | Vérifier l'espace occupé et le nombre de copies existantes sans lire leurs données. Ne supprimer ni redimensionner automatiquement; décider d'un nettoyage ou agrandissement seulement après validation des copies et des frais éventuels. |
| `foreign_keys_failed` | Dénombrer, en lecture seule, les violations par table (agréger la première colonne de `PRAGMA foreign_key_check`, sans afficher d'identifiants de lignes). Aucun effacement, aucune correction automatique, aucune migration. |
| `integrity_failed` / `SQLITE_CORRUPT` / `SQLITE_NOTADB` | Laisser le service et sa base en l'état; préparer une procédure de sauvegarde/reconstitution avec validation humaine. Ne pas restaurer un snapshot de disque ni écraser des données depuis cette intervention. |
| `SQLITE_BUSY` / `SQLITE_LOCKED` | Réessayer une fois à un moment calme, sans tuer de processus ni prendre une transaction d'écriture. |
| `unexpected_schema`, source absente ou montage inattendu | Vérifier le service et le chemin effectif; ne créer aucune base vide. |
| Publication exclusive par lien dur non prise en charge **confirmée** | Utiliser une autre publication sûre de la copie cohérente, seulement après les mêmes contrôles de source et d'espace. Ne pas contourner un échec d'intégrité ou de clé étrangère. |

Si et seulement si le lien dur est identifié comme la cause précise après le
contrôle strict de la source, une alternative consiste à créer **exclusivement**
un nouveau fichier privé avec `tempfile.mkstemp`, puis à y exécuter la sauvegarde
native SQLite. Le fichier est unique, sous le disque persistant, sans
remplacement d'une ancienne copie. Après fermeture, refaire `verify_backup`
et `fsync` avant de déclarer le résultat utilisable. Au moindre échec, ne pas
considérer le fichier incomplet comme une sauvegarde. Cette alternative
n'est pas un mécanisme automatique du patch et nécessite une nouvelle vérification
sur l'instance après confirmation de la cause.
