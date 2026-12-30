"""One preparation in a killable process; no unbounded provider retries."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from services.dossier_ai import DossierAIError, request_ai, report_pdf
from services.dossier_ai_service import MAX_CHARACTERS, MAX_PASSAGES


def read_documents(manifest, started=None):
    started = time.monotonic() if started is None else started
    blocks = []
    characters = 0
    for doc in manifest['documents']:
        remaining = min(9 - (time.monotonic() - started), 5)
        if remaining < .3:
            raise DossierAIError('Lecture trop longue pour le parcours rapide. Réduisez le nombre de pages ou fournissez du texte lisible.')
        allowed = {'PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR', 'PYTHONPATH', 'TESSDATA_PREFIX'}
        env = {k: v for k, v in os.environ.items() if k in allowed}
        env.update(PYTHONDONTWRITEBYTECODE='1', OMP_THREAD_LIMIT='1')
        try:
            read = subprocess.run([sys.executable, '-m', 'services.document_reader', doc['path']],
                                  env=env, capture_output=True, timeout=remaining, check=True)
            data = json.loads(read.stdout.decode('utf-8'))
        except Exception:
            raise DossierAIError('Un document n’a pas pu être lu dans le délai. Essayez un fichier plus simple.') from None
        if 'error' in data:
            if data['error'] == 'La lecture des images n’est pas disponible sur ce serveur.':
                raise DossierAIError('La reconnaissance des images n’est pas disponible sur ce serveur. Aucun envoi IA effectué. Fournissez un PDF contenant du texte ou activez le lecteur d’images.')
            raise DossierAIError('Un document est illisible ou protégé. Aucun envoi IA effectué.')
        # Do not silently omit pages then call the dossier complete.
        if data.get('warnings'):
            raise DossierAIError('Lecture partielle du document. Séparez-le ou fournissez une version lisible avant de lancer l’IA.')
        source_start = len(blocks)
        for block in data.get('blocks', []):
            if block['text'].strip():
                characters += len(block['text'])
                if characters > MAX_CHARACTERS or len(blocks) >= MAX_PASSAGES:
                    raise DossierAIError('Le parcours rapide accepte au maximum 24 000 caractères et 60 passages. Séparez ce dossier.')
                blocks.append({'id': len(blocks), 'document': doc['name'], 'location': block['location'],
                               'text': block['text'], 'ocr': bool(block.get('ocr'))})
        if len(blocks) == source_start:
            raise DossierAIError('Au moins un document ne contient aucun texte lisible. Aucun envoi IA effectué. Retirez-le ou fournissez une copie lisible.')
    if not blocks:
        raise DossierAIError('Aucun texte lisible. Aucun envoi IA effectué.')
    return blocks


def prepare(manifest):
    started = time.monotonic()
    blocks = read_documents(manifest, started)
    remaining = 26 - (time.monotonic() - started)
    if remaining < 2:
        raise DossierAIError('Le délai de préparation est insuffisant pour lancer l’IA.')
    diagnostics=[]
    if manifest.get('fictional_benchmark') is True:
        result=request_ai(manifest['profile'],blocks,remaining,diagnostics=diagnostics)
    else:
        result = request_ai(manifest['profile'], blocks, remaining)
    if not result['candidates']:
        raise DossierAIError('Aucun renseignement avec une source vérifiable n’a été repéré pour ce type de dossier. Aucun dossier n’a été produit.')
    if result.get('rejected',0)>=4 and len({c['field'] for c in result['candidates']})<2:
        raise DossierAIError('Trop de propositions IA sont sans preuve vérifiable. Aucun dossier utilisable n’est annoncé. Réessayez plus tard ou fournissez des documents plus simples.')
    result['source_documents']=[doc['name'] for doc in manifest['documents']]
    pdf = report_pdf(result)
    result['seconds'] = round(time.monotonic() - started, 3)
    result['documents'] = len(manifest['documents'])
    output={'result': result, 'pdf': base64.b64encode(pdf).decode('ascii')}
    if manifest.get('fictional_benchmark') is True:output['fixture_diagnostics']=diagnostics
    return output


def main():
    try:
        manifest = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
        result = prepare(manifest)
    except DossierAIError as error:
        result = {'error': str(error)}
    except Exception:
        result = {'error': 'La préparation a échoué. Aucun résultat n’a été validé.'}
    print(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
