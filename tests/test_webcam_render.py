"""Encode both webcam compositions and verify their actual pixels."""
import os
import subprocess
import tempfile
import unittest

import cv2

from pipeline.layout import _webcam
from pipeline.media import MediaInfo, probe
from pipeline.render import render_clip


class WebcamRenderTests(unittest.TestCase):
    def test_encoded_floating_and_split_modes_have_full_gameplay_and_camera(self):
        with tempfile.TemporaryDirectory() as temp:
            source = os.path.join(temp, "source.mp4")
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                "-i", "color=c=blue:s=640x360:r=30:d=1",
                "-vf", "drawbox=x=500:y=10:w=120:h=68:color=red:t=fill",
                "-c:v", "libx264", source,
            ], check=True)
            info = probe(source)
            for mode, position, red_pixel, blue_pixel in (
                ("floating", "top", (400, 800), (100, 800)),
                ("split", "top", (300, 500), (1000, 500)),
                ("split", "bottom", (1600, 500), (300, 500)),
            ):
                with self.subTest(mode=mode, position=position):
                    output = os.path.join(temp, f"{mode}-{position}.mp4")
                    render_clip(source=source, start=0, end=1, info=info,
                                layout=_webcam(info, (500, 10, 120, 68),
                                               mode=mode, position=position), ass_text=None,
                                sfx=[], music_path=None, out_path=output,
                                work_dir=os.path.join(temp, f"work-{mode}-{position}"))
                    self.assertEqual((probe(output).width, probe(output).height), (1080, 1920))
                    cap = cv2.VideoCapture(output)
                    ok, frame = cap.read()
                    cap.release()
                    self.assertTrue(ok)
                    # Red is the extracted source webcam; blue is game, with
                    # no original camera or dark letterbox bars in game space.
                    self.assertGreater(int(frame[*red_pixel, 2]), 150)
                    self.assertGreater(int(frame[*blue_pixel, 0]), 150)
                    self.assertLess(int(frame[*blue_pixel, 2]), 80)


if __name__ == "__main__":
    unittest.main()
