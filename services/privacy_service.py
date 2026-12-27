"""Local privacy operations; exports are user-scoped and never include password material."""
import json
from contextlib import closing
from data.database import list_analyses
from repositories.sqlite_repository import SQLiteRepository

def export_user_data(user_id, database_path):
    user=SQLiteRepository(database_path).get_user_by_id(user_id)
    if not user: return None
    for field in ("password_hash", "password_salt", "failed_login_count", "locked_until"): user.pop(field, None)
    with closing(SQLiteRepository(database_path)._connect()) as connection:
        row = connection.execute("SELECT criteria_json FROM investment_criteria WHERE user_id=?", (user_id,)).fetchone()
        referral = connection.execute("SELECT creator_code,created_at,expires_at FROM creator_referrals WHERE user_id=?",(user_id,)).fetchone()
        allowances = [dict(row) for row in connection.execute("SELECT tool,result_key,created_at FROM tool_allowances WHERE user_id=?", (user_id,))]
        business = [dict(item) for item in connection.execute("SELECT * FROM business_requests WHERE user_id=? ORDER BY id", (user_id,))]
        transitions = [dict(item) for item in connection.execute('SELECT * FROM transition_dossiers WHERE user_id=? AND deleted=0 ORDER BY id', (user_id,))]
        ai_attempts = [dict(item) for item in connection.execute('SELECT profile,started_at,status,seconds,consent_version FROM document_ai_attempts WHERE user_id=? ORDER BY id', (user_id,))]
        ai_dossiers = [dict(item) for item in connection.execute('SELECT * FROM document_ai_dossiers WHERE user_id=? ORDER BY id',(user_id,))]
        pilot = connection.execute("SELECT redeemed_at FROM professional_pilot_grants WHERE user_id=?", (user_id,)).fetchone()
    from services.creator_service import dashboard
    creator = dashboard(user_id,database_path,'live')
    criteria = json.loads(row[0]) if row else {}
    return json.dumps({"profile":user,"analyses":list_analyses(user_id,database_path),"investment_criteria":criteria,"tool_allowances":allowances,"business_requests":business,"transition_dossiers":transitions,"document_ai_attempts":ai_attempts,"document_ai_dossiers":ai_dossiers,"referral":dict(referral) if referral else None,"professional_pilot":dict(pilot) if pilot else None,"creator":creator}, ensure_ascii=False, indent=2)

def delete_account(user_id, database_path):
    repository=SQLiteRepository(database_path)
    with closing(repository._connect()) as connection, connection:
        if connection.execute("SELECT 1 FROM creator_profiles WHERE user_id=? UNION SELECT 1 FROM creator_commissions WHERE user_id=?",(user_id,user_id)).fetchone():
            return False
        # Billing accounts must first be resolved by support; deletion must never
        # leave a recurring payment active without an owning app account.
        if connection.execute("SELECT 1 FROM billing_accounts WHERE user_id=?", (user_id,)).fetchone():
            return False
        return connection.execute("DELETE FROM users WHERE id=?",(user_id,)).rowcount == 1
