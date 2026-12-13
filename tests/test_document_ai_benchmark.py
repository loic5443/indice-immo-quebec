import base64
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from scripts.document_ai_benchmark import run_benchmark, benchmark_folder
from tests.test_dossier_ai_groq import ENV


class BenchmarkTests(unittest.TestCase):
    def test_no_calls_without_explicit_job_and_free_provider(self):
        runner = Mock()
        run_benchmark(ENV, runner=runner)
        self.assertIsNone(benchmark_folder(dict(ENV,CENLIO_DOCUMENT_AI_BENCHMARK_JOB='../escape')))
        runner.assert_not_called()

    def test_fixed_fixtures_bounded_calls_private_env_and_one_shot(self):
        with tempfile.TemporaryDirectory() as root:
            env = dict(ENV,IMMORADAR_DATABASE_PATH=str(Path(root)/'test.db'),CENLIO_DOCUMENT_AI_BENCHMARK_JOB='test-fixtures',STRIPE_SECRET_KEY='never-forward')
            calls=[]
            def runner(cmd,**kwargs):
                self.assertNotIn('STRIPE_SECRET_KEY',kwargs['env'])
                self.assertNotIn('OPENAI_API_KEY',kwargs['env'])
                self.assertEqual(kwargs['timeout'],28)
                manifest=json.loads(Path(cmd[-1]).read_text(encoding='utf-8'))
                self.assertEqual(len(manifest['documents']),3)
                calls.append(manifest['profile'])
                return SimpleNamespace(stdout=json.dumps({'result':{'profile':manifest['profile'],'usage':{'total_tokens':2500}},'pdf':base64.b64encode(b'%PDF-test').decode()}).encode())
            wait=Mock()
            run_benchmark(env,runner=runner,wait=wait)
            self.assertEqual(calls,['renovation','expenses','supplier'])
            self.assertEqual(wait.call_count,2)
            report=(benchmark_folder(env)/'report.json').read_text(encoding='utf-8')
            self.assertNotIn('fictional-groq-key',report)
            self.assertIn('finished_at',json.loads(report))
            run_benchmark(env,runner=runner,wait=wait)
            self.assertEqual(len(calls),3)
