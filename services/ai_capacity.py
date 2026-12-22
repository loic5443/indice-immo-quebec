"""Aggregate operational counters. Never log identities, filenames or document text."""
from contextlib import closing
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import json
import time
from repositories.sqlite_repository import SQLiteRepository
from services.beta_service import _admin

SITE_LIMIT=30
PAID_RESERVE=10
FREE_LIMIT=SITE_LIMIT-PAID_RESERVE
ALERT_AT=24
ACCOUNT_LIMIT=3


def _summary(path,now):
    today=now-now%86400
    with closing(SQLiteRepository(path)._connect()) as db:
        db.execute("BEGIN")
        d=dict(db.execute("""SELECT count(*) attempts,
            count(*) FILTER (WHERE status='prepared') prepared,
            count(*) FILTER (WHERE status='reserved' AND started_at>?) pending,
            count(*) FILTER (WHERE paid=1) paid_attempts,
            count(input_tokens) measured,
            coalesce(sum(input_tokens+output_tokens),0) tokens
            FROM document_ai_attempts WHERE started_at>=?""",(now-90,today)).fetchone())
        d['failed']=d['attempts']-d['prepared']-d['pending']
        d['remaining']=max(0,SITE_LIMIT-d['attempts'])
        d['free_remaining']=max(0,min(d['remaining'],FREE_LIMIT-d['attempts']+d['paid_attempts']))
        alert=db.execute('SELECT sent_at,tries FROM ai_capacity_alerts WHERE day_utc=?',(today,)).fetchone()
        d['alert']='non déclenchée' if not alert else ('acceptée par le service courriel' if alert['sent_at'] else 'en attente' if alert['tries']<4 else 'envoi à vérifier')
        d['saved']=db.execute('SELECT count(*) FROM document_ai_dossiers WHERE created_at>=?',(today,)).fetchone()[0]
        d['total']=db.execute("SELECT count(*) FROM document_ai_attempts WHERE status='prepared'").fetchone()[0]
        d['subscribers']=db.execute("""SELECT count(*) FROM billing_accounts WHERE purchased_offer='professional'
            AND mode='live' AND status='active' AND access_until>? AND period_start>0 AND period_start<=?""",(now,now)).fetchone()[0]
        d['month'],d['accounts'],d['month_paid'],d['paid_users']=db.execute("""SELECT count(*),count(distinct user_id),
            count(*) FILTER (WHERE paid=1), count(distinct user_id) FILTER (WHERE paid=1)
            FROM document_ai_attempts WHERE status='prepared' AND started_at>=?""",(today-29*86400,)).fetchone()
        d['week']=[dict(r) for r in db.execute("""SELECT date(started_at,'unixepoch') AS jour, count(*) AS tentatives,
            count(*) FILTER (WHERE status='prepared') AS brouillons FROM document_ai_attempts
            WHERE started_at>=? GROUP BY jour ORDER BY jour DESC""",(today-6*86400,))]
    d['reset']=datetime.fromtimestamp(today+86400,timezone.utc).astimezone(ZoneInfo('America/Toronto')).strftime('%d/%m %H h %M')
    return d


def dashboard(actor,path,now=None):
    _admin(actor,path)
    return _summary(path,int(time.time()) if now is None else now)


def log_totals(path):
    try:
        stats=_summary(path,int(time.time()))
        from services.usage_measurement import summary
        try:
            stats['visits7']=summary(path,7)['visit']
        except Exception:
            stats['visits7']=None
        print('CENLIO_AI_DAILY '+json.dumps(stats),flush=True)
    except Exception:
        print('CENLIO_AI_METER_UNAVAILABLE',flush=True)
