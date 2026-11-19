"""Job navigation: direct detail page and paginated list API."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.models import Base, Job


class JobPagesTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False},
                                    poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(self.engine)
        self.patch_session = patch('app.routers.jobs.SessionLocal', self.session)
        self.patch_session.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.patch_session.stop()
        self.engine.dispose()

    def test_job_detail_is_a_navigable_html_page_while_json_api_stays_json(self):
        with self.session() as db:
            db.add(Job(id='job-123', source_url='https://example.com/video', status='done'))
            db.commit()
        page = self.client.get('/job/job-123')
        self.assertEqual(page.status_code, 200)
        self.assertIn('text/html', page.headers['content-type'])
        self.assertIn('id="job-videos"', page.text)
        self.assertEqual(self.client.get('/jobs/job-123').json()['id'], 'job-123')

    def test_job_json_includes_hook_setting_for_details(self):
        with self.session() as db:
            db.add(Job(id='settings-job', hook_title=False, status='queued'))
            db.commit()
        self.assertIs(self.client.get('/jobs/settings-job').json()['hook_title'], False)

    def test_job_list_offset_exposes_every_page_without_repeating_rows(self):
        now = datetime(2026, 1, 1)
        with self.session() as db:
            for i in range(3):
                db.add(Job(id=f'job-{i}', created_at=now + timedelta(minutes=i), status='done'))
            db.commit()
        first = self.client.get('/jobs?limit=2&offset=0')
        second = self.client.get('/jobs?limit=2&offset=2')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual([job['id'] for job in first.json()], ['job-2', 'job-1'])
        self.assertEqual([job['id'] for job in second.json()], ['job-0'])


if __name__ == '__main__':
    unittest.main()
