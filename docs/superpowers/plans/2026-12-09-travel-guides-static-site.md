# 旅行攻略静态站点 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn Evernote ENEX travel notes into a deterministic, incrementally-rebuilt static site (one page per trip + index) hosted from the repo root on GitHub Pages.

**Architecture:** One stdlib-only Python script, `tools/build.py`, parses ENEX, converts ENML to sanitized HTML with MD5-matched images, renders a shared-skin page per trip plus a root index, and maintains `site.json` as a fingerprint manifest. Builds are staged in a temp directory and only committed to the site after every page succeeds; unchanged trips are never rewritten. A `travel-guide` skill wraps the script in the day-to-day workflow.

**Tech Stack:** Python 3.14 standard library (`re`, `html`, `base64`, `hashlib`, `json`, `dataclasses`, `datetime`, `pathlib`, `tempfile`, `shutil`, `unittest`); static HTML/CSS; git.

**Spec:** `docs/superpowers/specs/2026-12-09-travel-guides-static-site-design.md`

> **Verified corrections to spec §9 (use these values, not the spec's):** the real sample ENEX yields **9 images, 6 city headings, 37 spot headings, 1 tip** (not 7/38/2). Its `<content>` is CDATA-wrapped, but a combined CDATA regex fails because a newline precedes `</content>`; content must be extracted element-first, then CDATA-stripped, then `html.unescape`d. The ENML also contains web-clip artifact tags `DBS`, `UnionPay`, `VISA` that must pass through untouched.

## Global Constraints

- 无构建步骤：产出纯 HTML/CSS，GitHub Pages 直接托管。
- 公开仓库：不得提交 Evernote token、`cred.json`；`samples/` 试验内容不提交；`.enex` 原文放 `notes/`，允许提交。
- 运行环境：Windows + bash + Python 3.14（`C:/Python314/python`），需 `PYTHONIOENCODING=utf-8`。
- 图片按 `en-media` 在正文中的出现顺序编号（`01.jpg`, `02.jpg`…），以解码后字节的 MD5 匹配 resource；hash 缺失即报错退出，不静默丢图。
- 重复运行结果字节一致；未变化的行程页面一个字节都不重写；`site.json` 与根 `index.html` 每次整体重写。
- 不碰 Evernote API/token，不抓取 lite.evernote.com。
- 只用 Python 标准库，无第三方依赖。
- 每篇目录先整个删除再写入；构建先写临时位置，全部成功后才替换真实站点。
- 所有测试命令在仓库根目录执行：`cd "E:/ai/itinerary-notes"`。

## Review Focus

Inputs/conditions the spec implies but no single task's tests otherwise pin — each has a test in the task listed:

1. `<content>` may be CDATA-wrapped **or** HTML-escaped, with whitespace/newline before `</content>`; both must parse identically (Task 3).
2. Web-clip artifacts inject unknown tags (`DBS`, `UnionPay`, `VISA`); conversion passes them through without crashing or dropping text (Task 4).
3. Notes not titled `Itinerary&Tally(...)`, missing Tally, zero images, or unparseable dates: skip with a count, whole note as guide, no cover, raw dates shown — never a crash or silent loss (Tasks 2, 4, 5, 6).
4. An `<en-media>` hash absent from the decoded resources (or duplicate hashes) aborts the run naming the hash, leaving the site untouched (Task 4, Task 7).
5. Windows realities: UTF-8 BOM, CRLF, and non-ASCII text/filenames parse and render; reruns stay byte-identical (Tasks 3, 7).

---

## File Structure

```
.gitignore                                  samples/, cred.json, caches
tools/__init__.py                           empty, makes the test module importable
tools/build.py                              all parsing, conversion, rendering, incremental build
tools/test_build.py                         unittest suite
assets/site.css                             shared skin (tokens + breakpoints from spec §5)
index.html                                  generated index (by build)
site.json                                   generated manifest (by build)
italy-2017/index.html, italy-2017/images/*   generated per trip (by build)
notes/*.enex                                user's exports (committed)
README.md                                   how to run the site day to day
.claude/skills/travel-guide/SKILL.md        workflow skill
docs/superpowers/...                        spec + this plan
```

A single `tools/build.py` is deliberate: every function is small and the whole pipeline fits in one context. Tests import the module directly; no package install.

---

### Task 1: Scaffold and ignore rules

**Files:**
- Create: `.gitignore`
- Create: `tools/__init__.py` (empty)
- Test: `tools/test_build.py` (created here, filled in later tasks)

**Interfaces:**
- Consumes: nothing.
- Produces: importable `tools.build` module path; ignore rules that keep `samples/` and `cred.json` out of every commit.

- [ ] **Step 1: Write `.gitignore`**

```gitignore
samples/
cred.json
__pycache__/
*.pyc
.claude/settings.local.json
.build-tmp-*/
```

- [ ] **Step 2: Create `tools/__init__.py` and an empty `tools/test_build.py`**

`tools/test_build.py` starts as:

```python
import unittest


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Verify ignore rules**

Run:
```bash
cd "E:/ai/itinerary-notes" && git check-ignore -q samples/x.enex && git check-ignore -q cred.json && echo IGNORED
```
Expected: prints `IGNORED`.

- [ ] **Step 4: Run the empty suite**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK` with 0 tests.

- [ ] **Step 5: Commit**

```bash
git add .gitignore tools/__init__.py tools/test_build.py docs/superpowers/specs docs/superpowers/plans
git commit -m "chore: scaffold static-site build with ignore rules"
```

---

### Task 2: Title, slug, date, and day helpers

**Files:**
- Modify: `tools/build.py` (create)
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: stdlib only.
- Produces:
  - `split_title(title: str) -> tuple[str, str] | None` — `(place, dates_text)`, splitting the parenthesized part at the **last** comma; `None` when the title doesn't match `Itinerary&Tally(...)`.
  - `parse_date_range(text: str) -> tuple[datetime.date, datetime.date] | None` — tolerates `2017/4/29-2017/5/15`, `2017/4/29 – 2017/5/15`, `2017.4.29 - 2017.5.15`; `None` on invalid dates.
  - `slugify(place: str) -> str` — lowercase, every run of non-alphanumerics → `-`, trimmed; `Italy/Switzerland/Czech Republic` → `italy-switzerland-czech-republic`.
  - `days_from_body(enml: str) -> int | None` — first `TTL N天`.
  - `format_dates(start: date | None, end: date | None, fallback: str) -> str` — `2017/4/29 – 2017/5/15` when parseable, else `fallback`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL / ERROR (`ModuleNotFoundError: tools.build` or missing attributes).

- [ ] **Step 3: Implement the helpers in `tools/build.py`**

```python
import re
from datetime import date

_TITLE_RE = re.compile(r"^Itinerary&Tally\((.*)\)\s*$")
_DATE = r"(\d{4})[./](\d{1,2})[./](\d{1,2})"
_RANGE_RE = re.compile(_DATE + r"\s*[-–—~]\s*" + _DATE)
_TTL_RE = re.compile(r"TTL\s*(\d+)\s*天")


def split_title(title):
    m = _TITLE_RE.match(title.strip())
    if not m:
        return None
    inner = m.group(1)
    if "," not in inner:
        return None
    place, dates = inner.rsplit(",", 1)
    return place.strip(), dates.strip()


def parse_date_range(text):
    m = _RANGE_RE.search(text)
    if not m:
        return None
    try:
        return (date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
                date(int(m.group(4)), int(m.group(5)), int(m.group(6))))
    except ValueError:
        return None


def slugify(place):
    return re.sub(r"[^a-z0-9]+", "-", place.lower()).strip("-")


def days_from_body(enml):
    m = _TTL_RE.search(enml)
    return int(m.group(1)) if m else None


def format_dates(start, end, fallback):
    if start is None or end is None:
        return fallback
    return f"{start.year}/{start.month}/{start.day} – {end.year}/{end.month}/{end.day}"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: parse titles, dates, slugs and day counts"
```

---

### Task 3: ENEX parsing and resource table

**Files:**
- Modify: `tools/build.py`
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: Task 2 helpers.
- Produces:
  - `@dataclass class Resource: mime: str; data: bytes; md5: str` (`md5` lowercase hex).
  - `@dataclass class Note: title: str; enml: str; resources: list[Resource]`.
  - `parse_enex(data: bytes) -> list[Note]` — accepts BOM, CDATA or HTML-escaped content, whitespace before `</content>`.
  - `MIME_EXT: dict[str, str]` = jpeg/png/gif/webp → `jpg/png/gif/webp`; anything else → `"bin"`.
  - `ext_for(mime: str) -> str`.
  - `BuildError(Exception)`.

- [ ] **Step 1: Write the failing tests**

```python
import base64
import hashlib
import html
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL (`parse_enex` missing).

- [ ] **Step 3: Implement in `tools/build.py`**

Add `dataclasses`, `hashlib`, `base64`, `html`. Key points:
- Decode with `data.decode("utf-8-sig")`.
- `re.findall(r"<note>(.*?)</note>", text, re.S)`.
- Title: `html.unescape(re.search(r"<title>(.*?)</title>", n, re.S).group(1))`.
- Content: extract `<content>(.*?)</content>` with `re.S` first; if it contains `<![CDATA[`, take `split("<![CDATA[", 1)[1].rsplit("]]>", 1)[0]`; then `html.unescape`.
- Resources: for each `<resource>(.*?)</resource>`, read `<mime>`, read `<data[^>]*>(.*?)</data>`, strip whitespace, `base64.b64decode`.
- `md5 = hashlib.md5(raw).hexdigest()`.
- Missing title/content/resource data → `BuildError` with the note title in the message.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: parse ENEX notes and resources with MD5 identity"
```

---

### Task 4: Body conversion (images, headings, unknown tags)

**Files:**
- Modify: `tools/build.py`
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: `Note`, `Resource`, `BuildError` from Task 3.
- Produces:
  - `@dataclass class Converted: html: str; files: list[tuple[str, bytes]]; first_image: str | None`.
  - `convert_body(enml: str, resources_by_md5: dict[str, Resource], prefix: str) -> Converted` — replaces `<en-media>` occurrences with numbered files; headings `▲/★/※` → `h-city/h-spot/h-tip`; `<br/>` → `<br>`; drops `color:rgb(38, 38, 38);`; leaves unknown tags untouched; non-image resources become `<a class="file-link">` links. Raises `BuildError` listing any unmatched hash.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL (`convert_body` missing).

- [ ] **Step 3: Implement `convert_body` in `tools/build.py`**

Order of operations:
1. Strip the ENML envelope, in this order:
   - leading XML declaration: `re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", s)`
   - leading DOCTYPE: `re.sub(r"^\s*<!DOCTYPE[^>]*>\s*", "", s)`
   - opening wrapper through its first tag: `re.sub(r"^\s*<en-note\b[^>]*>", "", s, count=1)`
   - trailing `</en-note>`: `re.sub(r"</en-note>\s*$", "", s)` (the Tally part of a split note ends with it).
   Leave all other tags alone.
2. `s = s.replace("<br/>", "<br>").replace("<br />", "<br>")`.
3. Remove both `color:rgb(38, 38, 38);` and `color: rgb(38, 38, 38);`.
4. Replace every `<en-media\b[^>]*?hash="([0-9a-fA-F]+)"[^>]*?/?>` via a callback:
   - normalize hash to lowercase; if absent from `resources_by_md5`, collect it.
   - `n += 1`; `name = f"{n:02d}.{ext_for(res.mime)}"`.
   - image mime (`res.mime.startswith("image/")`) → `<img class="note-img" src="{prefix}{name}" loading="lazy" alt="">`, else `<a class="file-link" href="{prefix}{name}">{name}</a>`.
   - append `(name, res.data)`; record first image name.
5. After the pass, if unmatched hashes: `raise BuildError("missing media hash: " + ", ".join(sorted(...)))`.
6. Heading pass: for non-nested `<div>...</div>` blocks (regex `<div>((?:(?!<div>).)*?)</div>` with `re.S`), strip tags from inner text; if it starts with `▲`/`★`/`※`, add `class="h-city"/"h-spot"/"h-tip"` to that div. Other prefixes untouched.
7. Return `Converted(html=s, files=files, first_image=first_image)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: convert ENML body with MD5-matched images and heading classes"
```

---

### Task 5: Tally split and pattern-based styling

**Files:**
- Modify: `tools/build.py`
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: `convert_body`.
- Produces:
  - `split_tally(enml: str) -> tuple[str, str | None]` — splits at the exact heading `<div><b><span style="font-size: 18px;">Tally</span></b></div>` (tolerating spacing in the style); returns `(guide, tally_or_None)`.
  - `style_tally(html: str) -> str` — classes `subtotal`, `total-row`, `money` by **pattern**, never by amount.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL.

- [ ] **Step 3: Implement in `tools/build.py`**

- `_TALLY_HEAD_RE = re.compile(r'<div><b><span style="font-size:\s*18px;">Tally</span></b></div>')`.
- `split_tally`: if no match return `(enml, None)`; else `(enml[:m.start()], enml[m.end():])`.
- `style_tally`, in this order:
  1. Unwrap inline spans so currency and amount that Evernote split across
     `<span>`s become adjacent text: `s = re.sub(r"<span\b[^>]*>", "", s)`, then
     `s = s.replace("</span>", "")`. (Real Tally has
     `<span style="color:rgb(38, 38, 38);">€</span>40`.) This also drops the
     color-noise span before the money pass.
  2. For each non-nested `<div>…</div>` block, compute its flattened text;
     if it starts with `Sub-Total` → `class="subtotal"`; if it starts with
     `Total` or `Payment from ` → `class="total-row"`.
  3. Money pass over **text nodes only** (split on tags with
     `re.split(r"(<[^>]+>)", html)`, transform non-tag parts), wrapping with
     `<span class="money">…</span>`. Two alternatives: prefix currency
     (`CHF|NT$|HK$|USD|[¥$€£₩]` then optional space then the number) and
     suffix currency (number then optional space then `Kč`). `USD` must be
     listed before `$`; `Kč` appears only as a suffix in real notes:
     `_MONEY_RE = re.compile(r"(?:(?:CHF|NT\$|HK\$|USD|[¥$€£₩])\s?[\d][\d,]*(?:\.\d+)?|[\d][\d,]*(?:\.\d+)?\s?Kč)")`.
  4. Money wrapping runs last so it does not interfere with line-class detection.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: split and style Tally by content pattern, not amount"
```

---

### Task 6: Page, index, and shared CSS rendering

**Files:**
- Modify: `tools/build.py`
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: `Converted`, `format_dates`.
- Produces:
  - `@dataclass class Trip: slug, title, place, dates_text, start, end, days, cover, fingerprint` (dates as `date | None`, `cover: str | None` = `"images/01.jpg"` style path inside the trip dir).
  - `SITE_CSS: str` — full skin text written to `assets/site.css`.
  - `render_trip_page(trip: Trip, guide_html: str, tally_html: str | None) -> str` — links `../assets/site.css`.
  - `render_index(trips: list[Trip]) -> str` — links `assets/site.css`; sorted per spec.
  - `index_order(trips: list[Trip]) -> list[Trip]` — parseable end dates descending first, then unparseable by `place` ascending.
  - `display_dates(trip: Trip) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL.

- [ ] **Step 3: Implement**

`render_trip_page` skeleton (escape all substituted text with `html.escape`):

```html
<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{place}</title><link rel="stylesheet" href="../assets/site.css"></head><body>
<header class="hero"><div class="hero-inner">
<a class="back" href="../index.html">← 全部行程</a>
<h1>{place}</h1><div class="meta">{meta}</div></div></header>
<div class="wrap"><div class="note">{guide}</div>
[<div class="section-label">Expense</div>
 <div class="tally-card"><h2 class="sec-title">Tally 帳目</h2>{tally}</div>]
</div></body></html>
```

`meta` = `display_dates(trip)` plus `f" · {days} 天"` when `days` is not `None`; omit the meta div entirely if both empty.

`render_index` skeleton:

```html
<header class="hero"><div class="hero-inner"><h1>旅行攻略</h1>
<div class="meta">{n} 篇</div></div></header>
<div class="wrap"><div class="index-grid">
<a class="trip-card" href="{slug}/index.html">
  [<img src="{slug}/{cover}" loading="lazy" alt="">]
  <div class="body"><p class="t">{place}</p><div class="m">{display}</div></div>
</a>…</div></div>
```

Empty case: `<div class="wrap"><p class="empty">还没有行程</p></div>`.

`index_order` key: parsed → `(0, -end.toordinal(), "")`; unparsed → `(1, 0, place.lower())`.

`SITE_CSS`: copy the verified skin below verbatim (this is the spec's fixed visual, so exact values live here):

```css
:root{--ink:#1d2126;--muted:#6b7280;--accent:#3697B3;--bg:#f6f4ef;--card:#fff;--line:#e6e1d8;--money:#e03c1c}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);
 font:16px/1.75 -apple-system,"Segoe UI","PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif}
a{color:var(--accent)}
.wrap{max-width:760px;margin:0 auto;padding:0 4px 64px}
header.hero{background:#fff;border-bottom:1px solid var(--line);padding:28px 20px 22px;margin-bottom:8px}
.hero-inner{max-width:760px;margin:0 auto}
h1{font-size:22px;line-height:1.35;margin:0 0 6px;letter-spacing:.01em}
.meta{color:var(--muted);font-size:13px}
.back{color:var(--muted);text-decoration:none;font-size:13px}
.note{background:var(--card);margin:14px 0;padding:20px 18px;border-radius:14px;box-shadow:0 1px 2px rgba(0,0,0,.05)}
.note div{margin:0 0 2px;word-break:break-word}
.note b{font-weight:700}
.note a{color:var(--accent);word-break:break-all}
.h-city{font-size:20px;font-weight:700;color:var(--accent);margin:26px 0 8px!important;
 padding-top:16px;border-top:2px solid var(--line)}
.h-spot{font-size:17px;font-weight:700;margin:20px 0 6px!important}
.h-tip{font-size:15px;font-weight:600;color:#8a6d3b;background:#fbf6e9;border-left:3px solid #e0c879;
 padding:8px 10px;border-radius:6px;margin:12px 0!important}
img.note-img{display:block;width:100%;max-width:100%;height:auto;border-radius:10px;margin:14px 0;
 box-shadow:0 2px 8px rgba(0,0,0,.08)}
.file-link{display:inline-block;margin:10px 0}
.section-label{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:24px 8px 8px}
.tally-card{background:#fff;border-radius:14px;padding:22px 18px;box-shadow:0 1px 2px rgba(0,0,0,.05)}
.sec-title{font-size:19px;font-weight:700;margin:0 0 14px}
.subtotal{font-weight:700;color:#374151;background:#f2f4f6;border-radius:8px;padding:6px 10px;margin:10px 0!important}
.total-row{font-size:17px;font-weight:600;margin-top:12px!important}
.money{color:var(--money)}
.index-grid{display:grid;grid-template-columns:1fr;gap:14px}
.trip-card{display:block;background:var(--card);border-radius:14px;overflow:hidden;text-decoration:none;
 color:inherit;box-shadow:0 1px 2px rgba(0,0,0,.05)}
.trip-card img{display:block;width:100%;height:180px;object-fit:cover}
.trip-card .body{padding:14px 18px}
.trip-card .t{font-size:17px;font-weight:700;margin:0 0 4px}
.trip-card .m{color:var(--muted);font-size:13px}
.empty{color:var(--muted)}
@media(min-width:720px){.note{padding:28px 32px}header.hero{padding:40px 20px 28px}h1{font-size:26px}
 .index-grid{grid-template-columns:1fr 1fr}}
@media(min-width:960px){.wrap{max-width:1080px;padding:0 16px 80px}.hero-inner{max-width:1080px}
 .note{padding:32px 40px}header.hero{padding:40px 20px 30px}h1{font-size:28px}
 img.note-img{max-width:860px;margin-left:auto;margin-right:auto}
 .tally-card{padding:28px 32px}.index-grid{grid-template-columns:1fr 1fr 1fr}}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: render trip pages, index, and shared responsive skin"
```

---

### Task 7: Incremental orchestrator, manifest, atomic replace

**Files:**
- Modify: `tools/build.py`
- Test: `tools/test_build.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `RESERVED = {"assets", "notes", "tools", "docs", "samples", ".git"}`.
  - `trip_from_note(note: Note) -> Trip` (raises `BuildError` on reserved/empty slug).
  - `load_manifest(path: Path) -> dict[str, Trip]` — malformed JSON raises `BuildError`; missing file → `{}`.
  - `build(root: Path, explicit: list[Path] | None = None) -> BuildReport`.
  - `@dataclass class BuildReport: rebuilt: list[str]; unchanged: list[str]; removed: list[str]`.
  - `main(argv: list[str] | None = None) -> int`.

Behavior (from spec §7.5–8):
- Full mode scans `sorted(root/"notes"/*.enex)`; parses each; skips non-matching titles counting them; computes `sha256(file_bytes).hexdigest()` per note's source file.
- Validate **all** notes first: duplicate slug across notes, reserved slug, empty slug → `BuildError` listing titles. No writes yet.
- Rebuild when slug absent from manifest, fingerprint differs, or slug dir missing.
- Render each rebuilt trip into `tempfile.mkdtemp(prefix=".build-tmp-", dir=root)`; write `index.html` + `images/` there. Any failure → clean temp, raise, site untouched.
- After all renders succeed: for each rebuilt slug `shutil.rmtree(root/slug, ignore_errors=True)` then `shutil.move(tmp/slug, root/slug)`; for manifest slugs no longer present `rmtree`; then write `assets/site.css`, `site.json`, `index.html` via write-to-temp-then-`os.replace`. Always rewrite these three.
- `site.json`: `{"version": 1, "trips": [ ... ]}` with trips sorted by slug; fields exactly `slug,title,place,dates_text,start,end,days,cover,fingerprint`; dates ISO (`YYYY-MM-DD`) or `null`.
- Explicit mode (`explicit` non-empty): process only those files, regenerate their slug dirs (delete-then-replace), **no** pruning, **no** manifest/index/css writes.
- Print a per-slug line `rebuilt <slug>` / `unchanged <slug>` / `removed <slug>`; return report.

- [ ] **Step 1: Write failing tests using temp roots**

```python
import tempfile, pathlib
from tools.test_build import make_enex, make_resource   # reuse Task 3 helpers


def write_notes(root, **files):
    d = root / "notes"; d.mkdir(parents=True, exist_ok=True)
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

    def test_incremental_second_run_leaves_page_untouched(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        r1 = build.build(self.root)
        self.assertEqual(sorted(r1.rebuilt), ["alpha", "beta"])
        sentinel = self.root / "alpha" / "KEEP"
        sentinel.write_text("x")
        before = (self.root / "site.json").read_bytes()
        r2 = build.build(self.root)
        self.assertEqual(sorted(r2.unchanged), ["alpha", "beta"])
        self.assertTrue(sentinel.exists())
        self.assertEqual((self.root / "site.json").read_bytes(), before)

    def test_changed_file_rebuilds_and_removed_file_prunes(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        build.build(self.root)
        (self.root / "notes" / "a.enex").write_bytes(trip_enex("Alpha", dates="2020/1/1-2020/1/3"))
        r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["alpha"])
        (self.root / "notes" / "b.enex").unlink()
        r = build.build(self.root)
        self.assertEqual(r.removed, ["beta"])
        self.assertFalse((self.root / "beta").exists())
        self.assertNotIn("beta", (self.root / "site.json").read_text(encoding="utf-8"))

    def test_explicit_mode_touches_only_named_note(self):
        write_notes(self.root, a=trip_enex("Alpha"), b=trip_enex("Beta"))
        build.build(self.root)
        (self.root / "beta" / "KEEP").write_text("x")
        manifest = (self.root / "site.json").read_bytes()
        (self.root / "notes" / "a.enex").write_bytes(trip_enex("Alpha", dates="2020/1/1-2020/1/9"))
        build.build(self.root, explicit=[self.root / "notes" / "a.enex"])
        self.assertTrue((self.root / "beta" / "KEEP").exists())
        self.assertEqual((self.root / "site.json").read_bytes(), manifest)
        self.assertIn("2020/1/9", (self.root / "alpha" / "index.html").read_text(encoding="utf-8"))

    def test_slug_collisions_are_fatal_before_writing(self):
        (self.root / "notes" / "x.enex").write_bytes(trip_enex("Same Place"))
        (self.root / "notes" / "y.enex").write_bytes(trip_enex("Same Place"))
        with self.assertRaises(build.BuildError):
            build.build(self.root)
        self.assertFalse((self.root / "same-place").exists())

    def test_reserved_slug_is_fatal(self):
        write_notes(self.root, a=trip_enex("assets"))
        with self.assertRaises(build.BuildError):
            build.build(self.root)

    def test_missing_hash_aborts_atomically(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        build.build(self.root)
        sentinel = self.root / "alpha" / "KEEP"; sentinel.write_text("x")
        bad = make_enex("Itinerary&Tally(Bad, 2020/1/1-2020/1/2)",
                        '<en-note><en-media type="image/jpeg" hash="deadbeef"/></en-note>')
        (self.root / "notes" / "bad.enex").write_bytes(bad)
        with self.assertRaises(build.BuildError):
            build.build(self.root)
        self.assertTrue(sentinel.exists())
        self.assertFalse((self.root / "bad").exists())

    def test_non_matching_titles_are_skipped(self):
        write_notes(self.root, a=trip_enex("Alpha"))
        (self.root / "notes" / "junk.enex").write_bytes(make_enex("Shopping", "<en-note/>"))
        r = build.build(self.root)
        self.assertEqual(r.rebuilt, ["alpha"])
```

- [ ] **Step 2: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: FAIL (`build` missing).

- [ ] **Step 3: Implement `build`, `main`, manifest read/write**

Follow the Behavior list exactly. Details that matter:
- `trip_from_note`: `split_title` → `None` means skip; `start,end = parse_date_range(dates_text) or (None,None)`; days = `days_from_body(enml)` else `(end-start).days+1` if both else `None`.
- Slug lookup in manifest is by slug; when unchanged, use the freshly parsed `Trip` for index/manifest but do not touch its directory.
- `fingerprint` is the SHA-256 of the *source .enex file bytes* (all notes from one file share it).
- Write helpers: `_write_atomic(path, text)` (temp file in same dir + `os.replace`), `_write_json(path, obj)` with `json.dumps(..., ensure_ascii=False, indent=2, sort_keys=True) + "\n"`.
- `main`: no args → `build(Path(__file__).resolve().parent.parent)`; args → explicit mode with those paths; print `BuildError` to stderr and return `1`; success returns `0`; `sys.exit(main())` under `__main__`.

- [ ] **Step 4: Run the whole suite**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: incremental atomic build with fingerprint manifest"
```

---

### Task 8: README, real sample, end-to-end verification

**Files:**
- Create: `README.md`
- Create: `notes/Itinerary&Tally(ItalySwitzerlandCzech Republic, 2017429-2017515).enex` (copied from `samples/`)
- Generated: `italy-switzerland-czech-republic/**`, `assets/site.css`, `site.json`, `index.html`

**Interfaces:**
- Consumes: the finished CLI.
- Produces: a working local site and the documented daily workflow.

- [ ] **Step 1: Seed `notes/` from the sample**

```bash
mkdir -p notes
cp "samples/Itinerary&Tally(ItalySwitzerlandCzech Republic, 2017429-2017515).enex" notes/
```

- [ ] **Step 2: Run the full build**

```bash
PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py
```
Expected: `rebuilt italy-switzerland-czech-republic`; directories `italy-switzerland-czech-republic/images/01.jpg` … `09.jpg` exist; root `index.html`, `site.json`, `assets/site.css` exist.

- [ ] **Step 3: Verify the spec's content invariants on the generated page**

```bash
PYTHONIOENCODING=utf-8 C:/Python314/python - <<'PY'
import pathlib, re
p = pathlib.Path("italy-switzerland-czech-republic/index.html").read_text(encoding="utf-8")
checks = {
    "images": len(re.findall(r'class="note-img"', p)),
    "city": len(re.findall(r'class="h-city"', p)),
    "spot": len(re.findall(r'class="h-spot"', p)),
    "tip": len(re.findall(r'class="h-tip"', p)),
    "residue": p.count("<en-media"),
    "subtotal": len(re.findall(r'class="subtotal"', p)),
    "total_rows": len(re.findall(r'class="total-row"', p)),
}
assert checks["images"] == 9, checks
assert checks["city"] == 6, checks
assert checks["spot"] == 37, checks
assert checks["tip"] == 1, checks
assert checks["residue"] == 0, checks
assert checks["subtotal"] == 3, checks
assert checks["total_rows"] == 5, checks
print("OK", checks)
PY
```
Expected: `OK {…}` with the asserted numbers (`total_rows` = 4 `Total` rows + 1 `Payment from LCC`).

- [ ] **Step 3b: Confirm no raw currency markup survived in the Tally**

```bash
grep -c 'color:rgb(38, 38, 38)' "italy-switzerland-czech-republic/index.html"; grep -o '<span class="money">[^<]*</span>' "italy-switzerland-czech-republic/index.html" | head -20
```
Expected: first command prints `0`; the money spans include `Kč…` amounts and `€40` formed from the split `<span>€</span>40`, none left as bare text.

- [ ] **Step 4: Verify determinism and incrementality**

```bash
PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py
```
Expected: `unchanged italy-switzerland-czech-republic`, and `git status --porcelain` shows no modifications to the trip directory.

- [ ] **Step 5: Write `README.md`**

Sections: what the site is; live URL placeholder to fill after Pages is enabled; daily flow (write in Evernote → export ENEX → put in `notes/` → run the `travel-guide` skill or `PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py` → review → commit); deleting/renaming a trip (delete/replace the `.enex`, rerun); local preview (`python -m http.server` at repo root, then `http://localhost:8000`); directory-structure table; note that `samples/` and `cred.json` are never committed.

- [ ] **Step 6: Commit**

```bash
git add README.md notes/ assets/ site.json index.html italy-switzerland-czech-republic
git commit -m "feat: generate Italy 2017 site and document the workflow"
```

---

### Task 9: `travel-guide` skill

**Files:**
- Create: `.claude/skills/travel-guide/SKILL.md`

**Interfaces:**
- Consumes: `tools/build.py`, `site.json`, git.
- Produces: the user-facing trigger "帮我新增/删除（更新了 xx）".

- [ ] **Step 1: Write `SKILL.md`**

Frontmatter:

```yaml
---
name: travel-guide
description: Use when the user adds, updates, or removes Evernote travel .enex files in notes/ and asks to update the itinerary site ("帮我新增/删除/重建", "I exported a new trip"). Rebuilds only changed trips, summarizes, and commits.
---
```

Body instructions (imperative, exact):
1. **Read state**: `git status --porcelain notes/` and `git diff --stat notes/`; classify untracked/modified/deleted `.enex`; read `site.json` to list current trips. Never guess intent; if a file appears with an unexpected name/title, ask first.
2. **Rebuild**: run `PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py` (full incremental). If it exits non-zero, show the error and stop — do not commit. Only use explicit-path mode when the user asks to regenerate specific trips.
3. **Summarize**: from the build output plus git, report new trips, removed trips, changed trips, and image counts added/removed; state which slugs were actually rebuilt vs unchanged.
4. **Commit**: after the user confirms, `git add` only `notes/`, the affected trip directories, `site.json`, `index.html`, `assets/`. Re-check `git status` before adding and refuse to stage `samples/` or `cred.json`. Use a message naming the trips.
5. **Push**: only if `git remote` shows a remote **and** the user explicitly confirms a second time.

Constraints: never touch Evernote tokens or APIs; never stage ignored paths; page rebuilds are fingerprint-based, so an unchanged `.enex` must remain untouched.

- [ ] **Step 2: Verify the skill file is discoverable and self-consistent**

Run:
```bash
test -f .claude/skills/travel-guide/SKILL.md && grep -q "tools/build.py" .claude/skills/travel-guide/SKILL.md && echo SKILL_OK
```
Expected: `SKILL_OK`.

- [ ] **Step 3: Commit**

```bash
git add .claude/skills/travel-guide/SKILL.md
git commit -m "feat: add travel-guide skill for incremental rebuild and commit"
```

---

## Self-Review

- **Spec coverage:** §4 model → Tasks 3–4; §5 layout/tokens/breakpoints → Task 6; §6 structure/slug/date/day/index → Tasks 2, 6, 7; §7 converter 1–8 → Tasks 3, 4, 5, 7; §8 skill → Task 9; §8.1 README → Task 8; §9 verification → Task 8 (counts corrected to 6/37/1). Publishing tree and commit rules → Tasks 1, 4, 8, 9.
- **Step scan:** every step names one action; test/code/verify/commit each checkable. No TBDs.
- **Type consistency:** `Trip` fields used identically in Tasks 6–7; `convert_body` returns `Converted` consumed in 7; `Resource.md5` keyed lowercase everywhere.
- **Review Focus:** items 1–5 each have tests in Tasks 3, 4, 2/4/5/6, 4/7, 3/7 as annotated.
- **Proportion:** plan is test-and-signature driven; the only verbatim bodies are the fixed CSS and render skeletons, which the spec pins.

## Execution Handoff

After approval, implement task-by-task. Recommended: **Native** (superpowers:executing-plans) — the tasks form one sequential file with tightly coupled interfaces, so a fresh context per task adds cost without much independent judgment; the plan already carries the exact assertions.