"""Evidence-based field suggestions. Ambiguities never silently become facts."""
from copy import deepcopy
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from calculations.transition import FIELDS
from repositories.sqlite_repository import SQLiteRepository
from services.transition_service import _access

LOCK = threading.BoundedSemaphore(1)
KINDS = {'auto':'Sans rôle précisé', 'mortgage':'Hypothèque actuelle', 'sale':'Propriété à vendre', 'purchase':'Propriété à acheter', 'budget':'Budget du ménage', 'bridge':'Prêt-relais', 'worksheet':'Fiche de chiffres Cenlio'}
DATE_LABELS = {'deposit_date':'Date de versement de l’acompte', 'purchase_date':'Date de paiement de l’achat', 'sale_date':'Date où les fonds de vente seront disponibles'}
LABELS = {**FIELDS,**DATE_LABELS}
ALIASES = {
 'cash':[r'epargne disponible(?: au depart)?',r'liquidites disponibles',r'available (?:cash|savings)'],
 'sale_price':[r'prix de vente (?:prevu|de la propriete actuelle|de la maison actuelle)',r'estimated sale price'],
 'mortgage_balance':[r'solde (?:actuel )?(?:du pret hypothecaire|du pret|hypothecaire|de l.hypotheque)(?: a rembourser)?',r'solde a rembourser lors de la vente',r'outstanding (?:mortgage|loan) balance',r'mortgage (?:payout|balance)'],
 'sale_fees':[r'frais de vente et penalite(?:, taxes comprises)?',r'total (?:des )?frais de vente',r'total selling costs'],
 'purchase_price':[r'prix (?:de la prochaine propriete|d.achat(?: de la propriete)?|de la nouvelle propriete)',r'purchase price'],
 'down_payment':[r'mise de fonds(?: totale)?',r'down payment'],
 'deposit':[r'acompte(?: verse avant la signature)?(?: \(inclus dans la mise de fonds\))?',r'deposit amount'],
 'closing_costs':[r'frais d.achat, taxes et demenagement',r'frais d.achat totaux',r'total (?:des )?frais (?:de cloture|d.acquisition)',r'total closing costs'],
 'bridge':[r'pret.relais envisage',r'montant du pret.relais',r'bridge (?:loan )?amount'],
 'bridge_rate':[r'taux annuel du pret.relais(?: \(%\))?',r'bridge (?:loan )?(?:annual )?(?:interest )?rate'],
 'bridge_fees':[r'frais du pret.relais',r'bridge (?:loan )?fees'],
 'old_monthly':[r'ancienne maison\s*:\s*cout mensuel conserve pendant le chevauchement',r'cout mensuel (?:total )?(?:de l.ancienne|de la propriete actuelle)(?: maison| propriete)?',r'old home monthly (?:cost|costs)'],
 'new_monthly':[r'nouvelle maison\s*:\s*cout mensuel total',r'cout mensuel (?:total )?(?:de la nouvelle maison|de la prochaine propriete)',r'new home monthly (?:cost|costs)'],
 'income':[r'revenu mensuel net(?: du menage)?',r'net monthly (?:household )?income'],
 'other_monthly':[r'autres depenses mensuelles(?: du menage)?',r'other monthly (?:household )?expenses'],
 'deposit_date':[r'date de versement de l.acompte',r'deposit date'],
 'purchase_date':[r'date de paiement de l.achat',r'date de signature (?:de l.achat|chez le notaire pour l.achat)',r'purchase closing date'],
 'sale_date':[r'date (?:ou les |de disponibilite des )fonds de vente (?:seront )?disponibles',r'date de disponibilite (?:du produit|des fonds) de vente',r'sale proceeds available date'],
}
AMOUNT = r'(?P<number>[-−]?\d(?:[\d \u00a0\u202f.,]*\d)?)(?:\s*(?:\$|cad|dollars|%))?(?![\w.,/\-]|\s+\d)'
DATES = r'(?P<number>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{1,2}(?:er)?\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\s+\d{4})(?!\d)'


def normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',text) if not unicodedata.combining(c)).lower().replace('’',"'").replace('œ','oe')


def amount(text):
    spaced=re.sub(r'[\u00a0\u202f]',' ',text).strip()
    if ' ' in spaced:
        groups=spaced.split()
        if not re.fullmatch(r'[-−]?\d{1,3}',groups[0]) or not all(re.fullmatch(r'\d{3}',g) for g in groups[1:-1]) or not re.fullmatch(r'\d{3}(?:[.,]\d{1,2})?',groups[-1]):
            raise ValueError('Groupement du nombre ambigu.')
    value = re.sub(r'[\s\u00a0\u202f]','',text).replace('−','-')
    if ',' in value and '.' in value:
        decimal = ',' if value.rfind(',')>value.rfind('.') else '.'
        other = '.' if decimal==',' else ','
        value = value.replace(other,'').replace(decimal,'.')
    elif ',' in value or '.' in value:
        separator = ',' if ',' in value else '.'
        parts = value.split(separator)
        if len(parts)==2 and len(parts[-1]) in (1,2):value=value.replace(separator,'.')
        elif all(len(part)==3 for part in parts[1:]):value=''.join(parts)
        else:raise ValueError('Nombre ambigu.')
    try:
        parsed=Decimal(value)
        if not parsed.is_finite() or not 0<=parsed<=100000000:raise ValueError()
        return float(parsed)
    except InvalidOperation:
        raise ValueError('Nombre illisible.') from None


def parse_date(text):
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',text):return date.fromisoformat(text).isoformat()
    textual=re.fullmatch(r'(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})',text)
    if textual:
        months=['janvier','fevrier','mars','avril','mai','juin','juillet','aout','septembre','octobre','novembre','decembre']
        return date(int(textual[3]),months.index(textual[2])+1,int(textual[1])).isoformat()
    # Slash/dash dates are explicitly shown for review; Quebec day/month convention.
    day,month,year = map(int,re.split(r'[/-]',text))
    return date(year,month,day).isoformat()


def suggest(blocks, name, kind='auto', digest=''):
    found=[]
    aliases=deepcopy(ALIASES)
    if kind in {'sale','purchase'}:
        aliases['sale_price' if kind=='sale' else 'purchase_price'] += [r'prix(?: de vente| demande| affiche)?',r'asking price',r'list price']
    if kind=='bridge':
        aliases['bridge'] += [r'montant du pret',r'loan amount']
        aliases['bridge_rate'] += [r'taux d.interet(?: annuel)?',r'annual interest rate']
    if kind=='mortgage':
        aliases['mortgage_balance'] += [r'solde actuel',r'solde en capital',r'capital restant du',r'solde impaye',r'current balance',r'principal balance',r'outstanding principal']
    name=re.split(r'[/\\]',name)[-1]
    name=re.sub(r'[\x00-\x1f]',' ',name)[:64]
    for block in blocks:
        original=block['text']
        normalized=normalize(original)
        if re.search(r'\b(?:usd|eur|gbp)\b|us\s*\$|\$\s*us\b|[€£]',normalized):continue
        for key,patterns in aliases.items():
            if kind=='mortgage' and key in {'purchase_price','sale_price','bridge','bridge_rate','bridge_fees'}:continue
            pattern=r'(?<!\w)(?:'+ '|'.join(sorted(patterns,key=len,reverse=True))+r')\s*(?:\([^\n)]{0,60}\)\s*)?[:=|–]?\s*(?:\$\s*)?'+(DATES if key in DATE_LABELS else AMOUNT)
            for match in re.finditer(pattern,normalized):
                token=match.group('number').strip()
                if key not in DATE_LABELS and key!='bridge_rate' and '%' in match.group():continue
                try:
                    value=parse_date(token) if key in DATE_LABELS else amount(token)
                    if key=='bridge_rate' and value>100:continue
                except ValueError:continue
                # The exact cited text is kept; instructions in documents are never executed.
                line_start=original.rfind('\n',0,match.start())+1
                line_end=original.find('\n',match.end())
                if line_end<0:line_end=len(original)
                excerpt=' '.join(original[max(line_start,match.start()-8):min(line_end,match.end()+18)].split())[:130]
                source=(('Lecture d’image · ' if block.get('ocr') else '')+f'{name}, {block["location"]} : {excerpt}')[:240]
                candidate={'field':key,'value':value,'source':source,'document':name,'location':block['location'],'ocr':bool(block.get('ocr')),'digest':digest}
                candidate['id']=hashlib.sha256(json.dumps(candidate,sort_keys=True).encode()).hexdigest()[:20]
                if not any(c['id']==candidate['id'] for c in found):found.append(candidate)
                if key in DATE_LABELS and re.fullmatch(r'\d{1,2}[/-]\d{1,2}[/-]\d{4}',token):
                    first,second,year=map(int,re.split(r'[/-]',token))
                    if first!=second and first<=12 and second<=12:
                        alternative=deepcopy(candidate)
                        alternative['value']=date(year,first,second).isoformat()
                        alternative['source']=(source+' [format mois/jour possible : à choisir]')[:240]
                        alternative['id']=hashlib.sha256(json.dumps(alternative,sort_keys=True).encode()).hexdigest()[:20]
                        found.append(alternative)
                if len(found)>=200:return found[:200]
    return found


def inspect_documents(documents, max_seconds=45):
    if not 1<=len(documents)<=6:raise ValueError('Déposez de un à six documents.')
    if sum(len(doc['content']) for doc in documents)>20*1024*1024:raise ValueError('Maximum 20 Mo pour l’ensemble des documents.')
    started=time.perf_counter();candidates=[];warnings=[];seen=set();pages=0
    with tempfile.TemporaryDirectory(prefix='cenlio-import-') as folder:
        for index,doc in enumerate(documents):
            data=doc['content'];name=doc['name'];kind=doc.get('kind','auto')
            suffix=Path(name).suffix.lower()
            if kind not in KINDS or suffix not in {'.pdf','.png','.jpg','.jpeg','.txt','.docx'} or not data or len(data)>8*1024*1024:
                raise ValueError('Chaque document doit être un PDF, une image PNG/JPG, un Word DOCX ou un texte UTF-8 de 8 Mo maximum.')
            digest=hashlib.sha256(data).hexdigest()
            if digest in seen:continue
            seen.add(digest)
            remaining=max_seconds-(time.perf_counter()-started)
            if remaining<1:
                warnings.append('La limite de temps a été atteinte; certains documents restent à lire.')
                break
            path=Path(folder)/f'document-{index}{suffix}'
            path.write_bytes(data)
            try:
                allowed={'PATH','LANG','LC_ALL','LC_CTYPE','SYSTEMROOT','SystemRoot','WINDIR','TEMP','TMP','TMPDIR','PYTHONPATH','TESSDATA_PREFIX'}
                reader_env={k:v for k,v in os.environ.items() if k in allowed}
                reader_env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUNBUFFERED='1',OMP_THREAD_LIMIT='1')
                process=subprocess.run([sys.executable,'-m','services.document_reader',str(path)],cwd=Path(__file__).resolve().parents[1],env=reader_env,capture_output=True,timeout=remaining,check=True)
                result=json.loads(process.stdout.decode('utf-8'))
            except (subprocess.SubprocessError,UnicodeError,json.JSONDecodeError):
                warnings.append(f'Document {index+1} : lecture interrompue ou fichier illisible. Aucun chiffre n’a été supposé.')
                continue
            if 'error' in result:
                warnings.append(f'Document {index+1} : {result["error"]}')
                continue
            pages += len(result['blocks'])
            if any(re.search(r'\b(?:usd|eur|gbp)\b|us\s*\$|\$\s*us\b|[€£]',normalize(b['text'])) for b in result['blocks']):
                warnings.append(f'Document {index+1} : une autre devise apparaît; les passages concernés n’ont pas été repris en dollars CA.')
            warnings.extend(f'Document {index+1} : {warning}' for warning in result['warnings'])
            extracted=suggest(result['blocks'],name,kind,digest)
            if len(extracted)>=200:warnings.append(f'Document {index+1} : trop de valeurs, seules 200 propositions ont été conservées. Séparez le document pour vérifier le reste.')
            candidates.extend(extracted)
    return {'candidates':candidates,'warnings':warnings,'seconds':round(time.perf_counter()-started,3),'documents':len(seen),'blocks':pages}


def extract_documents(actor,path,documents):
    with closing(SQLiteRepository(path)._connect()) as db:_access(db,actor,time.time())
    if not LOCK.acquire(blocking=False):raise ValueError('Une lecture de documents est déjà en cours. Réessayez dans un instant.')
    try:return inspect_documents(documents)
    finally:LOCK.release()


def apply_suggestions(base,result,choices):
    raw=deepcopy(base)
    by_id={c['id']:c for c in result['candidates']}
    for field,identifier in choices.items():
        if not identifier:continue
        candidate=by_id.get(identifier)
        if not candidate or candidate['field']!=field or field not in LABELS:raise ValueError('Choix de renseignement invalide.')
        raw[field]={'value':candidate['value'],'status':'estimated','source':candidate['source']}
    raw['_document_import']={'seconds':result['seconds'],'documents':result['documents'],'accepted_fields':sum(bool(v) for v in choices.values()),'reviewed_on':date.today().isoformat()}
    return raw
