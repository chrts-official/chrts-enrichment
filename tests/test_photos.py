import unittest

from enrich.photos import photo_from_channel_page


class PhotoFromChannelPage(unittest.TestCase):
    def test_og_image(self):
        html = '<meta property="og:image" content="https://yt3.googleusercontent.com/abc=s900-c-k-c0x00ffffff-no-rj">'
        self.assertEqual(
            photo_from_channel_page(html),
            "https://yt3.googleusercontent.com/abc=s900-c-k-c0x00ffffff-no-rj",
        )

    def test_unescapes_ampersands(self):
        html = '<link rel="image_src" href="https://yt3.ggpht.com/x?a=1&amp;b=2">'
        self.assertEqual(photo_from_channel_page(html), "https://yt3.ggpht.com/x?a=1&b=2")

    def test_missing_or_default(self):
        self.assertIsNone(photo_from_channel_page("<html></html>"))
        html = '<meta property="og:image" content="https://www.youtube.com/img/desktop/yt_1200.png">'
        self.assertIsNone(photo_from_channel_page(html))


if __name__ == "__main__":
    unittest.main()
