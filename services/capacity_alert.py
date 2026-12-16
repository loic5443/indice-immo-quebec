"""One operational alert per UTC day. No customer information is transmitted."""
import asyncio
from contextlib import closing
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import os
import time
from providers.brevo_email import send_email,verify_delivery_configuration
from repositories.sqlite_repository import SQLiteRepository
from services.ai_capacity import ALERT_AT,SITE_LIMIT


def settings(env):
    return {**env,"IMMORADAR_ALERT_DELIVERY_ENABLED":"true"}


def deliver(path,env,now,sender=send_email):
    with closing(SQLiteRepository(path)._connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("""SELECT day_utc,tries FROM ai_capacity_alerts WHERE sent_at IS NULL
          AND retry_after<=? AND tries<4 AND day_utc>=? ORDER BY day_utc DESC LIMIT 1""",(now,now-2*86400)).fetchone()
        if not row:return False
        day,tries=row
        db.execute("UPDATE ai_capacity_alerts SET tries=tries+1,retry_after=? WHERE day_utc=?",(now+(60,300,900,3600)[tries],day))
    reset=datetime.fromtimestamp(day+86400,timezone.utc).astimezone(ZoneInfo('America/Toronto')).strftime('%d/%m %H h %M')
    try:
        sender('contactcenlio@gmail.com',f'Cenlio | 80 % atteints — {ALERT_AT}/{SITE_LIMIT} tentatives IA',
               f'<p>Au seuil de 80 %, il restait {SITE_LIMIT-ALERT_AT} tentatives sur le site, échecs compris. Remise à zéro le {reset} (Québec).</p>'
               '<p>Consultez Administration sur <a href="https://cenlio.onrender.com/">Cenlio</a> pour le solde actuel. Aucun achat automatique.</p>',
               environment=settings(env))
    except Exception:
        print('CENLIO_CAPACITY_MAIL delivery_failed',flush=True)
        return False
    with closing(SQLiteRepository(path)._connect()) as db,db:
        db.execute('UPDATE ai_capacity_alerts SET sent_at=? WHERE day_utc=?',(now,day))
    print('CENLIO_CAPACITY_MAIL accepted',flush=True)
    return True


async def monitor(path):
    try:
        state=await asyncio.to_thread(verify_delivery_configuration,settings(os.environ))
        print('CENLIO_CAPACITY_MAIL '+state,flush=True)
    except Exception:
        print('CENLIO_CAPACITY_MAIL verification_unavailable',flush=True)
    while True:
        try:
            await asyncio.to_thread(deliver,path,os.environ,int(time.time()))
        except Exception:
            print('CENLIO_CAPACITY_MAIL worker_error',flush=True)
        await asyncio.sleep(15)
