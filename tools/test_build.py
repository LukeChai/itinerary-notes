import base64
import hashlib
import html
import unittest
from datetime import date

from tools import build


def make_resource(mime, data):
    return ("<resource><mime>%s</mime>"
            "<data encoding=\"base64\">%s</data></resource>"
            % (mime, base64.b64encode(data).decode()))


def make_enex(title, enml, resources="", cdata=True, bom=True):
    if cdata:
        content = "<content><![CDATA[" + enml + "]]>\n</content>"
    else:
        content = "<content>" + html.escape(enml) + "</content>"
    body = ("<en-export><note><title>%s</title>%s%s</note></en-export>"
            % (html.escape(title), content, resources))
    return (("﻿" if bom else "") + '<?xml version="1.0"?>' + body).encode("utf-8")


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


class TestEnex(unittest.TestCase):
    ENML = "<en-note><div>hello</div></en-note>"
    TITLE = "Itinerary&Tally(Somewhere, 2020/1/1-2020/1/2)"

    def test_cdata_and_escaped_content_parse_identically(self):
        for cdata in (True, False):
            notes = build.parse_enex(make_enex(self.TITLE, self.ENML, cdata=cdata))
            self.assertEqual(notes[0].enml, self.ENML, cdata)

    def test_bom_and_title_unescape(self):
        n = build.parse_enex(make_enex(self.TITLE, self.ENML))[0]
        self.assertEqual(n.title, self.TITLE)
        self.assertFalse(n.title.startswith("﻿"))

    def test_resources_hash_and_ext(self):
        data = b"\xff\xd8fake-jpeg"
        xml = make_enex(self.TITLE, self.ENML,
                        resources=make_resource("image/jpeg", data))
        r = build.parse_enex(xml)[0].resources[0]
        self.assertEqual(r.md5, hashlib.md5(data).hexdigest())
        self.assertEqual(r.mime, "image/jpeg")
        self.assertEqual(build.ext_for("image/jpeg"), "jpg")
        self.assertEqual(build.ext_for("application/pdf"), "bin")

    def test_two_notes(self):
        one = ('<note><title>A</title><content><![CDATA[<en-note/>]]></content></note>'
               '<note><title>B</title><content><![CDATA[<en-note/>]]></content></note>')
        xml = ('<?xml version="1.0"?><en-export>' + one + '</en-export>').encode()
        self.assertEqual([n.title for n in build.parse_enex(xml)], ["A", "B"])


if __name__ == "__main__":
    unittest.main()