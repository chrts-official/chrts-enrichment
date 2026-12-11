import unittest

from enrich.credits_text import parse_description, parse_spotify_dialog
from enrich.lyrics_text import lyrics_from_description

SPOTIFY = """Credits
Kali Kali
Artist
ST MAN

Main Artist

Follow
yung22

Main Artist

Follow
Composition and lyrics
Arjun Tamang

Composer • Lyricist

Sangam Theeng

Composer • Lyricist

Production & Engineering
Bomjan Dai

Producer

Sources
ST Man
Report error"""


class Spotify(unittest.TestCase):
    def test_dialog(self):
        got = parse_spotify_dialog(SPOTIFY).export()
        self.assertEqual(got["songwriting"], ["Arjun Tamang (lyrics, music)", "Sangam Theeng (lyrics, music)"])
        self.assertEqual(got["production"], ["Bomjan Dai"])
        self.assertNotIn("engineering", got)
        self.assertNotIn("ST MAN", str(got))


class YouTube(unittest.TestCase):
    def test_typical(self):
        got = parse_description("""Song: Jaba Chhutyo Maya
Lyrics: Upendra Dahal
Music & Arrangement: Ram Krishna Thapa
Producer - Laxmi Dahal, Puspa Dahal
Mix & Master: Narendra Biyogi
Recorded at: Binod Studio
Video Director: Someone Else
Vocal: Shiva Pariyar
Subscribe: https://youtube.com/xyz""").export()
        self.assertEqual(got["songwriting"], ["Upendra Dahal (lyrics)", "Ram Krishna Thapa (music)"])
        self.assertIn("Ram Krishna Thapa (arranger)", got["production"])
        self.assertIn("Laxmi Dahal", got["production"])
        self.assertIn("Narendra Biyogi (master, mix)", got["engineering"])
        self.assertNotIn("Someone Else", str(got))
        self.assertNotIn("Shiva Pariyar", str(got))

    def test_by_lines(self):
        got = parse_description("Produced by Yogeshbeats\nMixed and mastered by pozod").export()
        self.assertEqual(got["production"], ["Yogeshbeats"])
        self.assertEqual(got["engineering"], ["pozod (master, mix)"])

    def test_music_producer(self):
        self.assertEqual(parse_description("Music Producer: SNJV").export(), {"production": ["SNJV"]})

    def test_nothing(self):
        self.assertFalse(parse_description("Stream now!\nFollow @x"))


class Lyrics(unittest.TestCase):
    def test_header_block(self):
        desc = "New song out now\nLyrics:\n" + "\n".join(f"line {i} of the song" for i in range(12)) + "\n\nhttps://x.y"
        self.assertTrue(lyrics_from_description(desc).startswith("line 0"))

    def test_no_lyrics(self):
        self.assertIsNone(lyrics_from_description("Lyrics: Someone\nMusic: Other\nSubscribe https://a"))


if __name__ == "__main__":
    unittest.main()


class YouTubeHtml(unittest.TestCase):
    def test_short_description(self):
        from enrich.youtube import _from_html
        html = 'x "shortDescription":"Lyrics: A\\nMusic: B \\"C\\"","isCrawlable":true'
        self.assertEqual(_from_html(html), 'Lyrics: A\nMusic: B "C"')
