"""Private professional dossiers with transactional paid-period quotas."""
import json
import os
import time
from contextlib import closing
from repositories.sqlite_repository import SQLiteRepository
from calculations.transition import validate, scenarios


def _access(db, actor, now):
    if type(actor) is not int or not db.execute('SELECT 1 FROM users WHERE id=?', (actor,)).fetchone():
        raise PermissionError('Connectez-vous à votre compte professionnel.')
    account = db.execute('SELECT * FROM billing_accounts WHERE user_id=?', (actor,)).fetchone()
    if not account or account['purchased_offer'] != 'professional' or account['mode'] != os.environ.get('IMMORADAR_BILLING_MODE', 'test') or account['status'] != 'active' or account['access_until'] <= now or not 0 < account['period_start'] <= now:
        raise PermissionError('Un abonnement professionnel actif est nécessaire. Actualisez votre abonnement si le paiement vient d’être effectué.')
    if db.execute('SELECT 1 FROM annual_professional_prices WHERE price_id=? AND mode=? UNION ALL '
                  'SELECT 1 FROM professional_pilot_prices WHERE price_id=? AND mode=? AND user_id=?',
                  (account['purchased_price_id'],account['mode'],account['purchased_price_id'],account['mode'],actor)).fetchone():
        from datetime import datetime,timezone
        from calendar import monthrange
        anchor=datetime.fromtimestamp(account['period_start'],timezone.utc)
        account=dict(account)
        for offset in range(1,12):
            y,m=divmod(anchor.month-1+offset,12)
            boundary=anchor.replace(year=anchor.year+y,month=m+1,day=min(anchor.day,monthrange(anchor.year+y,m+1)[1])).timestamp()
            if boundary>now:break
            account['period_start']=int(boundary)
    return account


def allowance(actor, path):
    with closing(SQLiteRepository(path)._connect()) as db:
        account = _access(db, actor, time.time())
        count = db.execute('SELECT COUNT(*) FROM transition_dossiers WHERE user_id=? AND created_at>=? AND created_at<?', (actor, account['period_start'], account['access_until'])).fetchone()[0]
        return max(0, 5-count)


def save(actor, path, label, inputs, dossier_id=None, baseline_minutes=None, preparation_seconds=0, expected_version=None):
    validate(inputs)
    # Validate stress scenarios before saving so reports are always renderable.
    scenarios(inputs)
    if not isinstance(label, str) or not label.strip() or len(label)>100:
        raise ValueError('Indiquez un repère de dossier, maximum 100 caractères.')
    if baseline_minutes is not None and (type(baseline_minutes) is not int or not 1 <= baseline_minutes <= 10080):
        raise ValueError('Durée habituelle : de 1 à 10 080 minutes.')
    if type(preparation_seconds) is not int or not 0 <= preparation_seconds <= 604800:
        raise ValueError('Durée de préparation invalide.')
    now = int(time.time())
    with closing(SQLiteRepository(path)._connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        account = _access(db, actor, now)
        payload = json.dumps(inputs, ensure_ascii=False, allow_nan=False)
        if dossier_id is not None:
            changed = db.execute('UPDATE transition_dossiers SET label=?,inputs_json=?,baseline_minutes=?,preparation_seconds=?,version=version+1,updated_at=? WHERE id=? AND user_id=? AND deleted=0 AND version=?', (label.strip(),payload,baseline_minutes,preparation_seconds,now,dossier_id,actor,expected_version)).rowcount
            if not changed:
                raise ValueError('Dossier introuvable ou modifié dans un autre onglet. Rechargez-le avant de modifier.')
            return dossier_id
        count = db.execute('SELECT COUNT(*) FROM transition_dossiers WHERE user_id=? AND created_at>=? AND created_at<?', (actor,account['period_start'],account['access_until'])).fetchone()[0]
        if count >= 5:
            raise PermissionError('Vos cinq nouveaux dossiers de cette période sont utilisés. Les mises à jour restent incluses. Contactez Cenlio pour une offre d’équipe.')
        return db.execute('INSERT INTO transition_dossiers(user_id,label,inputs_json,baseline_minutes,preparation_seconds,created_at,updated_at) VALUES(?,?,?,?,?,?,?)', (actor,label.strip(),payload,baseline_minutes,preparation_seconds,now,now)).lastrowid


def dossiers(actor, path):
    with closing(SQLiteRepository(path)._connect()) as db:
        # Existing records remain readable/exportable after cancellation.
        if type(actor) is not int or not db.execute('SELECT 1 FROM users WHERE id=?', (actor,)).fetchone():
            raise PermissionError('Connectez-vous pour consulter vos dossiers.')
        rows = [dict(r) for r in db.execute('SELECT * FROM transition_dossiers WHERE user_id=? AND deleted=0 ORDER BY updated_at DESC,id DESC', (actor,))]
        for row in rows:
            row['inputs'] = json.loads(row.pop('inputs_json'))
        return rows


def delete(actor, path, dossier_id):
    with closing(SQLiteRepository(path)._connect()) as db, db:
        # Retain only an anonymous quota marker; private contents are erased.
        return db.execute("UPDATE transition_dossiers SET deleted=1,label='',inputs_json='{}',baseline_minutes=NULL,preparation_seconds=0 WHERE id=? AND user_id=? AND deleted=0", (dossier_id,actor)).rowcount == 1
