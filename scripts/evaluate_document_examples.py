"""Free reader-only evaluation of fictional documents. Never calls an AI API."""
import argparse
import json
from pathlib import Path
import shutil
import time
from services.dossier_ai_examples import packs, archive
from services.dossier_ai_worker import read_documents
from services.dossier_ai import DossierAIError


def evaluate(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    report = {'scope': 'Lecture réelle des documents fictifs uniquement; aucun appel IA', 'api_calls': 0, 'ai_quality_measured': False, 'ai_latency_measured': False, 'ocr_available': bool(shutil.which('tesseract')), 'packs': {}}
    for profile, pack in packs().items():
        folder = output/profile
        folder.mkdir(exist_ok=True)
        (output/f'Cenlio-exemples-{profile}.zip').write_bytes(archive(profile))
        manifest = {'profile': profile, 'documents': []}
        for name, data in pack['documents']:
            target = folder/name
            target.write_bytes(data)
            manifest['documents'].append({'path': str(target), 'name': name})
        started = time.monotonic()
        try:
            blocks = read_documents(manifest)
            result = {'status': 'read', 'blocks': len(blocks), 'characters': sum(len(b['text']) for b in blocks), 'ocr_blocks': sum(bool(b['ocr']) for b in blocks)}
            anchors = {'renovation':['18 396,00', '20 120,63', '2027-02-08', '2027-02-15'], 'expenses':['FA-270114', 'FA-270115', 'RF-0082', '148,03'], 'supplier':['SF-2027-031', 'accueil@services-c.invalid', 'projets@services-c.invalid']}[profile]
            text = ' '.join(' '.join(b['text'].split()) for b in blocks)
            result['missing_source_anchors'] = [anchor for anchor in anchors if anchor not in text]
            # This extracted text is fictional, never a user document.
            (folder/'lecture-fictive.json').write_text(json.dumps(blocks, ensure_ascii=False, indent=2), encoding='utf-8')
        except DossierAIError as error:
            result = {'status': 'failed', 'error': str(error)}
        result['reader_seconds'] = round(time.monotonic()-started, 3)
        result['checks_not_ai_results'] = pack['checks']
        report['packs'][profile] = result
    (output/'evaluation-lecture.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    print(json.dumps(evaluate(parser.parse_args().output), ensure_ascii=False, indent=2))
