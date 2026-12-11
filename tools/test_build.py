import base64
import hashlib
import html
import io
import pathlib
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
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
    def test_split_title_without_english_name(self):
        t = "Itinerary&Tally(Italy/Switzerland/Czech Republic, 2017/4/29-2017/5/15)"
        place, name, dates, start, end = build.split_title(t)
        self.assertEqual(place, "Italy/Switzerland/Czech Republic")
        self.assertEqual(name, "Italy/Switzerland/Czech Republic")
        self.assertEqual(dates, "2017/4/29-2017/5/15")
        self.assertEqual(start, date(2017, 4, 29))
        self.assertEqual(end, date(2017, 5, 15))

    def test_split_title_with_english_name(self):
        t = "Itinerary&Tally(九寨沟, Jiuzhaigou, 2023/9/30-2023/10/6)"
        self.assertEqual(build.split_title(t)[:2], ("九寨沟", "Jiuzhaigou"))
        t = "Itinerary&Tally(长沙郴州, Changsha-Chenzhou 2023/9/2-2023/9/5)"
        self.assertEqual(build.split_title(t)[:2], ("长沙郴州", "Changsha-Chenzhou"))

    def test_split_title_date_before_comma_missing(self):
        t = "Itinerary&Tally(九寨沟 2023/9/30-2023/10/6)"
        place, name, dates, start, end = build.split_title(t)
        self.assertEqual((place, name), ("九寨沟", "九寨沟"))
        self.assertEqual(dates, "2023/9/30-2023/10/6")
        self.assertEqual(start, date(2023, 9, 30))

    def test_split_title_comma_names_stay_whole(self):
        t = "Itinerary&Tally(长沙, 郴州, 2023/9/2-2023/9/5)"
        self.assertEqual(build.split_title(t)[:2], ("长沙, 郴州", "长沙, 郴州"))

    def test_split_title_ignores_other_titles(self):
        self.assertIsNone(build.split_title("Shopping list"))

    def test_slug_includes_start_date(self):
        self.assertEqual(build.trip_slug("Jiuzhaigou", date(2023, 9, 30)),
                         "jiuzhaigou-2023-09-30")
        self.assertEqual(build.trip_slug("Changsha-Chenzhou", date(2023, 9, 2)),
                         "changsha-chenzhou-2023-09-02")
        self.assertEqual(build.trip_slug("Jiuzhaigou", None), "jiuzhaigou")

    def test_slug_without_ascii_is_fatal(self):
        with self.assertRaises(build.BuildError):
            build.trip_slug("九寨沟", date(2023, 9, 30))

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

    def test_parse_date_range_compact(self):
        expected = (date(2024, 9, 20), date(2024, 10, 8))
        self.assertEqual(build.parse_date_range("20240920-20241008"), expected)

    def test_split_title_compact_dates_from_filename(self):
        place, name, dates, start, end = build.split_title(
            "Itinerary&Tally(France, 20240920-20241008)")
        self.assertEqual((place, name), ("France", "France"))
        self.assertEqual(dates, "20240920-20241008")
        self.assertEqual((start, end), (date(2024, 9, 20), date(2024, 10, 8)))

    def test_compact_dates_with_english_name(self):
        place, name, _, start, end = build.split_title(
            "Itinerary&Tally(九寨沟, Jiuzhaigou, 20230930-20231006)")
        self.assertEqual((place, name), ("九寨沟", "Jiuzhaigou"))
        self.assertEqual((start, end), (date(2023, 9, 30), date(2023, 10, 6)))

    def test_parse_date_range_compact_invalid(self):
        self.assertIsNone(build.parse_date_range("20240230-20240301"))

    def test_days_from_body(self):
        self.assertEqual(build.days_from_body("<div>TTL 18天</div>"), 18)
        self.assertIsNone(build.days_from_body("<div>no ttl here</div>"))

    def test_format_dates(self):
        d = (date(2017, 4, 29), date(2017, 5, 15))
        self.assertEqual(build.format_dates(*d, fallback="x"),
                         "2017/04/29 – 2017/05/15")
        self.assertEqual(build.format_dates(*(date(2024, 9, 20), date(2024, 10, 8)),
                                            fallback="x"),
                         "2024/09/20 – 2024/10/08")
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
        self.assertEqual(c.cover_image, "01.jpg")
        self.assertNotIn("<en-media", c.html)

    def test_duplicate_media_shares_one_file(self):
        tag = '<en-media type="image/jpeg" hash="%s"/>' % self.res.md5
        c = build.convert_body("<en-note>%s%s</en-note>" % (tag, tag),
                               self.table, "images/")
        self.assertEqual([f for f, _ in c.files], ["01.jpg"])
        self.assertEqual(c.html.count('src="images/01.jpg"'), 2)

    def test_cover_is_largest_unique_image(self):
        small = b"tiny"
        big = b"x" * 500
        rs = build.Resource("image/png", small, hashlib.md5(small).hexdigest())
        rb = build.Resource("image/png", big, hashlib.md5(big).hexdigest())
        tag = '<en-media type="image/png" hash="%s"/>'
        c = build.convert_body(
            "<en-note>" + tag % rs.md5 + (tag % rs.md5) + (tag % rb.md5) + "</en-note>",
            {rs.md5: rs, rb.md5: rb}, "images/")
        self.assertEqual(c.cover_image, "02.png")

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
        self.assertIsNone(c.cover_image)

    def test_zero_images(self):
        c = build.convert_body("<en-note><div>plain</div></en-note>", {}, "images/")
        self.assertEqual(c.files, [])
        self.assertIsNone(c.cover_image)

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

    def test_h1_tally_heading(self):
        head = '<h1 style="text-align:start;">Tally:</h1>'
        guide, tally = build.split_tally(
            "<en-note><div>g</div>%s<div>Total: <b>¥1</b></div></en-note>" % head)
        self.assertIn("<div>g</div>", guide)
        self.assertNotIn("Tally", guide)
        self.assertIn("<div>Total", tally)

    def test_split_rebalances_outer_wrappers(self):
        # HTML exports wrap the note in <div><span>, so the split point sits
        # inside an open container. Each half must be self-contained.
        note = ('<div><span><div>g</div>%s<div>t</div></span></div>' % self.HEAD)
        guide, tally = build.split_tally(note)
        self.assertTrue(guide.endswith("</span></div>"), guide[-40:])
        self.assertTrue(tally.startswith("<div><span>"), tally[:40])
        for part in (guide, tally):
            self.assertEqual(part.count("<div"), part.count("</div>"), part[-60:])
            self.assertEqual(part.count("<span"), part.count("</span>"), part[-60:])

    def test_strip_checklist_removes_tail(self):
        for head in (
            '<div><b>Check list</b></div>',
            '<div>Check list</div>',
            '<div><span style="word-wrap: break-word;"><b style="font-size: 18px;">'
            'Check list</b><br></span></div>',
            '<div style="text-align:start;"><b>Check list</b></div>',
            '<div><b><span style="font-family: Calibri;"><span style="font-size: 24px;">'
            '<u>Checklist</u></span></span></b></div>',
        ):
            html = "<div>guide</div>%s<div>passport</div><div>socks</div>" % head
            self.assertEqual(build.strip_checklist(html), "<div>guide</div>", head)

    def test_strip_checklist_keeps_later_section(self):
        html = ('<div>guide</div><div><b>Check list</b></div><div>passport</div>'
                '<div><b>Address</b></div><div>x</div>')
        self.assertEqual(build.strip_checklist(html),
                         '<div>guide</div><div><b>Address</b></div><div>x</div>')

    def test_strip_checklist_balanced_in_wrapper(self):
        html = '<div><span><div>g</div><div>Check list</div><div>x</div></span></div>'
        self.assertEqual(build.strip_checklist(html),
                         '<div><span><div>g</div></span></div>')

    def test_strip_checklist_without_heading_is_noop(self):
        html = "<div>guide</div><div>no checklist here</div>"
        self.assertEqual(build.strip_checklist(html), html)

    def test_styled_div_tally_heading(self):
        for head in (
            '<div style="text-align:start;"><b><span style="font-size: 18px;">Tally</span></b></div>',
            '<div style="text-align: start;">'
            '<span style="font-size: 18px; font-weight: bold;">Tally</span></div>',
        ):
            guide, tally = build.split_tally(
                "<en-note><div>g</div>%s<div>Total: <b>¥1</b></div></en-note>" % head)
            self.assertIn("<div>g</div>", guide)
            self.assertNotIn("Tally", guide)
            self.assertIn("<div>Total", tally)

    def test_money_is_styled(self):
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

    def test_styled_divs_and_loose_subtotal_casing(self):
        t = ('<div style="text-align: start;">Sub Total:\xa0¥4280.08<br></div>'
             '<div style="text-align:start;">sub-total: ¥8326.8</div>'
             '<div style="text-align:start;">Total: ¥10355.95</div>')
        out = build.style_tally(t)
        self.assertEqual(out.count('class="subtotal"'), 2)
        self.assertEqual(out.count('class="total-row"'), 1)

    def test_suffix_currency_kc(self):
        out = build.style_tally('<div>Museum Kč375</div><div>Hotel Kč 1,200.50</div>')
        self.assertIn('<span class="money">Kč375</span>', out)
        self.assertIn('<span class="money">Kč 1,200.50</span>', out)

    def test_currency_split_from_amount_by_span(self):
        out = build.style_tally('<div><span style="color:rgb(38, 38, 38);">€</span>40</div>')
        self.assertIn('<span class="money">€40</span>', out)

    def test_html_export_fullwidth_tally_heading(self):
        for head in ('<h1>Tally:</h1>',
                     '<div><span style="font-size: 24px;">Tally：</span></div>',
                     '<h1><span style="font-size: 24px;">Tally：</span></h1>'):
            guide, tally = build.split_tally(
                "<div>g</div>%s<div>Flight: &#65509;100</div>" % head)
            self.assertIn("<div>g</div>", guide)
            self.assertNotIn("Tally", guide)
            self.assertIn("Flight", tally)


class TestHtmlExport(unittest.TestCase):
    NAME = "Itinerary&Tally(France, 20240920-20241008)"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.folder = self.dir / self.NAME
        self.folder.mkdir()
        (self.folder / "Image.png").write_bytes(b"\x89PNGpixel")
        (self.folder / "Snap.PNG").write_bytes(b"\x89PNGsnap")
        self.path = self.dir / (self.NAME + ".html")

    def tearDown(self):
        self.tmp.cleanup()

    def write_html(self, body):
        self.path.write_text(
            "<html><head><title>Evernote Export</title></head><body>"
            '<a name="516"/>' + body + "</body></html>", encoding="utf-8")

    def test_title_comes_from_filename_and_images_resolve(self):
        self.write_html(
            '<div>▲ Paris</div>'
            '<img src="YinXiangBiJi.notes_files/Image.png?t=inline" width="494"/>')
        note, fingerprint = build.load_html_note(self.path, fetch=None)
        self.assertEqual(note.title, self.NAME)
        self.assertEqual(len(note.resources), 1)
        c = build.convert_body(note.enml, {r.md5: r for r in note.resources}, "images/")
        self.assertEqual(c.files[0], ("01.png", b"\x89PNGpixel"))
        self.assertNotIn("<img", note.enml.split("en-media")[0])
        self.assertTrue(fingerprint)

    def test_source_file_is_rewritten_to_real_folder(self):
        self.write_html(
            '<img src="YinXiangBiJi.notes_files/Image.png?t=inline">'
            '<img src="YinXiangBiJi.notes_files/Snap.PNG?t=inline">')
        build.load_html_note(self.path, fetch=None)
        text = self.path.read_text(encoding="utf-8")
        self.assertIn('src="%s/Image.png"' % self.NAME.replace("&", "&amp;"), text)
        self.assertIn("Snap.PNG", text)
        self.assertNotIn("YinXiangBiJi", text)

    def test_rewrite_is_idempotent(self):
        self.write_html('<img src="YinXiangBiJi.notes_files/Image.png?t=inline">')
        _, fp1 = build.load_html_note(self.path, fetch=None)
        before = self.path.read_bytes()
        _, fp2 = build.load_html_note(self.path, fetch=None)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(fp1, fp2)

    def test_remote_image_is_downloaded_once(self):
        payload = b"\x89PNGremote"
        calls = []

        class FakeResp:
            headers = {"Content-Type": "image/png"}

            def read(self_inner):
                return payload

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

        def fake_fetch(url, timeout=30):
            calls.append(url)
            return FakeResp()

        url = "https://public.www.evernote.com/resources/s89/abc123"
        self.write_html('<img src="%s">' % url)
        note, _ = build.load_html_note(self.path, fetch=fake_fetch)
        self.assertEqual(calls, [url])
        self.assertEqual(len(note.resources), 1)
        self.assertEqual(note.resources[0].data, payload)
        self.assertEqual(note.resources[0].mime, "image/png")
        self.assertTrue((self.folder / "abc123.png").exists())

        note2, _ = build.load_html_note(self.path, fetch=fake_fetch)
        self.assertEqual(calls, [url])
        self.assertEqual(note2.resources[0].data, payload)

    def test_missing_local_image_is_fatal(self):
        self.write_html('<img src="YinXiangBiJi.notes_files/Gone.png">')
        with self.assertRaises(build.BuildError) as cm:
            build.load_html_note(self.path, fetch=None)
        self.assertIn("Gone.png", str(cm.exception))

    def test_data_uri_is_extracted(self):
        import base64 as b64
        payload = b"\x89PNGinline"
        uri = "data:image/png;base64," + b64.b64encode(payload).decode()
        self.write_html('<img src="%s">' % uri)
        note, _ = build.load_html_note(self.path, fetch=None)
        self.assertEqual(note.resources[0].data, payload)

    def test_html_br_and_body_scaffolding_cleanup(self):
        self.write_html('<div>a<br clear="none"/></div>'
                        '<img src="YinXiangBiJi.notes_files/Image.png">')
        note, _ = build.load_html_note(self.path, fetch=None)
        c = build.convert_body(note.enml, {r.md5: r for r in note.resources}, "images/")
        self.assertNotIn("<html", c.html)
        self.assertNotIn("<body", c.html)
        self.assertNotIn("Evernote Export", c.html)
        self.assertIn("<br>", c.html)
        self.assertIn('<img class="note-img" src="images/01.png"', c.html)

    def test_build_scans_html_and_enex_together(self):
        notes = self.dir / "notes"
        notes.mkdir()
        self.write_html('<div>▲ Paris</div>'
                        '<img src="YinXiangBiJi.notes_files/Image.png">')
        shutil.move(str(self.path), notes / self.path.name)
        shutil.move(str(self.folder), notes / self.folder.name)
        (notes / "b.enex").write_bytes(trip_enex("Beta"))
        r = build.build(self.dir, fetch=None)
        self.assertEqual(sorted(r.rebuilt),
                         ["beta-2020-01-01", "france-2024-09-20"])
        page = (self.dir / "trips" / "france-2024-09-20" / "index.html").read_text(encoding="utf-8")
        self.assertIn("2024/09/20 – 2024/10/08", page)


def trip(slug, place="Place", start=None, end=None, days=None, cover=None,
         dates_text="raw", fingerprint="f"):
    return build.Trip(slug=slug, title="Itinerary&Tally(%s)" % place,
                      place=place, dates_text=dates_text, start=start, end=end,
                      days=days, cover=cover, fingerprint=fingerprint)


class TestCss(unittest.TestCase):
    def test_shared_design_tokens(self):
        for rule in ("--paper:#e9ece6", "--surface:#f6f7f3", "--ink:#14211c",
                     "--pine:#1b635c", "--clay:#a5502f"):
            self.assertIn(rule, build.SITE_CSS)

    def test_split_shell_layout(self):
        self.assertIn(".shell{display:grid;grid-template-columns:var(--rail) minmax(0,1fr)",
                      build.SITE_CSS)
        self.assertIn(".rail::-webkit-scrollbar{display:none}", build.SITE_CSS)
        self.assertIn("@media(max-width:959px)", build.SITE_CSS)
        self.assertIn(".doc > p{max-width:46rem}", build.SITE_CSS)
        self.assertIn('.trip[aria-current="true"]', build.SITE_CSS)

    def test_typography_and_tables(self):
        self.assertIn('"Noto Serif TC","Songti TC",serif', build.SITE_CSS)
        self.assertIn("Newsreader", build.SITE_CSS)
        self.assertIn(".note table{", build.SITE_CSS)
        self.assertIn(".note td,.note th{", build.SITE_CSS)
        self.assertIn(".money{color:var(--clay)", build.SITE_CSS)
        self.assertIn(".to-top{position:fixed", build.SITE_CSS)


class TestRender(unittest.TestCase):
    def test_trip_page_hero_and_links(self):
        t = trip("italy", place="Italy & Co",
                 start=date(2017, 4, 29), end=date(2017, 5, 15), days=18)
        h = build.render_trip_page(t, "<div>g</div>", "<div>t</div>")
        self.assertIn('href="../../assets/site.css"', h)
        self.assertIn('href="https://fonts.googleapis.com/css2?family=Newsreader', h)
        self.assertIn('<a class="back" href="../../index.html">', h)
        self.assertIn("Italy &amp; Co", h)
        self.assertIn("2017/04/29 – 2017/05/15 · 18 天", h)
        self.assertIn('<div class="note"><div>g</div></div>', h)
        self.assertIn('<section class="tally">', h)
        self.assertNotIn("section-label", h)
        self.assertIn('<a class="to-top" href="#top">', h)

    def test_trip_page_without_tally_or_dates(self):
        h = build.render_trip_page(trip("x", dates_text="2017?"), "<div>g</div>", None)
        self.assertNotIn('<section class="tally">', h)
        self.assertIn("2017?", h)

    def test_body_fragment_rewrites_resource_paths(self):
        t = trip("italy-2017-04-29", place="Italy")
        guide = ('<div>g</div><img class="note-img" src="images/01.jpg" alt="">'
                 '<a class="file-link" href="images/02.bin">02.bin</a>')
        frag = build.render_body_fragment(t, guide, "<div>Total: ¥1</div>")
        self.assertIn('src="trips/italy-2017-04-29/images/01.jpg"', frag)
        self.assertIn('href="trips/italy-2017-04-29/images/02.bin"', frag)
        self.assertNotIn('src="images/', frag)
        self.assertNotIn('href="images/', frag)
        self.assertIn('<section class="tally">', frag)
        self.assertIn("Tally 帳目", frag)
        self.assertNotIn("<html", frag)
        self.assertNotIn("<head", frag)

    def test_body_fragment_without_tally_or_images(self):
        frag = build.render_body_fragment(trip("x"), "<div>plain</div>", None)
        self.assertIn('<div class="note"><div>plain</div></div>', frag)
        self.assertNotIn('class="tally"', frag)
        self.assertNotIn("images/", frag)

    def test_index_order(self):
        a = trip("a", start=date(2020, 1, 1), end=date(2020, 2, 1))
        b = trip("b", start=date(2021, 1, 1), end=date(2021, 2, 1))
        c = trip("c", place="Zed", dates_text="unknown")
        d = trip("d", place="Alpha", dates_text="unknown")
        self.assertEqual([t.slug for t in build.index_order([c, a, d, b])],
                         ["b", "a", "d", "c"])

    def test_index_split_layout_and_links(self):
        t = trip("italy", place="Italy", start=date(2017, 4, 29),
                 end=date(2017, 5, 15), days=18, cover="images/01.jpg")
        h = build.render_index([t])
        self.assertIn('<aside class="rail"', h)
        self.assertIn('<main class="pane"', h)
        self.assertIn('href="trips/italy/index.html"', h)
        self.assertIn('data-slug="italy"', h)
        self.assertIn('data-title="Italy"', h)
        self.assertIn('data-meta="2017/04/29 – 2017/05/15 · 18 天"', h)
        self.assertIn('<div class="year">2017</div>', h)
        self.assertIn("2017/04/29 – 2017/05/15", h)
        self.assertIn('fetch("trips/" + slug + "/body.html"', h)
        self.assertIn("AbortController", h)
        self.assertIn('matchMedia("(min-width:960px)")', h)
        self.assertIn("history.replaceState", h)
        self.assertIn('href="assets/site.css"', h)
        self.assertIn("<script>", h)
        self.assertIn("还没有行程", build.render_index([]))

    def test_index_year_groups_by_end_year(self):
        t = trip("russia", start=date(2023, 12, 21), end=date(2024, 1, 2))
        self.assertEqual(build.index_year(t), 2024)
        self.assertIsNone(build.index_year(trip("x", dates_text="unknown")))


def write_notes(root, **files):
    d = root / "notes"
    d.mkdir(parents=True, exist_ok=True)
    for name, xml in files.items():
        (d / (name + ".enex")).write_bytes(xml)


ENML_PREAMBLE = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
                 '<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">')


def trip_enex(place, dates="2020/1/1-2020/1/2", img=True):
    tag = ""
    res = ""
    data = b"\xff\xd8jpeg-" + place.encode()
    if img:
        res = make_resource("image/jpeg", data)
        tag = '<en-media type="image/jpeg" hash="%s"/>' % hashlib.md5(data).hexdigest()
    enml = (ENML_PREAMBLE + "<en-note><div>▲ %s</div>%s<div>TTL 2天</div>"
            '<div><b><span style="font-size: 18px;">Tally</span></b></div>'
            '<div>Total: <b>¥100</b></div></en-note>') % (place, tag)
    return make_enex("Itinerary&Tally(%s, %s)" % (place, dates), enml, resources=res)


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "notes").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_writes_body_fragment(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        build.build(self.root)
        frag = (self.root / "trips" / "alpha-2020-01-01" / "body.html").read_text(encoding="utf-8")
        self.assertIn('src="trips/alpha-2020-01-01/images/01.jpg"', frag)
        self.assertIn('<div class="note">', frag)
        self.assertNotIn("<html", frag)

    def test_missing_body_fragment_forces_rebuild(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        build.build(self.root)
        (self.root / "trips" / "alpha-2020-01-01" / "body.html").unlink()
        r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["alpha-2020-01-01"])
        self.assertTrue((self.root / "trips" / "alpha-2020-01-01" / "body.html").exists())

    def test_incremental_second_run_leaves_page_untouched(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        r1 = build.build(self.root)
        self.assertEqual(sorted(r1.rebuilt), ["alpha-2020-01-01", "beta-2020-01-01"])
        sentinel = self.root / "trips" / "alpha-2020-01-01" / "KEEP"
        sentinel.write_text("x")
        before = (self.root / "site.json").read_bytes()
        r2 = build.build(self.root)
        self.assertEqual(sorted(r2.unchanged), ["alpha-2020-01-01", "beta-2020-01-01"])
        self.assertTrue(sentinel.exists())
        self.assertEqual((self.root / "site.json").read_bytes(), before)

    def test_changed_file_rebuilds_and_removed_file_prunes(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        build.build(self.root)
        (self.root / "notes" / "a.enex").write_bytes(trip_enex("Alpha", dates="2020/1/1-2020/1/3"))
        r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["alpha-2020-01-01"])
        (self.root / "notes" / "b.enex").unlink()
        r = build.build(self.root)
        self.assertEqual(r.removed, ["beta-2020-01-01"])
        self.assertFalse((self.root / "trips" / "beta-2020-01-01").exists())
        self.assertNotIn("beta-2020-01-01", (self.root / "site.json").read_text(encoding="utf-8"))

    def test_explicit_mode_touches_only_named_note(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        build.build(self.root)
        (self.root / "trips" / "beta-2020-01-01" / "KEEP").write_text("x")
        manifest = (self.root / "site.json").read_bytes()
        (self.root / "notes" / "a.enex").write_bytes(trip_enex("Alpha", dates="2020/1/1-2020/1/9"))
        build.build(self.root, explicit=[self.root / "notes" / "a.enex"])
        self.assertTrue((self.root / "trips" / "beta-2020-01-01" / "KEEP").exists())
        self.assertEqual((self.root / "site.json").read_bytes(), manifest)
        self.assertIn("2020/01/09", (self.root / "trips" / "alpha-2020-01-01" / "index.html").read_text(encoding="utf-8"))

    def test_slug_collisions_are_fatal_before_writing(self):
        (self.root / "notes" / "x.enex").write_bytes(trip_enex("Same Place"))
        (self.root / "notes" / "y.enex").write_bytes(trip_enex("Same Place"))
        with self.assertRaises(build.BuildError):
            build.build(self.root)
        self.assertFalse((self.root / "trips" / "same-place-2020-01-01").exists())

    def test_non_ascii_name_without_english_is_fatal(self):
        write_notes(self.root, a=trip_enex("九寨沟"))
        with self.assertRaises(build.BuildError) as cm:
            build.build(self.root)
        self.assertIn("English name", str(cm.exception))

    def test_chinese_name_with_english_slug_builds(self):
        data = b"\xff\xd8jpeg-cn"
        enml = ("<en-note><div>▲ 九寨沟</div><div>TTL 7天</div></en-note>")
        xml = make_enex("Itinerary&Tally(九寨沟, Jiuzhaigou, 2023/9/30-2023/10/6)",
                        enml)
        (self.root / "notes" / "jiu.enex").write_bytes(xml)
        r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["jiuzhaigou-2023-09-30"])
        page = (self.root / "trips" / "jiuzhaigou-2023-09-30" / "index.html").read_text(encoding="utf-8")
        self.assertIn("九寨沟", page)
        self.assertNotIn("Jiuzhaigou", page.split("</head>")[1])

    def test_missing_hash_aborts_atomically(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        build.build(self.root)
        sentinel = self.root / "trips" / "alpha-2020-01-01" / "KEEP"
        sentinel.write_text("x")
        bad = make_enex("Itinerary&Tally(Bad, 2020/1/1-2020/1/2)",
                        '<en-note><en-media type="image/jpeg" hash="deadbeef"/></en-note>')
        (self.root / "notes" / "bad.enex").write_bytes(bad)
        with self.assertRaises(build.BuildError):
            build.build(self.root)
        self.assertTrue(sentinel.exists())
        self.assertFalse((self.root / "trips" / "bad").exists())

    def test_non_matching_titles_are_skipped(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        (self.root / "notes" / "junk.enex").write_bytes(make_enex("Shopping", "<en-note/>"))
        out = io.StringIO()
        with redirect_stdout(out):
            r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["alpha-2020-01-01"])
        self.assertIn("skipped 1", out.getvalue())

    def test_explicit_mode_forces_rebuild_of_unchanged_file(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        build.build(self.root)
        (self.root / "trips" / "alpha-2020-01-01" / "KEEP").write_text("x")
        r = build.build(self.root, explicit=[self.root / "notes" / "a.enex"])
        self.assertEqual(r.rebuilt, ["alpha-2020-01-01"])
        self.assertFalse((self.root / "trips" / "alpha-2020-01-01" / "KEEP").exists())

    def test_missing_notes_dir_is_fatal(self):
        shutil.rmtree(self.root / "notes")
        with self.assertRaises(build.BuildError):
            build.build(self.root)


if __name__ == "__main__":
    unittest.main()