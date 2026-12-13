"""Linux build smoke check: real text + OCR, no API, no account/database writes."""
import json
from pathlib import Path
import tempfile
from scripts.evaluate_document_examples import evaluate


def verify():
    with tempfile.TemporaryDirectory(prefix='cenlio-fictional-check-') as folder:
        report = evaluate(folder)
    for profile, result in report['packs'].items():
        if result['status'] != 'read' or result.get('missing_source_anchors'):
            raise RuntimeError(f'Fictional reader check failed for {profile}: {result}')
    if not report['packs']['expenses']['ocr_blocks']:
        raise RuntimeError('Receipt OCR was not exercised.')
    report['measurement_environment'] = 'Construction du serveur Linux; lecture seule, pas un délai IA ni une mesure sur le serveur en charge.'
    target = Path(__file__).resolve().parents[1]/'deployment'/'document_examples_readiness.json'
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))


if __name__ == '__main__': verify()
