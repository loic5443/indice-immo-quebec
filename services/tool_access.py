"""Account-bound, atomic introductory allowances. No financial inputs stored."""
import hashlib
import json
from contextlib import closing

from repositories.sqlite_repository import SQLiteRepository
from services.entitlements_service import can_use

TOOLS = {'budget', 'analysis', 'markets', 'renewal', 'offers'}


def result_key(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def claim_result(user, tool, values, database_path):
    """One distinct result per tool per free account; same result may be reread.

    BEGIN IMMEDIATE prevents concurrent sessions from spending the allowance
    twice. The account is authenticated by callers, never by an email widget.
    """
    if tool not in TOOLS:
        raise ValueError('Unknown tool')
    if not user or not isinstance(user.get('id'), int):
        return False
    if can_use(user, 'unlimited_estimations'):
        return True
    key = result_key(values)
    with closing(SQLiteRepository(database_path)._connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT result_key FROM tool_allowances WHERE user_id=? AND tool=?', (user['id'], tool)).fetchone()
        if row:
            return row[0] == key
        db.execute('INSERT INTO tool_allowances(user_id,tool,result_key) VALUES(?,?,?)', (user['id'], tool, key))
    return True
