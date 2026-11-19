"""Job history survives refresh; queued and running jobs can be stopped."""
import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.models import Base, Job
from worker.worker import WorkerSettings, process_job


class JobApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.engine = create_engine('sqlite:///' + self.folder.name + '/jobs.db')
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(self.engine, expire_on_commit=False)
        self.db_patch = patch('app.routers.jobs.SessionLocal', self.session)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.folder.cleanup)
        app.state.arq = type('Queue', (), {'delete': AsyncMock()})()
        self.client = TestClient(app)

    def add_job(self, status='queued'):
        with self.session() as db:
            job = Job(source_url='https://example.com/one', status=status)
            db.add(job)
            db.commit()
            return job.id

    def test_step_metrics_are_exposed_for_each_job(self):
        job_id = self.add_job('downloading')
        with self.session() as db:
            job = db.get(Job, job_id)
            job.step_current = 2048
            job.step_total = 4096
            job.step_unit = 'bytes'
            job.step_detail = 'Downloading video stream'
            db.commit()
        job = self.client.get('/jobs/' + job_id).json()
        self.assertEqual(job['step_current'], 2048)
        self.assertEqual(job['step_total'], 4096)
        self.assertEqual(job['step_unit'], 'bytes')
        self.assertEqual(job['step_detail'], 'Downloading video stream')

    def test_history_can_be_loaded_on_a_new_page_visit(self):
        first = self.add_job('transcribing')
        second = self.add_job('queued')
        response = self.client.get('/jobs')
        self.assertEqual(response.status_code, 200)
        self.assertEqual({x['id'] for x in response.json()}, {first, second})

    def test_stop_queued_and_running_jobs_and_delete_queued_secret(self):
        for status in ('queued', 'transcribing'):
            job_id = self.add_job(status)
            response = self.client.post('/jobs/' + job_id + '/cancel')
            self.assertEqual(response.status_code, 200)
            expected = 'cancelled' if status == 'queued' else 'cancelling'
            self.assertEqual(response.json()['status'], expected)
            self.assertEqual(self.client.get('/jobs/' + job_id).json()['status'], expected)
            self.assertEqual(self.client.post('/jobs/' + job_id + '/cancel').json()['status'], expected)
            app.state.arq.delete.assert_any_await('claude-key:' + job_id)

    def test_worker_saves_measured_step_progress_and_clears_it_for_next_stage(self):
        job_id = self.add_job('queued')
        with self.session() as db:
            db.get(Job, job_id).source_key = 'uploads/source.mp4'
            db.commit()

        def processing(source, work_dir, out_dir, options, progress, metrics=None):
            progress('transcribing', 10)
            metrics('transcribing', 30, 60, 'seconds', 'Transcribing speech')
            with self.session() as db:
                job = db.get(Job, job_id)
                self.assertEqual((job.step_current, job.step_total, job.step_unit), (30, 60, 'seconds'))
                self.assertGreater(job.progress, 10)
            progress('finding_highlights', 35)
            with self.session() as db:
                job = db.get(Job, job_id)
                self.assertIsNone(job.step_current)
                self.assertIsNone(job.step_total)
            raise RuntimeError('test complete')

        with patch('worker.runner.SessionLocal', self.session), \
             patch('worker.runner.get_storage') as storage, \
             patch('worker.runner.process_video', side_effect=processing):
            storage.return_value.path_for.return_value = self.folder.name + '/source.mp4'
            from worker.runner import run_job
            with self.assertRaisesRegex(RuntimeError, 'test complete'):
                run_job(job_id)

    def test_cancel_request_survives_a_stale_progress_update(self):
        job_id = self.add_job('queued')
        with self.session() as db:
            job = db.get(Job, job_id)
            job.source_key = 'uploads/source.mp4'
            db.commit()

        def processing(source, work_dir, out_dir, options, progress, metrics=None):
            progress('analysing', 5)
            with self.session() as other:
                job = other.get(Job, job_id)
                job.cancel_requested = True
                job.status = 'cancelling'
                other.commit()
            progress('rendering', 45)  # must not overwrite the cancellation
            self.fail('processing continued after cancellation')

        with patch('worker.runner.SessionLocal', self.session), \
             patch('worker.runner.get_storage') as storage, \
             patch('worker.runner.process_video', side_effect=processing):
            storage.return_value.path_for.return_value = self.folder.name + '/source.mp4'
            from worker.runner import run_job
            run_job(job_id)
        with self.session() as db:
            self.assertEqual(db.get(Job, job_id).status, 'cancelled')

    def test_completed_jobs_cannot_be_cancelled(self):
        job_id = self.add_job('done')
        self.assertEqual(self.client.post('/jobs/' + job_id + '/cancel').status_code, 409)
        self.assertEqual(self.client.post('/jobs/missing/cancel').status_code, 404)


class WorkerCancellationTests(unittest.TestCase):
    def test_two_jobs_can_run_in_parallel(self):
        self.assertGreaterEqual(WorkerSettings.max_jobs, 2)
        self.assertEqual(WorkerSettings.max_tries, 1)

    def test_two_child_jobs_actually_overlap(self):
        async def scenario():
            from worker import worker
            with tempfile.TemporaryDirectory() as folder:
                marker = os.path.join(folder, 'events.txt')
                command = [sys.executable, '-c',
                           'import sys,time; p=sys.argv[1]; open(p,"a").write("start\\n"); '
                           'time.sleep(0.7); open(p,"a").write("end\\n")', marker]
                with patch.object(worker, '_job_state', return_value=('queued', False)), \
                     patch.object(worker, '_mark_failed'), \
                     patch.object(worker, '_job_command', return_value=command):
                    await asyncio.gather(process_job({}, 'one'), process_job({}, 'two'))
                with open(marker) as events:
                    self.assertEqual(events.read().splitlines(), ['start', 'start', 'end', 'end'])
        asyncio.run(scenario())

    def test_running_child_is_killed_when_cancel_is_requested(self):
        async def scenario():
            from worker import worker
            states = iter([('queued', False), ('rendering', True), ('cancelled', True)])
            with patch.object(worker, '_job_state', side_effect=lambda job_id: next(states)), \
                 patch.object(worker, '_mark_cancelled') as mark, \
                 patch.object(worker, '_job_command', return_value=[sys.executable, '-c', 'import time; time.sleep(60)']):
                await process_job({'redis': None}, 'test-job')
                mark.assert_called_once_with('test-job')
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
