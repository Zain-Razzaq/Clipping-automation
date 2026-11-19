"""A small, persistent corner face must survive vertical reframing."""
import unittest
from unittest.mock import patch

from pipeline.layout import choose_layout, select_webcam_region
from pipeline.media import MediaInfo


class WebcamLayoutTests(unittest.TestCase):
    def setUp(self):
        self.info = MediaInfo(40, 1920, 1080, 30, True)

    def test_persistent_small_corner_face_is_selected(self):
        frames = [[(1760 + i % 3 * 4, 64, 66, 72)] for i in range(10)]
        region = select_webcam_region(frames, self.info)
        self.assertIsNotNone(region)
        x, y, w, h = region
        self.assertLessEqual(x, 1760)
        self.assertLessEqual(y, 64)
        self.assertGreaterEqual(x + w, 1826)
        self.assertGreaterEqual(y + h, 136)
        self.assertLessEqual(x + w, 1920)
        self.assertLessEqual(y + h, 1080)
        self.assertLessEqual(w, 4 * 66)  # face stays legible in the inset

    def test_large_or_central_face_is_not_webcam(self):
        self.assertIsNone(select_webcam_region([[(800, 200, 260, 280)]] * 10, self.info))
        self.assertIsNone(select_webcam_region([[(850, 30, 60, 70)]] * 10, self.info))

    def test_persistent_side_face_is_selected(self):
        frames = [[(40, 500, 68, 70)]] * 10
        self.assertIsNotNone(select_webcam_region(frames, self.info))

    def test_intermittent_face_is_not_webcam(self):
        frames = [[(30, 30, 65, 72)]] * 3 + [[]] * 7
        self.assertIsNone(select_webcam_region(frames, self.info))

    def test_independent_webcam_toggle_keeps_game_and_adds_face_inset(self):
        region = select_webcam_region([[(1760, 64, 66, 72)]] * 10, self.info)
        with patch("pipeline.layout._detect_face_boxes") as detect:
            layout = choose_layout("game.mp4", 0, 8, self.info, "crop",
                                   show_webcam=True, webcam_region=region)
        detect.assert_not_called()
        self.assertEqual(layout.kind, "webcam_floating")
        self.assertIn("[cams]crop=", layout.filter)
        self.assertIn("[main][cam]overlay=", layout.filter)
        self.assertLess(layout.hook_y, layout.caption_y)

    def test_explicit_blur_does_not_detect_webcam(self):
        with patch("pipeline.layout._detect_face_boxes") as detect:
            layout = choose_layout("game.mp4", 0, 8, self.info, "blur")
        detect.assert_not_called()
        self.assertEqual(layout.kind, "blur")


if __name__ == "__main__":
    unittest.main()
