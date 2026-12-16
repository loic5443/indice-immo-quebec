import json
from unittest.mock import Mock
import unittest
from services.dossier_ai import configured, request_ai, provider_details, DossierAIError
from tests.test_dossier_ai import BLOCKS, candidate

ENV = {'CENLIO_DOCUMENT_AI_PROVIDER':'groq', 'CENLIO_DOCUMENT_AI_ENABLED':'1', 'CENLIO_DOCUMENT_AI_MODEL':'openai/gpt-oss-20b', 'CENLIO_GROQ_FREE_PLAN_CONFIRMED':'1', 'GROQ_API_KEY':'fictional-groq-key', 'OPENAI_API_KEY':'must-never-send'}


def response(status=200, finish='stop', content=None):
    answer = Mock(status_code=status, content=b'{}')
    answer.json.return_value = {'choices':[{'finish_reason':finish, 'message':{'content':content or json.dumps({'candidates':[candidate()]})}}]}
    return answer


class GroqProviderTests(unittest.TestCase):
    def test_schema_generation_failure_gets_only_one_same_provider_retry(self):
        failed=response(status=400)
        failed.json.return_value={'error':{'code':'json_validate_failed','failed_generation':'private-document-text'}}
        post=Mock(side_effect=[failed,response()])
        self.assertTrue(request_ai('expenses',BLOCKS,10,ENV,post)['candidates'])
        self.assertEqual(post.call_count,2)
        self.assertTrue(all(c.args[0]=='https://api.groq.com/openai/v1/chat/completions' for c in post.call_args_list))
        self.assertLessEqual(post.call_args.kwargs['timeout'],10)
        post=Mock(return_value=failed)
        with self.assertRaises(DossierAIError) as error:request_ai('expenses',BLOCKS,10,ENV,post)
        self.assertEqual(post.call_count,2)
        self.assertNotIn('private-document-text',str(error.exception))
        post=Mock(return_value=response(status=400))
        with self.assertRaises(DossierAIError):request_ai('expenses',BLOCKS,10,ENV,post)
        self.assertEqual(post.call_count,1)

    def test_requires_free_plan_confirmation_key_and_supported_model(self):
        self.assertTrue(configured(ENV))
        for key,value in [('GROQ_API_KEY',''), ('CENLIO_GROQ_FREE_PLAN_CONFIRMED','0'), ('CENLIO_DOCUMENT_AI_ENABLED','0'), ('CENLIO_DOCUMENT_AI_MODEL','other'), ('CENLIO_DOCUMENT_AI_PROVIDER','unknown')]:
            env = dict(ENV, **{key:value})
            self.assertFalse(configured(env))
            post = Mock()
            with self.assertRaises(DossierAIError): request_ai('expenses', BLOCKS, 10, env, post)
            post.assert_not_called()

    def test_real_groq_protocol_schema_sources_and_secret_isolation(self):
        post = Mock(return_value=response())
        result = request_ai('expenses', BLOCKS, 10, ENV, post)
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(post.call_args.args[0], 'https://api.groq.com/openai/v1/chat/completions')
        call = post.call_args.kwargs
        self.assertEqual(call['headers']['Authorization'], 'Bearer fictional-groq-key')
        self.assertNotIn('must-never-send', str(call))
        self.assertTrue(call['json']['response_format']['json_schema']['strict'])
        self.assertFalse(call['allow_redirects'])
        self.assertNotIn('tools', call['json'])
        self.assertEqual(provider_details(ENV)['name'], 'Groq')

    def test_quota_never_retries_or_falls_back_to_paid_openai(self):
        post = Mock(return_value=response(status=429))
        with self.assertRaisesRegex(DossierAIError, 'quota gratuit'):
            request_ai('expenses', BLOCKS, 10, ENV, post)
        self.assertEqual(post.call_count, 1)
        self.assertIn('groq.com', post.call_args.args[0])

    def test_records_actual_provider_usage_not_an_estimate(self):
        reply = response()
        reply.json.return_value['usage']={'prompt_tokens':1200,'completion_tokens':700,'total_tokens':1900,'untrusted':'ignore'}
        result = request_ai('expenses',BLOCKS,10,ENV,Mock(return_value=reply))
        self.assertEqual(result['usage'],{'prompt_tokens':1200,'completion_tokens':700,'total_tokens':1900})

    def test_truncation_invalid_json_and_fabrication_do_not_succeed(self):
        for answer in (response(finish='length'), response(content='bad json')):
            with self.assertRaises(DossierAIError): request_ai('expenses', BLOCKS, 10, ENV, Mock(return_value=answer))
        result = request_ai('expenses', BLOCKS, 10, ENV, Mock(return_value=response(content=json.dumps({'candidates':[candidate('999 $')]}))))
        self.assertEqual(result['candidates'], [])
        self.assertEqual(result['rejected'], 1)
