import base64
import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import date


class BuildError(Exception):
    pass


@dataclass
class Resource:
    mime: str
    data: bytes
    md5: str


@dataclass
class Note:
    title: str
    enml: str
    resources: list[Resource] = field(default_factory=list)


MIME_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
}


def ext_for(mime):
    return MIME_EXT.get(mime, "bin")


def parse_enex(data):
    text = data.decode("utf-8-sig")
    notes = []
    for block in re.findall(r"<note>(.*?)</note>", text, re.S):
        tm = re.search(r"<title>(.*?)</title>", block, re.S)
        if not tm:
            raise BuildError("note without title")
        title = html.unescape(tm.group(1))
        cm = re.search(r"<content>(.*?)</content>", block, re.S)
        if not cm:
            raise BuildError(f"note without content: {title}")
        content = cm.group(1)
        if "<![CDATA[" in content:
            content = content.split("<![CDATA[", 1)[1].rsplit("]]>", 1)[0]
        enml = html.unescape(content)
        resources = []
        for rblock in re.findall(r"<resource>(.*?)</resource>", block, re.S):
            mm = re.search(r"<mime>(.*?)</mime>", rblock, re.S)
            dm = re.search(r"<data[^>]*>(.*?)</data>", rblock, re.S)
            if not mm or not dm:
                raise BuildError(f"resource without mime or data: {title}")
            raw = base64.b64decode(re.sub(r"\s+", "", dm.group(1)))
            resources.append(
                Resource(mm.group(1).strip(), raw, hashlib.md5(raw).hexdigest()))
        notes.append(Note(title, enml, resources))
    return notes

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


@dataclass
class Converted:
    html: str
    files: list[tuple[str, bytes]] = field(default_factory=list)
    first_image: str | None = None


_MEDIA_RE = re.compile(r'<en-media\b[^>]*?hash="([0-9a-fA-F]+)"[^>]*?/?>')
_DIV_RE = re.compile(r"<div>((?:(?!<div>).)*?)</div>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_HEAD_CLASS = {"▲": "h-city", "★": "h-spot", "※": "h-tip"}


def convert_body(enml, resources_by_md5, prefix):
    s = enml
    s = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", s)
    s = re.sub(r"^\s*<!DOCTYPE[^>]*>\s*", "", s)
    s = re.sub(r"^\s*<en-note\b[^>]*>", "", s, count=1)
    s = re.sub(r"</en-note>\s*$", "", s)
    s = s.replace("<br/>", "<br>").replace("<br />", "<br>")
    s = s.replace("color:rgb(38, 38, 38);", "").replace("color: rgb(38, 38, 38);", "")

    files = []
    first_image = None
    missing = []

    def media(m):
        nonlocal first_image
        h = m.group(1).lower()
        res = resources_by_md5.get(h)
        if res is None:
            missing.append(h)
            return ""
        name = f"{len(files) + 1:02d}.{ext_for(res.mime)}"
        files.append((name, res.data))
        if res.mime.startswith("image/"):
            if first_image is None:
                first_image = name
            return (f'<img class="note-img" src="{prefix}{name}"'
                    ' loading="lazy" alt="">')
        return f'<a class="file-link" href="{prefix}{name}">{name}</a>'

    s = _MEDIA_RE.sub(media, s)
    if missing:
        raise BuildError("missing media hash: " + ", ".join(sorted(set(missing))))

    def heading(m):
        text = html.unescape(_TAG_RE.sub("", m.group(1))).lstrip()
        cls = _HEAD_CLASS.get(text[:1])
        if cls is None:
            return m.group(0)
        return f'<div class="{cls}">{m.group(1)}</div>'

    s = _DIV_RE.sub(heading, s)
    return Converted(s, files, first_image)


_TALLY_HEAD_RE = re.compile(
    r'<div><b><span style="font-size:\s*18px;">Tally</span></b></div>')
_MONEY_RE = re.compile(
    r"(?:(?:CHF|NT\$|HK\$|USD|Kč|[¥$€£₩])\s?[\d][\d,]*(?:\.\d+)?"
    r"|[\d][\d,]*(?:\.\d+)?\s?Kč)")


def split_tally(enml):
    m = _TALLY_HEAD_RE.search(enml)
    if not m:
        return enml, None
    return enml[:m.start()], enml[m.end():]


def style_tally(html_text):
    s = re.sub(r"<span\b[^>]*>", "", html_text).replace("</span>", "")

    def row(m):
        text = _TAG_RE.sub("", m.group(1)).lstrip()
        if text.startswith("Sub-Total"):
            cls = "subtotal"
        elif text.startswith("Total") or text.startswith("Payment from "):
            cls = "total-row"
        else:
            return m.group(0)
        return f'<div class="{cls}">{m.group(1)}</div>'

    s = _DIV_RE.sub(row, s)
    parts = re.split(r"(<[^>]+>)", s)
    parts = [p if p.startswith("<") else _MONEY_RE.sub(
        lambda m: f'<span class="money">{m.group(0)}</span>', p) for p in parts]
    return "".join(parts)