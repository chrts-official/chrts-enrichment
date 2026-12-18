import json
import unittest

from enrich.socials import decide, handles, name_like, other_links, parse_channel_about, parse_feed_descriptions


class SocialsTest(unittest.TestCase):
    def test_handles(self):
        text = "Follow: https://www.instagram.com/ayg.official/ and instagram.com/p/xyz https%3A%2F%2Finstagram.com%2FJamesyBoy.dg"
        self.assertEqual(handles(text), ["ayg.official", "jamesyboy.dg"])

    def test_channel_about(self):
        data = {"onResponseReceivedEndpoints": [{"x": {"aboutChannelViewModel": {
            "description": "Booking: instagram.com/kamalkhatriofficial",
            "canonicalChannelUrl": "http://www.youtube.com/@KamalKhatriSinger",
            "links": [{"channelExternalLinkViewModel": {"title": {"content": "Instagram"}, "link": {"content": "instagram.com/kamalkhatriofficial"}}},
                      {"channelExternalLinkViewModel": {"title": {"content": "Spotify"}, "link": {"content": "open.spotify.com/artist/6pHAcvh8UqpRLxJ9ADu4JA?si=1"}}}]}}}]}
        html = "<script>var ytInitialData = " + json.dumps(data) + ";</script>"
        handle, links, desc = parse_channel_about(html)
        self.assertEqual(handle, "@KamalKhatriSinger")
        self.assertEqual(links[0], ("Instagram", "instagram.com/kamalkhatriofficial"))
        self.assertEqual(other_links(links)["spotify_id"], "6pHAcvh8UqpRLxJ9ADu4JA")
        self.assertIn("kamalkhatriofficial", desc)

    def test_feed(self):
        xml = "<entry><media:description>IG: instagram.com/the.laure &amp; more</media:description></entry>"
        self.assertEqual(parse_feed_descriptions(xml), ["IG: instagram.com/the.laure & more"])

    def test_name_like(self):
        self.assertTrue(name_like("the.laure", "Laure"))
        self.assertTrue(name_like("kalu_man01", "KALU MAN"))
        self.assertFalse(name_like("garage_entertainment_nepal", "Akash Khadka"))

    def test_decide(self):
        self.assertEqual(decide("AYG", ["ayg.official"], [], {}, ["ayg.official"])[:3], ("ayg.official", "youtube_links+spotify", "high"))
        self.assertEqual(decide("X", ["a"], [], {}, ["b"])[2], "check")
        self.assertEqual(decide("Jamesy", [], [], {}, ["jamesyboy.dg"])[2], "medium")
        self.assertEqual(decide("Rex", [], [], {"rexiiboii_": 7}, ["bandcalledrex"], "@rexiiboii")[2], "check")
        self.assertEqual(decide("K", ["k_one"], [], {"k_two": 12}, ["k_two"])[:3], ("k_two", "spotify", "check"))
        self.assertEqual(decide("Laure", [], [], {"the.laure": 5, "fuzzstudio": 1}, [])[:3], ("the.laure", "videos_name", "medium"))
        self.assertEqual(decide("Akash", [], [], {"label_x": 2, "label_y": 2}, [])[0], None)


if __name__ == "__main__":
    unittest.main()
