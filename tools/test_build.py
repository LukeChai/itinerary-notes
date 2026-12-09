import unittest
from datetime import date

from tools import build


class TestHelpers(unittest.TestCase):
    def test_split_title_uses_last_comma(self):
        t = "Itinerary&Tally(Italy/Switzerland/Czech Republic, 2017/4/29-2017/5/15)"
        self.assertEqual(
            build.split_title(t),
            ("Italy/Switzerland/Czech Republic", "2017/4/29-2017/5/15"))

    def test_split_title_ignores_other_titles(self):
        self.assertIsNone(build.split_title("Shopping list"))

    def test_slugify(self):
        self.assertEqual(
            build.slugify("Italy/Switzerland/Czech Republic"),
            "italy-switzerland-czech-republic")

    def test_parse_date_range_formats(self):
        expected = (date(2017, 4, 29), date(2017, 5, 15))
        for s in ("2017/4/29-2017/5/15",
                  "2017/4/29 – 2017/5/15",
                  "2017.4.29 - 2017.5.15"):
            self.assertEqual(build.parse_date_range(s), expected, s)

    def test_parse_date_range_garbage(self):
        self.assertIsNone(build.parse_date_range("spring sometime"))
        self.assertIsNone(build.parse_date_range("2017/2/30-2017/3/1"))

    def test_days_from_body(self):
        self.assertEqual(build.days_from_body("<div>TTL 18天</div>"), 18)
        self.assertIsNone(build.days_from_body("<div>no ttl here</div>"))

    def test_format_dates(self):
        d = (date(2017, 4, 29), date(2017, 5, 15))
        self.assertEqual(build.format_dates(*d, fallback="x"),
                         "2017/4/29 – 2017/5/15")
        self.assertEqual(build.format_dates(None, None, fallback="2017?!"),
                         "2017?!")


if __name__ == "__main__":
    unittest.main()