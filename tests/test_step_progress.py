"""Real per-step progress, without guessing a percentage for opaque work."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from worker.runner import _download


class DownloadProgressTests(unittest.TestCase):
    def test_two_stream_download_reports_combined_bytes_without_resetting(self):
        updates = []
        with tempfile.TemporaryDirectory() as work:
            with patch('yt_dlp.YoutubeDL') as ydl_class:
                ydl = ydl_class.return_value.__enter__.return_value
                formats = [
                    {'format_id': '299', 'filesize': 100, 'vcodec': 'avc1', 'acodec': 'none'},
                    {'format_id': '140', 'filesize': 50, 'vcodec': 'none', 'acodec': 'mp4a'},
                ]

                def extract(url, download):
                    if not download:
                        return {'requested_formats': formats, 'id': 'video'}
                    hook = ydl.add_progress_hook.call_args.args[0]
                    hook({'status': 'downloading', 'info_dict': {'format_id': '299'},
                          'downloaded_bytes': 40, 'total_bytes': 100})
                    hook({'status': 'finished', 'info_dict': {'format_id': '299'},
                          'downloaded_bytes': 100, 'total_bytes': 100})
                    hook({'status': 'downloading', 'info_dict': {'format_id': '140'},
                          'downloaded_bytes': 20, 'total_bytes': 50})
                    hook({'status': 'finished', 'info_dict': {'format_id': '140'},
                          'downloaded_bytes': 50, 'total_bytes': 50})
                    return {'id': 'video', 'ext': 'mp4'}

                ydl.extract_info.side_effect = extract
                ydl.prepare_filename.return_value = work + '/source.mp4'
                _download('https://example.com/video', work, metrics=lambda *args: updates.append(args))
        self.assertIn(('downloading', 40, 150, 'bytes', 'Downloading video'), updates)
        self.assertIn(('downloading', 120, 150, 'bytes', 'Downloading audio'), updates)
        self.assertEqual(updates[-1][:4], ('downloading', 150, 150, 'bytes'))


class PipelineProgressTests(unittest.TestCase):
    def test_pipeline_reports_audio_transcription_and_rendering_units(self):
        from pipeline.orchestrator import ClipOptions, process_video
        from pipeline.media import MediaInfo
        from pipeline.transcribe import TranscriptResult
        events = []
        highlight = SimpleNamespace(start=0.0, end=1.0)

        def extraction(source, out, progress=None):
            progress(30.0)

        def transcription(path, language=None, progress=None):
            progress(20.0, 60.0)
            return TranscriptResult([], [], 60.0, 'en')

        def render(*args, progress=None, webcam_region=None):
            self.assertIsNone(webcam_region)
            progress(0.5)
            return 'rendered'

        with tempfile.TemporaryDirectory() as folder, \
             patch('pipeline.orchestrator.media.probe', return_value=MediaInfo(60, 640, 360, 30, True)), \
             patch('pipeline.orchestrator.media.extract_audio', side_effect=extraction), \
             patch('pipeline.orchestrator.transcribe.transcribe', side_effect=transcription), \
             patch('pipeline.orchestrator.audio_analysis.loudness_curve', return_value=None), \
             patch('pipeline.orchestrator._cached_highlights', return_value=([highlight], 'builtin')), \
             patch('pipeline.orchestrator._render_one', side_effect=render):
            result = process_video('video.mp4', folder, folder + '/out', ClipOptions(),
                                   metrics=lambda *args: events.append(args))
        self.assertEqual(result.clips, ['rendered'])
        self.assertIn(('extracting_audio', 30.0, 60, 'seconds', 'Extracting audio'), events)
        self.assertIn(('transcribing', 20.0, 60.0, 'seconds', 'Transcribing speech'), events)
        self.assertIn(('rendering', 0.5, 1, 'clips', 'Rendering clip 1 of 1'), events)


class AudioAnalysisProgressTests(unittest.TestCase):
    def test_loudness_reports_two_actual_passes_over_audio_windows(self):
        import wave
        from pipeline.audio_analysis import loudness_curve
        with tempfile.TemporaryDirectory() as folder:
            wav = folder + '/tone.wav'
            with wave.open(wav, 'wb') as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(16000)
                file.writeframes(bytes(16000 * 2 * 2))
            updates = []
            curve = loudness_curve(wav, progress=lambda *args: updates.append(args))
        self.assertEqual(len(curve.db), 4)
        self.assertEqual(updates[-1], (8, 8, 'Comparing loudness'))
        self.assertIn((4, 8, 'Scanning audio'), updates)


class FfmpegProgressTests(unittest.TestCase):
    def test_reports_encoded_media_time_from_ffmpeg(self):
        from pipeline.media import run_ffmpeg
        with tempfile.TemporaryDirectory() as folder:
            out = folder + '/audio.wav'
            times = []
            run_ffmpeg(['-f', 'lavfi', '-i', 'anullsrc=r=16000:cl=mono',
                        '-t', '1', '-c:a', 'pcm_s16le', out], progress=times.append)
            self.assertTrue(__import__('os').path.exists(out))
            self.assertTrue(times)
            self.assertGreaterEqual(max(times), 0.9)


    def test_render_clip_passes_ffmpeg_media_time_to_progress(self):
        from pipeline.layout import _webcam
        from pipeline.media import MediaInfo
        from pipeline.render import render_clip
        info = MediaInfo(1, 640, 360, 30, False)
        times = []
        with tempfile.TemporaryDirectory() as folder, patch('pipeline.render.run_ffmpeg') as ffmpeg:
            render_clip(source='source.mp4', start=0, end=1, info=info,
                        layout=_webcam(info, (500, 10, 120, 68)), ass_text=None,
                        sfx=[], music_path=None, out_path=folder + '/out.mp4',
                        work_dir=folder + '/work', progress=times.append)
            ffmpeg.call_args.kwargs['progress'](0.5)
        self.assertEqual(times, [0.5])

    def test_audio_extraction_reports_real_elapsed_seconds(self):
        import subprocess
        from pipeline.media import extract_audio
        with tempfile.TemporaryDirectory() as folder:
            video = folder + '/input.mp4'
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi',
                            '-i', 'anullsrc=r=16000:cl=mono', '-t', '1', video], check=True)
            times = []
            extract_audio(video, folder + '/audio.wav', progress=times.append)
            self.assertGreaterEqual(max(times), 0.9)


class TranscriptionProgressTests(unittest.TestCase):
    def test_reports_transcribed_audio_time_from_real_segment_boundaries(self):
        from pipeline import transcribe
        segments = [SimpleNamespace(start=0, end=end, words=[SimpleNamespace(
            word='hello', start=end - 1, end=end)]) for end in (20, 60)]
        info = SimpleNamespace(duration=60, language='en')
        model = Mock()
        model.transcribe.return_value = (iter(segments), info)
        reported = []
        with patch('pipeline.transcribe._load_wav', return_value=[0]), \
             patch('pipeline.transcribe._get_model', return_value=model), \
             patch('pipeline.transcribe._detect_language', return_value=None):
            result = transcribe.transcribe('audio.wav', progress=lambda current, total: reported.append((current, total)))
        self.assertEqual(reported, [(20, 60), (60, 60)])
        self.assertEqual(len(result.words), 2)


if __name__ == '__main__':
    unittest.main()
