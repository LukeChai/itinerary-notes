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


class TestConvert(unittest.TestCase):
    def setUp(self):
        self.data = b"img-bytes"
        self.res = build.Resource("image/jpeg", self.data,
                                  hashlib.md5(self.data).hexdigest())
        self.table = {self.res.md5: self.res}

    def test_media_becomes_numbered_img(self):
        enml = '<en-note><div>a</div><en-media type="image/jpeg" hash="%s"/></en-note>' % self.res.md5
        c = build.convert_body(enml, self.table, "images/")
        self.assertIn('<img class="note-img" src="images/01.jpg" loading="lazy" alt="">', c.html)
        self.assertEqual(c.files, [("01.jpg", self.data)])
        self.assertEqual(c.first_image, "01.jpg")
        self.assertNotIn("<en-media", c.html)

    def test_duplicate_media_gets_two_files(self):
        tag = '<en-media type="image/jpeg" hash="%s"/>' % self.res.md5
        c = build.convert_body("<en-note>%s%s</en-note>" % (tag, tag),
                               self.table, "images/")
        self.assertEqual([f for f, _ in c.files], ["01.jpg", "02.jpg"])

    def test_unknown_hash_is_fatal(self):
        enml = '<en-note><en-media type="image/jpeg" hash="deadbeef"/></en-note>'
        with self.assertRaises(build.BuildError) as cm:
            build.convert_body(enml, self.table, "images/")
        self.assertIn("deadbeef", str(cm.exception))

    def test_headings_and_plain_paragraph(self):
        enml = ("<en-note><div>▲ Rome</div><div>★ Colosseum</div>"
                "<div>※ carry cash</div><div>♠ stays plain</div></en-note>")
        h = build.convert_body(enml, {}, "images/").html
        self.assertIn('<div class="h-city">▲ Rome</div>', h)
        self.assertIn('<div class="h-spot">★ Colosseum</div>', h)
        self.assertIn('<div class="h-tip">※ carry cash</div>', h)
        self.assertNotIn('class="h-', h.split("♠")[1])

    def test_noise_cleanup_and_unknown_tags(self):
        enml = ('<en-note><div style="color: rgb(38, 38, 38);">x</div>'
                '<div>Total <DBS>88</DBS> <VISA>ok</VISA></div><br/></en-note>')
        h = build.convert_body(enml, {}, "images/").html
        self.assertNotIn("38, 38, 38", h)
        self.assertIn("<br>", h)
        self.assertIn("<DBS>88</DBS>", h)
        self.assertIn("<VISA>ok</VISA>", h)

    def test_non_image_resource_becomes_link(self):
        pdf = build.Resource("application/pdf", b"%PDF", hashlib.md5(b"%PDF").hexdigest())
        enml = '<en-note><en-media type="application/pdf" hash="%s"/></en-note>' % pdf.md5
        c = build.convert_body(enml, {pdf.md5: pdf}, "images/")
        self.assertIn('<a class="file-link" href="images/01.bin">01.bin</a>', c.html)
        self.assertEqual(c.files, [("01.bin", b"%PDF")])
        self.assertIsNone(c.first_image)

    def test_zero_images(self):
        c = build.convert_body("<en-note><div>plain</div></en-note>", {}, "images/")
        self.assertEqual(c.files, [])
        self.assertIsNone(c.first_image)

    def test_preamble_is_stripped(self):
        enml = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
                '<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">'
                '<en-note><div>plain</div></en-note>')
        h = build.convert_body(enml, {}, "images/").html
        self.assertNotIn("<?xml", h)
        self.assertNotIn("<!DOCTYPE", h)
        self.assertNotIn("en-note", h)
        self.assertIn("<div>plain</div>", h)


class TestTally(unittest.TestCase):
    HEAD = '<div><b><span style="font-size: 18px;">Tally</span></b></div>'

    def test_split_and_missing(self):
        guide, tally = build.split_tally("<en-note><div>g</div>%s<div>t</div></en-note>" % self.HEAD)
        self.assertIn("<div>g</div>", guide)
        self.assertNotIn("Tally", guide)
        self.assertIn("<div>t</div>", tally)
        _, none = build.split_tally("<en-note><div>g</div></en-note>")
        self.assertIsNone(none)

    def test_patterns_not_amounts(self):
        t = ('<div><b>Sub-Total: 123</b></div>'
             '<div><b>Sub-Total: 999</b></div>'
             '<div>Total: <b><span style="color:#ff2600;">USD 43526</span></b></div>'
             '<div>Payment from LCC: <b>¥14210.93</b></div>'
             '<div>Tax €4</div>')
        out = build.style_tally(t)
        self.assertEqual(out.count('class="subtotal"'), 2)
        self.assertEqual(out.count('class="total-row"'), 2)
        self.assertIn('<span class="money">¥14210.93</span>', out)
        self.assertIn('<span class="money">€4</span>', out)
        self.assertIn('<span class="money">USD 43526</span>', out)

    def test_currency_agnostic_and_no_hardcoded_total(self):
        out = build.style_tally('<div>Total: CHF 1,000.50</div>')
        self.assertIn('class="total-row"', out)
        self.assertIn('<span class="money">CHF 1,000.50</span>', out)

    def test_suffix_currency_kc(self):
        out = build.style_tally('<div>Museum Kč375</div><div>Hotel Kč 1,200.50</div>')
        self.assertIn('<span class="money">Kč375</span>', out)
        self.assertIn('<span class="money">Kč 1,200.50</span>', out)

    def test_currency_split_from_amount_by_span(self):
        out = build.style_tally('<div><span style="color:rgb(38, 38, 38);">€</span>40</div>')
        self.assertIn('<span class="money">€40</span>', out)


def trip(slug, place="Place", start=None, end=None, days=None, cover=None,
         dates_text="raw", fingerprint="f"):
    return build.Trip(slug=slug, title="Itinerary&Tally(%s)" % place,
                      place=place, dates_text=dates_text, start=start, end=end,
                      days=days, cover=cover, fingerprint=fingerprint)


class TestRender(unittest.TestCase):
    def test_trip_page_hero_and_links(self):
        t = trip("italy", place="Italy & Co",
                 start=date(2017, 4, 29), end=date(2017, 5, 15), days=18)
        h = build.render_trip_page(t, "<div>g</div>", "<div>t</div>")
        self.assertIn('href="../assets/site.css"', h)
        self.assertIn("Italy &amp; Co", h)
        self.assertIn("2017/4/29 – 2017/5/15 · 18 天", h)
        self.assertIn('<div class="note"><div>g</div></div>', h)
        self.assertIn('class="tally-card"', h)
        self.assertIn("Expense", h)

    def test_trip_page_without_tally_or_dates(self):
        h = build.render_trip_page(trip("x", dates_text="2017?"), "<div>g</div>", None)
        self.assertNotIn('class="tally-card"', h)
        self.assertIn("2017?", h)

    def test_index_order(self):
        a = trip("a", start=date(2020, 1, 1), end=date(2020, 2, 1))
        b = trip("b", start=date(2021, 1, 1), end=date(2021, 2, 1))
        c = trip("c", place="Zed", dates_text="unknown")
        d = trip("d", place="Alpha", dates_text="unknown")
        self.assertEqual([t.slug for t in build.index_order([c, a, d, b])],
                         ["b", "a", "d", "c"])

    def test_index_cards_and_empty(self):
        t = trip("italy", place="Italy", start=date(2017, 4, 29),
                 end=date(2017, 5, 15), days=18, cover="images/01.jpg")
        h = build.render_index([t])
        self.assertIn('href="italy/index.html"', h)
        self.assertIn('src="italy/images/01.jpg"', h)
        self.assertIn("2017/4/29 – 2017/5/15 · 18 天", h)
        self.assertIn("还没有行程", build.render_index([]))


if __name__ == "__main__":
    unittest.main()