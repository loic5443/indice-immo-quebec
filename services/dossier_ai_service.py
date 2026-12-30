"""Explicitly enabled pilot, hard processing timeout and transactional cost guard."""
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from repositories.sqlite_repository import SQLiteRepository
from services.ai_capacity import ACCOUNT_LIMIT,SITE_LIMIT,FREE_LIMIT,ALERT_AT,log_totals
from services.dossier_ai import PROFILES, DossierAIError, configured, provider_details

CONSENT_VERSION = 'document-ai-2026-12-12-v1'
MAX_DOCUMENT_MIB = 4
MAX_DOCUMENT_BYTES = MAX_DOCUMENT_MIB * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_PASSAGES = 60  # every readable source must contribute at least one passage
MAX_CHARACTERS = 24000
DOCUMENT_SUFFIXES = {'.pdf', '.txt', '.docx', '.png', '.jpg', '.jpeg'}
LOCK = threading.BoundedSemaphore(1)


def pilot_allowed(actor, path, env=None):
    if type(actor) is not int:
        return False
    with closing(SQLiteRepository(path)._connect()) as db:
        return db.execute('SELECT 1 FROM users WHERE id=?',(actor,)).fetchone() is not None


def _access_state(db,actor,now):
    from services.transition_service import _access
    try:
        _access(db,actor,now)
        return 'paid'
    except PermissionError:
        used=db.execute("SELECT 1 FROM document_ai_attempts WHERE user_id=? AND (status='prepared' OR (status='reserved' AND started_at>?)) LIMIT 1",(actor,now-90)).fetchone()
        return 'used' if used else 'trial'


def access_state(actor,path):
    with closing(SQLiteRepository(path)._connect()) as db:
        return _access_state(db,actor,int(time.time()))


def safe_source_name(name):
    return re.sub(r'[\x00-\x1f\x7f]', '', re.split(r'[/\\]', name)[-1])[:80]


def validate_documents(documents):
    """Bound upload resources before reserving a preparation.

    The count follows from the nonempty passage budget, not a separate
    commercial quota. Preserve the sanitized source name and original suffix
    separately, because a long name may lose its extension when truncated.
    """
    if not isinstance(documents, list) or not documents:
        raise DossierAIError('Ajoutez au moins un document.')
    if len(documents) > MAX_PASSAGES:
        raise DossierAIError('Chaque document doit fournir du texte lisible; maximum 60 passages au total. Séparez le dossier.')
    names, total, validated = set(), 0, []
    for doc in documents:
        if not isinstance(doc, dict) or not isinstance(doc.get('name'), str) or not isinstance(doc.get('content'), bytes):
            raise DossierAIError('Document invalide.')
        suffix = Path(doc['name']).suffix.lower()
        if suffix not in DOCUMENT_SUFFIXES or not 0 < len(doc['content']) <= MAX_DOCUMENT_BYTES:
            raise DossierAIError('PDF, texte, DOCX ou PNG/JPG uniquement, maximum 4 Mo par document (aucun fichier vide).')
        name = safe_source_name(doc['name'])
        if not name.strip():
            raise DossierAIError('Le fichier doit porter un nom lisible.')
        if name.casefold() in names:
            raise DossierAIError('Deux fichiers portent le même nom. Renommez-les pour garder leurs renseignements séparés.')
        names.add(name.casefold())
        total += len(doc['content'])
        if total > MAX_TOTAL_BYTES:
            raise DossierAIError('Maximum 8 Mo par préparation.')
        validated.append({'name': name, 'suffix': suffix, 'content': doc['content']})
    return validated


def prepare(actor, path, profile, documents, consent=False, env=None, runner=None):
    env = dict(os.environ if env is None else env)
    if not pilot_allowed(actor, path, env):
        raise PermissionError('Connectez-vous à votre compte Cenlio.')
    if not configured(env):
        raise DossierAIError('Le service IA n’est pas encore activé par Cenlio.')
    if consent is not True:
        raise DossierAIError('Autorisez explicitement la lecture et l’envoi du texte à '+provider_details(env)['name']+' avant de continuer.')
    if profile not in PROFILES:
        raise DossierAIError('Type de dossier non pris en charge.')
    documents = validate_documents(documents)
    if not LOCK.acquire(blocking=False):
        raise DossierAIError('Une préparation est en cours. Réessayez dans un instant.')
    attempt = None
    tokens=(None,None)
    started = time.monotonic()
    try:
        now = int(time.time())
        today = now - now % 86400
        with closing(SQLiteRepository(path)._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            tier=_access_state(db,actor,now)
            if tier=='used':
                raise DossierAIError('Votre premier dossier est déjà préparé ou en cours. Un abonnement professionnel est nécessaire pour un nouveau dossier.')
            count = db.execute('SELECT COUNT(*) FROM document_ai_attempts WHERE user_id=? AND started_at>=?', (actor, today)).fetchone()[0]
            global_count,free_count=db.execute('SELECT COUNT(*),COUNT(*) FILTER (WHERE COALESCE(paid,0)=0) FROM document_ai_attempts WHERE started_at>=?',(today,)).fetchone()
            trial_full=tier!='paid' and free_count>=FREE_LIMIT
            # All attempts count, including failures; no unlimited paid retries.
            if count >= ACCOUNT_LIMIT or global_count >= SITE_LIMIT or trial_full:
                from datetime import datetime, timezone
                from zoneinfo import ZoneInfo
                reset=datetime.fromtimestamp(today+86400,timezone.utc).astimezone(ZoneInfo('America/Toronto')).strftime('%H h %M')
                if trial_full and global_count<SITE_LIMIT:
                    raise DossierAIError(f'Les essais gratuits du jour sont épuisés. Votre essai reste disponible à partir de {reset} (Québec).')
                who='du site' if global_count>=SITE_LIMIT else 'de votre compte'
                raise DossierAIError(f'La limite quotidienne {who} est atteinte. Réessayez à {reset} (heure du Québec).')
            attempt = db.execute('INSERT INTO document_ai_attempts(user_id,profile,started_at,consent_version,paid) VALUES(?,?,?,?,?)', (actor, profile, now, CONSENT_VERSION+'-'+provider_details(env)['id'],int(tier=='paid'))).lastrowid
            if global_count+1>=ALERT_AT:
                db.execute('INSERT OR IGNORE INTO ai_capacity_alerts(day_utc) VALUES(?)',(today,))
        with tempfile.TemporaryDirectory(prefix='cenlio-ai-') as folder:
            manifest = {'profile': profile, 'documents': []}
            for index, doc in enumerate(documents):
                suffix = doc['suffix']
                target = Path(folder)/f'document-{index}{suffix}'
                target.write_bytes(doc['content'])
                safe_name = doc['name']
                manifest['documents'].append({'path': str(target), 'name': safe_name})
            source = Path(folder)/'manifest.json'
            source.write_text(json.dumps(manifest), encoding='utf-8')
            allowed = {'PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR', 'PYTHONPATH', 'TESSDATA_PREFIX',
                       'OPENAI_API_KEY', 'GROQ_API_KEY', 'CENLIO_GROQ_FREE_PLAN_CONFIRMED', 'CENLIO_DOCUMENT_AI_PROVIDER', 'CENLIO_DOCUMENT_AI_ENABLED', 'CENLIO_DOCUMENT_AI_MODEL'}
            worker_env = {k: v for k, v in env.items() if k in allowed}
            worker_env.pop('OPENAI_API_KEY' if provider_details(env)['id'] == 'groq' else 'GROQ_API_KEY', None)
            worker_env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1', OMP_THREAD_LIMIT='1')
            run = subprocess.run if runner is None else runner
            try:
                response = run([sys.executable, '-m', 'services.dossier_ai_worker', str(source)],
                               cwd=Path(__file__).resolve().parents[1], env=worker_env,
                               capture_output=True, check=True, timeout=max(.1, 28-(time.monotonic()-started)))
                data = json.loads(response.stdout.decode('utf-8'))
            except subprocess.TimeoutExpired:
                raise DossierAIError('Le délai de 28 secondes de traitement est atteint. Aucun dossier terminé n’est annoncé. Réduisez les documents.') from None
            except Exception:
                raise DossierAIError('La préparation a échoué. Aucun résultat n’a été validé.') from None
        if 'error' in data:
            raise DossierAIError(data['error'])
        data['pdf'] = base64.b64decode(data['pdf'], validate=True)
        elapsed = time.monotonic()-started
        if elapsed >= 29:
            raise DossierAIError('La préparation a dépassé le délai rapide. Aucun résultat n’est présenté comme terminé en moins de 30 secondes.')
        data['result']['seconds'] = round(elapsed, 3)
        usage=data['result'].get('usage') or {}
        if all(type(usage.get(k)) is int and 0<=usage[k]<=10000000 for k in ('prompt_tokens','completion_tokens')):
            tokens=(usage['prompt_tokens'],usage['completion_tokens'])
        status = 'prepared'
        return data
    except Exception:
        status = 'failed'
        raise
    finally:
        try:
            if attempt is not None:
                with closing(SQLiteRepository(path)._connect()) as db, db:
                    db.execute('UPDATE document_ai_attempts SET status=?,seconds=?,input_tokens=?,output_tokens=? WHERE id=? AND user_id=?',
                               (locals().get('status', 'failed'), round(time.monotonic()-started, 3), *tokens, attempt, actor))
                log_totals(path)
        finally:
            LOCK.release()
