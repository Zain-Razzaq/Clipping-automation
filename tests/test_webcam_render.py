"""Render a real clip to verify the webcam is visible beside the full frame."""
import os
import subprocess
import tempfile
import unittest

import cv2

from pipeline.layout import _webcam
from pipeline.media import MediaInfo, probe
from pipeline.render import render_clip


class WebcamRenderTests(unittest.TestCase):
    def test_webcam_and_main_content_survive_in_encoded_video(self):
        with tempfile.TemporaryDirectory() as temp:
            source = os.path.join(temp, "source.mp4")
            output = os.path.join(temp, "clip.mp4")
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                "-i", "color=c=blue:s=640x360:r=30:d=1",
                "-vf", "drawbox=x=500:y=10:w=120:h=68:color=red:t=fill",
                "-c:v", "libx264", source,
            ], check=True)
            info = probe(source)
            render_clip(source=source, start=0, end=1, info=info,
                        layout=_webcam(info, (500, 10, 120, 68)), ass_text=None,
                        sfx=[], music_path=None, out_path=output,
                        work_dir=os.path.join(temp, "work"))
            self.assertEqual((probe(output).width, probe(output).height), (1080, 1920))
            cap = cv2.VideoCapture(output)
            ok, frame = cap.read()
            cap.release()
            self.assertTrue(ok)
            # Webcam crop is red at bottom-left; main screen stays blue above.
            self.assertGreater(int(frame[1250, 300, 2]), 150)
            self.assertGreater(int(frame[700, 500, 0]), 150)


if __name__ == "__main__":
    unittest.main()
