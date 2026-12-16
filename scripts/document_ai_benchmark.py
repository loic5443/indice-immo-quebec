"""One authorized run on bundled FICTIONAL files, never on customer documents."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from services.dossier_ai import configured, provider_details


def benchmark_folder(env):
    job = env.get('CENLIO_DOCUMENT_AI_BENCHMARK_JOB','')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,60}', job):
        return None
    return Path(env['IMMORADAR_DATABASE_PATH']).parent/'document-ai-benchmarks'/job


def run_benchmark(env, *, runner=None, wait=None):
    env = dict(env)
    folder = benchmark_folder(env)
    if folder is None or not configured(env) or provider_details(env)['id'] != 'groq':
        return
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        # Reserve once on the persistent disk, before any provider call.
        with (folder/'started').open('x') as marker:
            marker.write(datetime.now(timezone.utc).isoformat())
    except FileExistsError:
        # Existing fixtures may receive a layout correction without another API
        # call. Never touch customer dossiers or recalculate recorded timings.
        try:
            report=json.loads((folder/'report.json').read_text(encoding='utf-8'))
            if report.get('scope')=='Documents fictifs fournis par Cenlio uniquement' and report.get('pdf_layout_version')!=2:
                from services.dossier_ai import report_pdf
                for profile,case in report.get('cases',{}).items():
                    if profile in {'renovation','expenses','supplier'} and case.get('status')=='prepared':
                        (folder/(profile+'.pdf')).write_bytes(report_pdf(case['result']))
                report['pdf_layout_version']=2
                temporary=folder/'layout-report.tmp'
                temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                temporary.replace(folder/'report.json')
        except (OSError,ValueError,KeyError):
            pass
        return
    from services.dossier_ai_examples import packs
    report = {'job':folder.name, 'provider':'groq', 'model':env['CENLIO_DOCUMENT_AI_MODEL'],
              'started_at':datetime.now(timezone.utc).isoformat(), 'scope':'Documents fictifs fournis par Cenlio uniquement',
              'free_plan_confirmed':True, 'api_calls_planned':3, 'cases':{}}
    def save():
        target = folder/'report.json'
        temporary = folder/'report.tmp'
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(target)
    save()
    allowed = {'PATH','LANG','LC_ALL','SYSTEMROOT','SystemRoot','WINDIR','TEMP','TMP','TMPDIR','PYTHONPATH','TESSDATA_PREFIX',
               'GROQ_API_KEY','CENLIO_DOCUMENT_AI_ENABLED','CENLIO_DOCUMENT_AI_MODEL','CENLIO_DOCUMENT_AI_PROVIDER','CENLIO_GROQ_FREE_PLAN_CONFIRMED'}
    worker_env = {k:v for k,v in env.items() if k in allowed}
    worker_env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1', OMP_THREAD_LIMIT='1')
    run = subprocess.run if runner is None else runner
    sleep = time.sleep if wait is None else wait
    requested=env.get('CENLIO_DOCUMENT_AI_BENCHMARK_PROFILES','renovation,expenses,supplier').split(',')
    cases=[(profile,pack) for profile,pack in packs().items() if profile in requested]
    report['api_calls_planned']=len(cases)
    for index,(profile,pack) in enumerate(cases):
        if index:
            sleep(66)  # Free TPM quota: no automatic retry or parallel requests.
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix='cenlio-fictional-ai-') as temp:
                manifest = {'profile':profile, 'documents':[], 'fictional_benchmark':True}
                for name,content in pack['documents']:
                    target = Path(temp)/name
                    target.write_bytes(content)
                    manifest['documents'].append({'path':str(target),'name':name})
                source = Path(temp)/'manifest.json'
                source.write_text(json.dumps(manifest),encoding='utf-8')
                response = run([sys.executable,'-m','services.dossier_ai_worker',str(source)], cwd=Path(__file__).resolve().parents[1],
                               env=worker_env, capture_output=True, timeout=28, check=True)
                data = json.loads(response.stdout.decode('utf-8'))
            elapsed = round(time.monotonic()-started,3)
            if data.get('error'):
                report['cases'][profile] = {'status':'failed','seconds':elapsed,'error':data['error']}
            else:
                pdf = base64.b64decode(data['pdf'],validate=True)
                if not pdf.startswith(b'%PDF') or data['result']['profile'] != profile:
                    raise ValueError('Invalid output')
                (folder/(profile+'.pdf')).write_bytes(pdf)
                report['cases'][profile] = {'status':'prepared','seconds':elapsed,'result':data['result']}
                if data.get('fixture_diagnostics'):report['cases'][profile]['fixture_diagnostics']=data['fixture_diagnostics']
        except Exception:
            report['cases'][profile] = {'status':'failed','seconds':round(time.monotonic()-started,3),'error':'Essai interrompu ou délai dépassé; aucun résultat validé.'}
        save()
        case = report['cases'][profile]
        # Only timing/status/usage from fictional fixtures reach logs; never keys or inputs.
        print('CENLIO_DOCUMENT_AI_BENCHMARK '+json.dumps({'job':folder.name,'profile':profile,'status':case['status'],'seconds':case['seconds'],
              'usage':case.get('result',{}).get('usage',{}),'error':case.get('error')}),flush=True)
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    save()
