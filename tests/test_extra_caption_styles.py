"""New presets must be usable by both the API and caption renderer."""
import os
import subprocess
import tempfile
import unittest

import cv2

from fastapi.testclient import TestClient

from app.main import app
from pipeline.captions.ass_builder import build_ass
from pipeline.captions.styles import FONT_FILES, STYLES
from pipeline.layout import choose_layout
from pipeline.media import has_libass, probe
from pipeline.render import render_clip
from pipeline.transcribe import Word

NEW_STYLES = {'cinematic', 'editorial', 'marker', 'terminal'}


class MoreCaptionStylesTests(unittest.TestCase):
    def test_new_styles_have_local_real_fonts_and_preview_metadata(self):
        data = TestClient(app).get('/options').json()
        self.assertTrue(NEW_STYLES <= set(data['caption_styles']))
        for name in NEW_STYLES:
            style = STYLES[name]
            preview = data['style_previews'][name]
            self.assertEqual(preview['font'], style.font)
            self.assertEqual(preview['highlight'], style.highlights[0])
            font_file = FONT_FILES[style.font]
            path = os.path.join('assets', 'fonts', font_file)
            with open(path, 'rb') as font:
                self.assertEqual(font.read(4), b'\x00\x01\x00\x00')
            self.assertEqual(TestClient(app).get(preview['font_url']).status_code, 200)

    def test_new_styles_build_real_ass_captions(self):
        words = [Word('Hello', 0.0, 0.5), Word('world', 0.5, 1.0)]
        for name in NEW_STYLES:
            with self.subTest(name=name):
                style = STYLES[name]
                ass = build_ass(words, 0, 1, style, 1300, captions=True)
                self.assertIn(f'Style: Caption,{style.font}', ass)
                self.assertIn('Dialogue:', ass)
                self.assertIn('HELLO' if style.uppercase else 'Hello', ass)
    @unittest.skipUnless(has_libass(), 'ffmpeg lacks libass on this host; tested inside Docker')
    def test_new_styles_draw_visible_captions_in_video(self):
        with tempfile.TemporaryDirectory() as temp:
            source = os.path.join(temp, 'source.mp4')
            subprocess.run(['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error',
                            '-f', 'lavfi', '-i', 'color=c=black:s=360x640:r=30:d=0.6',
                            '-c:v', 'mpeg4', source], check=True)
            info = probe(source)
            layout = choose_layout(source, 0, 0.6, info)
            words = [Word('HELLO', 0, 0.3), Word('WORLD', 0.3, 0.6)]
            for name in NEW_STYLES:
                with self.subTest(name=name):
                    out = os.path.join(temp, name + '.mp4')
                    ass = build_ass(words, 0, 0.6, STYLES[name], layout.caption_y)
                    render_clip(source=source, start=0, end=0.6, info=info,
                                layout=layout, ass_text=ass, sfx=[], music_path=None,
                                out_path=out, work_dir=os.path.join(temp, name))
                    cap = cv2.VideoCapture(out)
                    cap.set(cv2.CAP_PROP_POS_MSEC, 150)
                    ok, frame = cap.read()
                    cap.release()
                    self.assertTrue(ok)
                    self.assertGreater(int(frame[1100:1500, 150:930].max()), 25)


if __name__ == '__main__':
    unittest.main()
