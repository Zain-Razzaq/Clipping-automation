import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

from app.main import app


class ClaudeConnectionTests(unittest.TestCase):
    def test_verify_key_without_spending_model_tokens(self):
        with patch('app.claude_keys.requests.get', return_value=SimpleNamespace(status_code=200)) as get:
            res = TestClient(app, base_url='http://localhost').post('/claude/verify', json={'api_key': 'sk-ant-test-secret'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'connected': True})
        self.assertNotIn('sk-ant-test-secret', res.text)
        self.assertIn('no-store', res.headers['cache-control'])
        self.assertEqual(get.call_args.kwargs['headers']['x-api-key'], 'sk-ant-test-secret')

    def test_invalid_key_does_not_echo_secret(self):
        with patch('app.claude_keys.requests.get', return_value=SimpleNamespace(status_code=401)):
            res = TestClient(app, base_url='http://localhost').post('/claude/verify', json={'api_key': 'sk-ant-test-secret'})
        self.assertEqual(res.status_code, 401)
        self.assertNotIn('sk-ant-test-secret', res.text)

    def test_remote_plain_http_refuses_secret(self):
        res = TestClient(app, base_url='http://clipper.example').post(
            '/claude/verify', json={'api_key': 'sk-ant-test-secret'})
        self.assertEqual(res.status_code, 403)

    def test_job_stores_key_only_in_short_lived_redis_slot(self):
        fake_db = Mock()
        fake_db.__enter__ = Mock(return_value=fake_db)
        fake_db.__exit__ = Mock(return_value=False)
        def save_job(job):
            job.id = 'job-one'
            job.status = 'queued'
        fake_db.add.side_effect = save_job
        queue = Mock()
        queue.set = AsyncMock()
        queue.enqueue_job = AsyncMock()
        app.state.arq = queue
        with patch('app.routers.jobs.SessionLocal', return_value=fake_db):
            with patch('app.routers.jobs.verify_api_key'):
                res = TestClient(app, base_url='http://localhost').post('/jobs', data={
                    'source_url': 'https://example.com/video.mp4', 'llm': 'anthropic_api',
                    'anthropic_api_key': 'sk-ant-user-one',
                })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['job_id'], 'job-one')
        queue.set.assert_awaited_once_with('claude-key:job-one', 'sk-ant-user-one', ex=86400)
        job = fake_db.add.call_args.args[0]
        self.assertTrue(job.api_key_required)
        self.assertNotIn('sk-ant-user-one', repr(job))

    def test_missing_job_key_cannot_fall_back_to_a_shared_account(self):
        from worker.runner import run_job
        fake_db = Mock()
        fake_db.__enter__ = Mock(return_value=fake_db)
        fake_db.__exit__ = Mock(return_value=False)
        job = SimpleNamespace(id='job-one', api_key_required=True, status='queued', error=None, cancel_requested=False)
        fake_db.get.return_value = job
        with patch('worker.runner.SessionLocal', return_value=fake_db):
            with patch('worker.runner.get_storage'):
                with self.assertRaisesRegex(RuntimeError, 'expired'):
                    run_job('job-one', None)
        self.assertEqual(job.status, 'failed')

    def test_worker_claims_key_in_child_not_in_queue_process(self):
        from worker.job_process import main
        fake_redis = Mock()
        fake_redis.__enter__ = Mock(return_value=fake_redis)
        fake_redis.__exit__ = Mock(return_value=False)
        fake_redis.getdel.return_value = b'dummy-test-key'
        with patch('worker.job_process.Redis.from_url', return_value=fake_redis):
            with patch('worker.job_process.run_job') as run:
                main('job-one')
        fake_redis.getdel.assert_called_once_with('claude-key:job-one')
        run.assert_called_once_with('job-one', 'dummy-test-key')

    def test_picker_uses_end_users_key_instead_of_server_key(self):
        from pipeline.highlights.llm import ask_llm
        with patch('pipeline.highlights.llm._anthropic_api', return_value={'clips': []}) as api:
            ask_llm('anthropic_api', 'instructions', 'transcript', api_key='sk-ant-user-one')
        api.assert_called_once_with('instructions', 'transcript', api_key='sk-ant-user-one')

    def test_key_overrides_server_provider_detection_for_just_this_job(self):
        from pipeline.orchestrator import ClipOptions, _cached_highlights
        opts = ClipOptions(llm='anthropic_api', api_key='sk-ant-user-one')
        with patch('pipeline.orchestrator.find_highlights', return_value=([], 'anthropic_api')) as find:
            with patch('pipeline.orchestrator.resolve', side_effect=AssertionError('global login used')):
                with __import__('tempfile').TemporaryDirectory() as folder:
                    _cached_highlights(folder, None, None, opts, [])
        self.assertEqual(find.call_args.args[4], 'anthropic_api')
        self.assertEqual(find.call_args.kwargs['api_key'], 'sk-ant-user-one')


if __name__ == '__main__':
    unittest.main()
