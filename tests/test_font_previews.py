import unittest

from fastapi.testclient import TestClient

from app.main import app


class FontPreviewTests(unittest.TestCase):
    def test_options_expose_real_font_preview_metadata(self):
        response = TestClient(app).get('/options')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data['caption_styles']), set(data['style_previews']))
        for style in data['caption_styles']:
            preview = data['style_previews'][style]
            self.assertTrue(preview['font_url'].startswith('/fonts/'))
            self.assertTrue(preview['font'])
            self.assertTrue(preview['highlight'].startswith('#'))

    def test_font_files_are_served_to_browser(self):
        response = TestClient(app).get('/fonts/Montserrat-Black.ttf')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\x00\x01\x00\x00'))


if __name__ == '__main__':
    unittest.main()
