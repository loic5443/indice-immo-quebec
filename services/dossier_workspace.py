"""Opt-in private records. Source files and provider credentials are never saved."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import time
from repositories.sqlite_repository import SQLiteRepository
from services.dossier_ai import PROFILES, DossierAIError, working_context, working_label
from services.dossier_ai_service import pilot_allowed, MAX_PASSAGES


def _actor(db,actor):
    if type(actor) is not int or not db.execute('SELECT 1 FROM users WHERE id=?',(actor,)).fetchone():
        raise PermissionError('Connectez-vous pour ouvrir vos dossiers.')


def _payload(result,label):
    if not isinstance(label,str) or not label.strip():
        raise DossierAIError('Donnez un nom au dossier, maximum 100 caractères.')
    label=working_label(label)
    if not isinstance(result,dict) or not isinstance(result.get('profile'),str) or result.get('profile') not in PROFILES:
        raise DossierAIError('Dossier invalide.')
    data={k:deepcopy(v) for k,v in result.items() if k in {'profile','candidates','reviewed','selected','missing','conflicts','rejected','seconds','documents','usage'}}
    data['label']=label
    context=working_context(result.get('context'))
    if context:data['context']=context
    names=result.get('source_documents',[])
    if not isinstance(names,list) or len(names)>MAX_PASSAGES or any(not isinstance(v,str) or not 1<=len(v)<=80 for v in names):
        raise DossierAIError('Sources du dossier invalides.')
    data['source_documents']=list(dict.fromkeys(names))
    if type(data.get('reviewed')) is not bool:
        raise DossierAIError('Statut du dossier invalide.')
    for name in ('candidates','selected'):
        rows=data.get(name,[])
        # Up to 40 model proposals; manual review can add a value per field
        # for every expense document. Preserve the independent payload cap.
        row_limit = (MAX_PASSAGES * len(PROFILES['expenses']['fields']) + 40
                     if name == 'selected' and data['profile'] == 'expenses' else 40)
        if not isinstance(rows,list) or len(rows)>row_limit:
            raise DossierAIError('Trop de renseignements dans ce dossier.')
        clean=[]
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('field'),str) or row.get('field') not in PROFILES[data['profile']]['fields']:
                raise DossierAIError('Champ de dossier invalide.')
            item={k:row[k] for k in ('field','value','quote','document','location','ocr','origin','found_by') if k in row}
            for key,limit in (('value',300),('quote',600),('document',80),('location',80)):
                if not isinstance(item.get(key),str) or len(item[key])>limit:
                    raise DossierAIError('Renseignement de dossier invalide.')
            clean.append(item)
        data[name]=clean
    usage=data.get('usage',{})
    data['usage']={k:usage[k] for k in ('prompt_tokens','completion_tokens','total_tokens') if isinstance(usage,dict) and type(usage.get(k)) is int and 0<=usage[k]<=10000000}
    try:
        payload=json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True)
    except (TypeError,ValueError):
        raise DossierAIError('Dossier invalide.') from None
    if len(payload)>100000:
        raise DossierAIError('Dossier trop volumineux pour la sauvegarde du pilote.')
    return data,payload,hashlib.sha256(payload.encode()).hexdigest()


def save(actor,path,label,result,*,consent=False,dossier_id=None,expected_version=None):
    if consent is not True:
        raise DossierAIError('Confirmez la conservation de ce dossier dans votre espace privé.')
    if not pilot_allowed(actor,path):
        raise PermissionError('Connectez-vous à votre compte Cenlio.')
    data,payload,fingerprint=_payload(result,label)
    now=int(time.time())
    with closing(SQLiteRepository(path)._connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        _actor(db,actor)
        if dossier_id is not None:
            row=db.execute('SELECT version FROM document_ai_dossiers WHERE id=? AND user_id=?',(dossier_id,actor)).fetchone()
            if not row or row['version']!=expected_version:
                raise DossierAIError('Dossier introuvable ou modifié ailleurs. Ouvrez sa dernière version.')
            if db.execute('SELECT 1 FROM document_ai_dossiers WHERE user_id=? AND fingerprint=? AND id<>?',(actor,fingerprint,dossier_id)).fetchone():
                raise DossierAIError('Un dossier identique est déjà enregistré dans votre espace.')
            db.execute('UPDATE document_ai_dossiers SET label=?,result_json=?,fingerprint=?,version=version+1,updated_at=? WHERE id=? AND user_id=?',
                       (label.strip(),payload,fingerprint,now,dossier_id,actor))
            return dossier_id
        existing=db.execute('SELECT id FROM document_ai_dossiers WHERE user_id=? AND fingerprint=?',(actor,fingerprint)).fetchone()
        if existing:return existing['id']
        if db.execute('SELECT COUNT(*) FROM document_ai_dossiers WHERE user_id=?',(actor,)).fetchone()[0]>=50:
            raise DossierAIError('Votre espace pilote contient déjà 50 dossiers. Supprimez un dossier devenu inutile avant de continuer.')
        return db.execute('INSERT INTO document_ai_dossiers(user_id,profile,label,result_json,fingerprint,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                          (actor,data['profile'],label.strip(),payload,fingerprint,now,now)).lastrowid


def list_dossiers(actor,path):
    with closing(SQLiteRepository(path)._connect()) as db:
        _actor(db,actor)
        return [dict(row) for row in db.execute('SELECT id,profile,label,version,created_at,updated_at FROM document_ai_dossiers WHERE user_id=? ORDER BY updated_at DESC,id DESC LIMIT 50',(actor,))]


def load(actor,path,dossier_id):
    with closing(SQLiteRepository(path)._connect()) as db:
        _actor(db,actor)
        row=db.execute('SELECT * FROM document_ai_dossiers WHERE id=? AND user_id=?',(dossier_id,actor)).fetchone()
    if not row:raise DossierAIError('Ce dossier est introuvable dans votre espace.')
    data=dict(row)
    data['result']=json.loads(data.pop('result_json'))
    return data


def delete(actor,path,dossier_id):
    with closing(SQLiteRepository(path)._connect()) as db,db:
        _actor(db,actor)
        return db.execute('DELETE FROM document_ai_dossiers WHERE id=? AND user_id=?',(dossier_id,actor)).rowcount==1
