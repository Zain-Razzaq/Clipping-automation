"""Independent webcam preference and source-overlay regression tests."""
import os
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from types import SimpleNamespace

from app.main import app
from app.models import Base, Job
from pipeline.layout import choose_layout, detect_webcam_region
from pipeline.media import MediaInfo, probe


class WebcamOptionTests(unittest.TestCase):
    def setUp(self):
        self.info = MediaInfo(width=1920, height=1080, duration=70, fps=30, has_audio=False)
        self.region = (20, 404, 330, 330)

    def test_floating_fills_canvas_with_gameplay_and_overlays_corner_webcam(self):
        layout = choose_layout('game.mp4', 10, 20, self.info, 'crop',
                               show_webcam=True, webcam_region=self.region,
                               webcam_mode='floating')
        self.assertEqual(layout.kind, 'webcam_floating')
        self.assertIn('[fgs]crop=606:1080:656:0,scale=1080:1920', layout.filter)
        self.assertIn('[cams]crop=330:330:20:404', layout.filter)
        self.assertIn('[main][cam]overlay=676:350', layout.filter)
        self.assertNotIn('color=c=', layout.filter)
        self.assertNotIn('gblur=', layout.filter)

    def test_split_top_uses_35_percent_for_streamer_and_rest_for_gameplay(self):
        layout = choose_layout('game.mp4', 10, 20, self.info, 'crop',
                               show_webcam=True, webcam_region=self.region,
                               webcam_mode='split', webcam_position='top')
        self.assertEqual(layout.kind, 'webcam_split')
        self.assertIn('scale=1080:672', layout.filter)
        self.assertIn('scale=1080:1248', layout.filter)
        self.assertIn('[cam][main]vstack=inputs=2', layout.filter)
        self.assertNotIn('color=c=', layout.filter)
        self.assertNotIn('gblur=', layout.filter)
        self.assertGreater(layout.caption_y, 672)

    def test_split_bottom_reverses_panels_and_keeps_captions_in_gameplay(self):
        layout = choose_layout('game.mp4', 10, 20, self.info, 'crop',
                               show_webcam=True, webcam_region=self.region,
                               webcam_mode='split', webcam_position='bottom')
        self.assertIn('[main][cam]vstack=inputs=2', layout.filter)
        self.assertLess(layout.caption_y, 1248)

    def test_toggle_off_never_selects_webcam_even_with_auto_mode(self):
        with patch('pipeline.layout._detect_face_boxes', return_value=[[(20, 500, 80, 80)]] * 12):
            layout = choose_layout('game.mp4', 10, 20, self.info, 'auto',
                                   show_webcam=False)
        self.assertIn(layout.kind, {'crop', 'blur'})

    def test_undetected_webcam_keeps_center_crop_on_gameplay_not_side_face(self):
        with patch('pipeline.layout._detect_face_boxes', return_value=[[(20, 404, 60, 60)]] * 12):
            layout = choose_layout('game.mp4', 10, 20, self.info, 'crop',
                                   show_webcam=True, webcam_region=None)
        self.assertEqual(layout.kind, 'crop')
        self.assertIn("x='657.0'", layout.filter)

    def test_webcam_is_not_separated_in_auto_or_full_frame_blur(self):
        with patch('pipeline.layout._detect_face_boxes', return_value=[]):
            auto = choose_layout('game.mp4', 10, 20, self.info, 'auto',
                                 show_webcam=True, webcam_region=self.region)
        blur = choose_layout('game.mp4', 10, 20, self.info, 'blur',
                             show_webcam=True, webcam_region=self.region)
        self.assertIn(auto.kind, {'crop', 'blur', 'fit'})
        self.assertEqual(blur.kind, 'blur')

    def test_floating_corner_moves_above_gameplay_when_no_hook_title(self):
        layout = choose_layout('game.mp4', 10, 20, self.info, 'crop',
                               show_webcam=True, webcam_region=self.region, has_hook=False,
                               webcam_mode='floating')
        self.assertEqual(layout.kind, 'webcam_floating')
        self.assertIn('[main][cam]overlay=676:32', layout.filter)

    def test_detects_square_border_in_source_without_cropping_gameplay(self):
        with tempfile.TemporaryDirectory() as temp:
            source = os.path.join(temp, 'source.mp4')
            subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error',
                            '-f', 'lavfi', '-i', 'color=c=blue:s=640x360:r=24:d=3',
                            '-vf', 'drawbox=x=8:y=135:w=112:h=112:color=red:t=4',
                            '-c:v', 'libx264', source], check=True)
            region = detect_webcam_region(source, [(0, 1), (1, 2.8)], probe(source))
        self.assertIsNotNone(region)
        x, y, w, h = region
        self.assertLess(abs(x - 8), 6)
        self.assertLess(abs(y - 135), 6)
        self.assertLess(abs(w - 112), 8)
        self.assertLess(abs(h - 112), 8)

    def test_single_rectangle_in_one_frame_is_not_a_streamer(self):
        with tempfile.TemporaryDirectory() as temp:
            source = os.path.join(temp, 'source.mp4')
            subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error',
                            '-f', 'lavfi', '-i', 'color=c=blue:s=640x360:r=24:d=3',
                            '-c:v', 'libx264', source], check=True)
            self.assertIsNone(detect_webcam_region(source, [(0, 1), (1, 2.8)], probe(source)))

    def test_actual_source_finds_the_overlay_in_the_reported_failure(self):
        source = 'storage/work/87233669-8822-4e19-841b-469cd4492c48/source.mp4'
        if not os.path.isfile(source):
            self.skipTest('Completed-job source video is not present')
        region = detect_webcam_region(source, [(1185.69, 1216.78), (3298.52, 3330.98)], probe(source))
        self.assertIsNotNone(region)
        x, y, w, h = region
        self.assertLess(x, 40)
        self.assertLess(abs(y - 406), 35)
        self.assertLess(abs(w - 330), 40)
        self.assertLess(abs(h - 330), 40)


class WebcamPipelineTests(unittest.TestCase):
    def test_one_detected_source_crop_is_used_across_every_selected_clip(self):
        from pipeline.orchestrator import ClipOptions, process_video
        info = MediaInfo(width=1920, height=1080, duration=70, fps=30, has_audio=False)
        highlights = [SimpleNamespace(start=3, end=12), SimpleNamespace(start=20, end=30)]
        with tempfile.TemporaryDirectory() as folder, \
             patch('pipeline.orchestrator.media.probe', return_value=info), \
             patch('pipeline.orchestrator._cached_highlights', return_value=(highlights, 'builtin')), \
             patch('pipeline.orchestrator.detect_webcam_region', return_value=(20, 404, 330, 330)) as detect, \
             patch('pipeline.orchestrator._render_one') as render:
            result = process_video('source.mp4', folder, folder + '/out',
                                   ClipOptions(webcam=True, layout='crop'))
        detect.assert_called_once_with('source.mp4', [(3, 12), (20, 30)], info)
        self.assertEqual(render.call_count, 2)
        self.assertEqual([call.kwargs['webcam_region'] for call in render.call_args_list],
                         [(20, 404, 330, 330)] * 2)
        self.assertEqual(result.warnings[0], 'Source has no audio: no captions or highlight detection possible.')

    def test_missing_camera_is_reported_and_selected_crop_is_kept(self):
        from pipeline.orchestrator import ClipOptions, process_video
        info = MediaInfo(width=1920, height=1080, duration=70, fps=30, has_audio=False)
        highlights = [SimpleNamespace(start=3, end=12)]
        with tempfile.TemporaryDirectory() as folder, \
             patch('pipeline.orchestrator.media.probe', return_value=info), \
             patch('pipeline.orchestrator._cached_highlights', return_value=(highlights, 'builtin')), \
             patch('pipeline.orchestrator.detect_webcam_region', return_value=None), \
             patch('pipeline.orchestrator._render_one') as render:
            result = process_video('source.mp4', folder, folder + '/out',
                                   ClipOptions(webcam=True, layout='crop'))
        self.assertTrue(any('webcam' in warning.lower() for warning in result.warnings))
        self.assertIsNone(render.call_args.kwargs['webcam_region'])


class WebcamJobApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.engine = create_engine('sqlite:///' + self.folder.name + '/webcam.db')
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(self.engine, expire_on_commit=False)
        self.db_patch = patch('app.routers.jobs.SessionLocal', self.session)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.folder.cleanup)
        app.state.arq = type('Queue', (), {'enqueue_job': AsyncMock(), 'delete': AsyncMock()})()
        self.client = TestClient(app)

    def test_rejects_webcam_toggle_in_non_crop_framing(self):
        for framing in ('auto', 'blur'):
            response = self.client.post('/jobs', data={
                'source_url': 'https://example.com/stream', 'layout': framing, 'webcam': 'true',
            })
            self.assertEqual(response.status_code, 400)
            self.assertIn('crop', response.json()['detail'].lower())
        with self.session() as db:
            self.assertEqual(db.query(Job).count(), 0)

    def test_webcam_switch_persists_and_reaches_worker_for_crop(self):
        response = self.client.post('/jobs', data={
            'source_url': 'https://example.com/stream', 'layout': 'crop', 'webcam': 'true',
            'webcam_mode': 'split', 'webcam_position': 'bottom',
        })
        self.assertEqual(response.status_code, 200, response.text)
        job_id = response.json()['job_id']
        with self.session() as db:
            job = db.get(Job, job_id)
            self.assertTrue(job.want_webcam)
            self.assertEqual((job.webcam_mode, job.webcam_position), ('split', 'bottom'))
            job.source_key = 'uploads/source.mp4'
            db.commit()
        data = self.client.get('/jobs/' + job_id).json()
        self.assertTrue(data['want_webcam'])
        self.assertEqual((data['webcam_mode'], data['webcam_position']), ('split', 'bottom'))
        self.assertEqual(data['layout'], 'crop')

        def inspect_options(source, work_dir, out_dir, options, progress, metrics=None):
            self.assertTrue(options.webcam)
            self.assertEqual((options.webcam_mode, options.webcam_position), ('split', 'bottom'))
            self.assertEqual(options.layout, 'crop')
            raise RuntimeError('options checked')

        with patch('worker.runner.SessionLocal', self.session), \
             patch('worker.runner.get_storage') as storage, \
             patch('worker.runner.process_video', side_effect=inspect_options):
            storage.return_value.path_for.return_value = self.folder.name + '/source.mp4'
            from worker.runner import run_job
            with self.assertRaisesRegex(RuntimeError, 'options checked'):
                run_job(job_id)

    def test_existing_database_gets_webcam_column_without_dropping_jobs(self):
        from app.models import _add_missing_columns
        with self.session() as db:
            db.add(Job(source_url='https://example.com/old'))
            db.commit()
        with self.engine.begin() as conn:
            conn.exec_driver_sql('ALTER TABLE jobs DROP COLUMN want_webcam')
            conn.exec_driver_sql('ALTER TABLE jobs DROP COLUMN webcam_mode')
            conn.exec_driver_sql('ALTER TABLE jobs DROP COLUMN webcam_position')
        with patch('app.models.engine', self.engine):
            _add_missing_columns()
        columns = {c['name'] for c in inspect(self.engine).get_columns('jobs')}
        self.assertTrue({'want_webcam', 'webcam_mode', 'webcam_position'} <= columns)
        with self.session() as db:
            self.assertEqual(db.query(Job).count(), 1)

    def test_existing_null_job_reports_webcam_off(self):
        with self.session() as db:
            job = Job(source_url='https://example.com/old', want_webcam=None)
            db.add(job)
            db.commit()
            job_id = job.id
        with self.engine.begin() as conn:
            conn.exec_driver_sql('UPDATE jobs SET want_webcam=NULL, webcam_mode=NULL, webcam_position=NULL WHERE id=?', (job_id,))
        legacy = self.client.get('/jobs/' + job_id).json()
        self.assertIs(legacy['want_webcam'], False)
        self.assertEqual((legacy['webcam_mode'], legacy['webcam_position']), ('floating', 'top'))

    def test_webcam_switch_defaults_off_for_old_and_new_jobs(self):
        response = self.client.post('/jobs', data={'source_url': 'https://example.com/stream'})
        self.assertEqual(response.status_code, 200)
        job = self.client.get('/jobs/' + response.json()['job_id']).json()
        self.assertFalse(job['want_webcam'])
        self.assertEqual((job['webcam_mode'], job['webcam_position']), ('floating', 'top'))

    def test_rejects_invalid_camera_style_or_split_position(self):
        for field, value in (('webcam_mode', 'third-mode'), ('webcam_position', 'center')):
            response = self.client.post('/jobs', data={
                'source_url': 'https://example.com/stream', 'layout': 'crop',
                'webcam': 'true', field: value,
            })
            self.assertEqual(response.status_code, 400)
        with self.session() as db:
            self.assertEqual(db.query(Job).count(), 0)


class WebcamCliTests(unittest.TestCase):
    def test_cli_webcam_flag_is_independent_of_layout(self):
        from scripts.clip_file import main
        import sys
        result = SimpleNamespace(clips=[], warnings=[], llm_used='builtin')
        with patch.object(sys, 'argv', ['clip_file', 'video.mp4', '--layout', 'crop', '--webcam']), \
             patch('scripts.clip_file.process_video', return_value=result) as process:
            main()
        self.assertEqual(process.call_args.args[3].layout, 'crop')
        self.assertTrue(process.call_args.args[3].webcam)


    def test_cli_passes_split_position_separately_from_crop_framing(self):
        from scripts.clip_file import main
        import sys
        result = SimpleNamespace(clips=[], warnings=[], llm_used='builtin')
        with patch.object(sys, 'argv', ['clip_file', 'video.mp4', '--layout', 'crop', '--webcam',
                                        '--webcam-mode', 'split', '--webcam-position', 'bottom']), \
             patch('scripts.clip_file.process_video', return_value=result) as process:
            main()
        opts = process.call_args.args[3]
        self.assertEqual((opts.layout, opts.webcam, opts.webcam_mode, opts.webcam_position),
                         ('crop', True, 'split', 'bottom'))

    def test_cli_rejects_webcam_with_full_frame_framing(self):
        from scripts.clip_file import main
        import sys
        with patch.object(sys, 'argv', ['clip_file', 'video.mp4', '--layout', 'blur', '--webcam']):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
