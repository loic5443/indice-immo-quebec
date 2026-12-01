"""Private business enquiries and proposals; never grants access or charges money."""
from contextlib import closing
from datetime import date
from repositories.sqlite_repository import SQLiteRepository
from services.feedback_service import _require_admin


def _user(connection, actor):
    if type(actor) is not int or not connection.execute('SELECT 1 FROM users WHERE id=?', (actor,)).fetchone():
        raise PermissionError('Connectez-vous pour accéder à vos demandes.')


def _text(value, name, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
        raise ValueError(f'{name} : champ requis, maximum {limit} caractères.')
    return value.strip()


def submit_request(actor, path, kind, company, sector, seats, need, consent=False):
    if kind not in {'team', 'visibility'} or consent is not True:
        raise ValueError('Choisissez une offre et acceptez le suivi de cette demande.')
    company = _text(company, 'Entreprise', 120)
    sector = _text(sector, 'Secteur desservi', 120)
    need = _text(need, 'Votre besoin', 2000)
    if type(seats) is not int or not (2 if kind == 'team' else 1) <= seats <= 1000:
        raise ValueError('Indiquez de 2 à 1 000 utilisateurs pour une équipe.')
    with closing(SQLiteRepository(path)._connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        _user(db, actor)
        previous = db.execute("SELECT id FROM business_requests WHERE user_id=? AND kind=? AND company=? AND sector=? AND seats=? AND need=? AND status IN ('new','reviewing','quoted')", (actor, kind, company, sector, seats, need)).fetchone()
        if previous:
            return previous['id']
        count = db.execute("SELECT COUNT(*) FROM business_requests WHERE user_id=? AND status IN ('new','reviewing','quoted')", (actor,)).fetchone()[0]
        if count >= 3:
            raise ValueError('Vous avez déjà trois demandes en cours. Retirez une demande devenue inutile avant d’en créer une autre.')
        return db.execute('INSERT INTO business_requests(user_id,kind,company,sector,seats,need) VALUES(?,?,?,?,?,?)', (actor, kind, company, sector, seats, need)).lastrowid


def requests_for(actor, path, admin=False):
    with closing(SQLiteRepository(path)._connect()) as db:
        _user(db, actor)
        if admin:
            _require_admin(db, actor)
            return [dict(r) for r in db.execute('SELECT b.*,u.email AS contact_email FROM business_requests b JOIN users u ON u.id=b.user_id ORDER BY b.created_at DESC,b.id DESC LIMIT 100')]
        return [dict(r) for r in db.execute('SELECT * FROM business_requests WHERE user_id=? ORDER BY id DESC LIMIT 100', (actor,))]


def withdraw_request(actor, path, request_id):
    with closing(SQLiteRepository(path)._connect()) as db, db:
        _user(db, actor)
        changed = db.execute("UPDATE business_requests SET status='withdrawn',updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=? AND status IN ('new','reviewing','quoted')", (request_id, actor)).rowcount
        if not changed:
            raise ValueError('Demande introuvable ou déjà terminée.')


def review_request(actor, path, request_id, status, cents=None, period=None, details='', valid_until=None):
    if status not in {'reviewing', 'quoted', 'closed'}:
        raise ValueError('Statut invalide.')
    if status == 'quoted':
        if type(cents) is not int or not 1 <= cents <= 100000000 or period not in {'once','month'}:
            raise ValueError('Indiquez un montant et une fréquence valides.')
        details = _text(details, 'Détail de la proposition', 3000)
        try:
            if date.fromisoformat(valid_until) < date.today():
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('La proposition doit avoir une date de validité à venir.') from None
    else:
        cents, period, details, valid_until = None, None, '', None
    with closing(SQLiteRepository(path)._connect()) as db, db:
        _user(db, actor)
        _require_admin(db, actor)
        changed = db.execute("UPDATE business_requests SET status=?,quote_cents=?,quote_period=?,quote_details=?,quote_valid_until=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND status NOT IN ('closed','withdrawn')", (status,cents,period,details,valid_until,request_id)).rowcount
        if not changed:
            raise ValueError('Demande introuvable ou déjà terminée.')
        db.execute('INSERT INTO admin_audit_log(actor_id,action) VALUES(?,?)', (actor, f'business_request_{request_id}_{status}'))
