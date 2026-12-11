import base64
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen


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

EXT_MIME = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}


def ext_for(mime):
    return MIME_EXT.get(mime, "bin")


def mime_for_name(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return EXT_MIME.get(ext, "application/octet-stream")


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


_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
_ATTR_RE = re.compile(r"""\b([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"([^"]*)\"""")
_SRC_RE = re.compile(r"""\bsrc\s*=\s*"[^"]*\"""", re.I)


def _attr(tag, name):
    for m in _ATTR_RE.finditer(tag):
        if m.group(1).lower() == name:
            return m.group(2)
    return None


def _replace_src(tag, value):
    quoted = html.escape(value, quote=True)
    if _SRC_RE.search(tag):
        return _SRC_RE.sub(f'src="{quoted}"', tag, count=1)
    return re.sub(r"<img\b", f'<img src="{quoted}"', tag, count=1, flags=re.I)


def decode_data_uri(uri):
    head, _, payload = uri.partition(",")
    meta = head[len("data:"):]
    mime = meta.split(";", 1)[0] or "image/png"
    if ";base64" in meta:
        data = base64.b64decode(re.sub(r"\s+", "", payload))
    else:
        data = unquote(payload).encode("latin-1")
    return data, ext_for(mime)


def fetch_remote_image(url, fetch):
    with fetch(url, timeout=30) as resp:
        data = resp.read()
        ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
    return data, ext_for(ctype)


def remote_filename(url, ext):
    base = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-") or "image"
    if "." not in base:
        base = f"{base}.{ext}"
    return base


def _unique_name(name, taken):
    if name not in taken:
        return name
    stem, dot, ext = name.rpartition(".")
    for i in range(2, 10000):
        cand = f"{stem}-{i}.{ext}" if dot else f"{name}-{i}"
        if cand not in taken:
            return cand
    raise BuildError(f"cannot find a free name for {name}")


def load_html_note(path, fetch=urlopen):
    """Normalize an Evernote HTML export in place and read it as a Note.

    Image srcs are rewritten to the note's companion folder so the exported
    file opens correctly on its own; remote images are downloaded once and
    stored there.
    """
    text = path.read_text(encoding="utf-8-sig")
    folder = path.with_suffix("")
    folder_name = folder.name
    local = {}
    if folder.is_dir():
        for f in folder.iterdir():
            if f.is_file():
                local[f.name] = f
    changed = False
    referenced = {}

    def resolve(tag):
        nonlocal changed
        src = _attr(tag, "src")
        if src is None:
            return None
        src = src.strip()
        if src.startswith("data:"):
            data, ext = decode_data_uri(src)
            fname = _unique_name(f"image.{ext}", local)
            folder.mkdir(exist_ok=True)
            (folder / fname).write_bytes(data)
            local[fname] = folder / fname
        elif src.startswith(("http://", "https://")):
            data, ext = fetch_remote_image(src, fetch)
            fname = remote_filename(src, ext)
            folder.mkdir(exist_ok=True)
            if not (folder / fname).exists():
                (folder / fname).write_bytes(data)
            local[fname] = folder / fname
        else:
            base = unquote(urlsplit(src).path.replace("\\", "/").rsplit("/", 1)[-1])
            if base not in local:
                raise BuildError(
                    f"missing local image '{src}' referenced by {path.name}")
            fname = base
        new_src = f"{folder_name}/{fname}"
        if new_src != src:
            tag = _replace_src(tag, new_src)
            changed = True
        data = local[fname].read_bytes()
        md5 = hashlib.md5(data).hexdigest()
        referenced[fname] = (md5, mime_for_name(fname), data)
        return tag, md5

    def rewrite(m):
        resolved = resolve(m.group(0))
        return m.group(0) if resolved is None else resolved[0]

    rewritten = _IMG_TAG_RE.sub(rewrite, text)
    if changed:
        path.write_text(rewritten, encoding="utf-8", newline="\n")

    def to_media(m):
        resolved = resolve(m.group(0))
        return m.group(0) if resolved is None else f'<en-media hash="{resolved[1]}"/>'

    body = _IMG_TAG_RE.sub(to_media, rewritten)

    bm = re.search(r"<body\b[^>]*>(.*)</body>", body, re.S | re.I)
    inner = bm.group(1) if bm else body
    inner = re.sub(r'<a\s+name="[^"]*"\s*/?>\s*', "", inner, flags=re.I)

    resources = []
    digest = hashlib.sha256()
    digest.update(body.encode("utf-8"))
    for fname in sorted(referenced):
        md5, mime, data = referenced[fname]
        digest.update(fname.encode("utf-8") + b"\0" + data)
        resources.append(Resource(mime, data, md5))
    return Note(path.stem, inner, resources), digest.hexdigest()


def load_sources(path, fetch=urlopen):
    if path.suffix.lower() == ".html":
        note, fingerprint = load_html_note(path, fetch)
        return [(note, fingerprint)]
    data = path.read_bytes()
    fingerprint = hashlib.sha256(data).hexdigest()
    return [(note, fingerprint) for note in parse_enex(data)]

_TITLE_RE = re.compile(r"^Itinerary&Tally\((.*)\)\s*$")
_DATE = r"(\d{4})[./](\d{1,2})[./](\d{1,2})"
_RANGE_RE = re.compile(_DATE + r"\s*[-–—~]\s*" + _DATE)
_COMPACT_DATE = r"(\d{4})(\d{2})(\d{2})"
_COMPACT_RANGE_RE = re.compile(_COMPACT_DATE + r"\s*[-–—~]\s*" + _COMPACT_DATE)
_TTL_RE = re.compile(r"TTL\s*(\d+)\s*天")


def _is_ascii_name(text):
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]*", text)) \
        and any(c.isalpha() for c in text)


def split_title(title):
    m = _TITLE_RE.match(title.strip())
    if not m:
        return None
    inner = m.group(1)
    rm = _RANGE_RE.search(inner) or _COMPACT_RANGE_RE.search(inner)
    if rm:
        names = inner[:rm.start()].rstrip().rstrip(",").strip()
        dates = inner[rm.start():].strip()
    else:
        if "," not in inner:
            return None
        names, dates = inner.rsplit(",", 1)
        names, dates = names.strip(), dates.strip()
    if not names:
        return None
    place, name = names, names
    if "," in names:
        head, tail = names.rsplit(",", 1)
        if head.strip() and _is_ascii_name(tail.strip()):
            place, name = head.strip(), tail.strip()
    start, end = parse_date_range(dates) or (None, None)
    return place, name, dates, start, end


def parse_date_range(text):
    m = _RANGE_RE.search(text) or _COMPACT_RANGE_RE.search(text)
    if not m:
        return None
    try:
        return (date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
                date(int(m.group(4)), int(m.group(5)), int(m.group(6))))
    except ValueError:
        return None


def slugify(place):
    return re.sub(r"[^a-z0-9]+", "-", place.lower()).strip("-")


def trip_slug(name, start):
    slug = slugify(name)
    if not slug:
        raise BuildError(
            f"cannot derive an ASCII slug from '{name}'; "
            "add an English name, e.g. (九寨沟, Jiuzhaigou, 2023/9/30-2023/10/6)")
    if start is not None:
        slug += f"-{start.isoformat()}"
    return slug


def days_from_body(enml):
    m = _TTL_RE.search(enml)
    return int(m.group(1)) if m else None


def format_dates(start, end, fallback):
    if start is None or end is None:
        return fallback
    return (f"{start.year:04d}/{start.month:02d}/{start.day:02d} – "
            f"{end.year:04d}/{end.month:02d}/{end.day:02d}")


@dataclass
class Converted:
    html: str
    files: list[tuple[str, bytes]] = field(default_factory=list)
    cover_image: str | None = None


_MEDIA_RE = re.compile(r'<en-media\b[^>]*?hash="([0-9a-fA-F]+)"[^>]*?/?>')
_DIV_RE = re.compile(r"<div\b[^>]*>((?:(?!<div\b).)*?)</div>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_HEAD_CLASS = {"▲": "h-city", "★": "h-spot", "※": "h-tip"}
_IMG_ROW_RE = re.compile(r"((?:<img class=\"note-img\"[^>]*>\s*)+)")


def convert_body(enml, resources_by_md5, prefix):
    s = enml
    s = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", s)
    s = re.sub(r"^\s*<!DOCTYPE[^>]*>\s*", "", s)
    s = re.sub(r"^\s*<en-note\b[^>]*>", "", s, count=1)
    s = re.sub(r"</en-note>\s*$", "", s)
    s = re.sub(r"<br\s*(?:clear=\"[^\"]*\")?\s*/?>", "<br>", s, flags=re.I)
    s = s.replace("color:rgb(38, 38, 38);", "").replace("color: rgb(38, 38, 38);", "")

    files = []
    names = {}
    largest = None
    missing = []

    def media(m):
        nonlocal largest
        h = m.group(1).lower()
        res = resources_by_md5.get(h)
        if res is None:
            missing.append(h)
            return ""
        if h not in names:
            names[h] = f"{len(files) + 1:02d}.{ext_for(res.mime)}"
            files.append((names[h], res.data))
        name = names[h]
        if res.mime.startswith("image/"):
            if largest is None or len(res.data) > largest[1]:
                largest = (name, len(res.data))
            return (f'<img class="note-img" src="{prefix}{name}"'
                    ' loading="lazy" alt="">')
        return f'<a class="file-link" href="{prefix}{name}">{name}</a>'

    s = _MEDIA_RE.sub(media, s)
    if missing:
        raise BuildError("missing media hash: " + ", ".join(sorted(set(missing))))
    cover_image = largest[0] if largest else None

    def heading(m):
        text = html.unescape(_TAG_RE.sub("", m.group(1))).lstrip()
        cls = _HEAD_CLASS.get(text[:1])
        if cls is None:
            return m.group(0)
        return f'<div class="{cls}">{m.group(1)}</div>'

    s = _DIV_RE.sub(heading, s)
    s = _IMG_ROW_RE.sub(
        lambda m: f'<div class="img-row">{m.group(1)}</div>', s)
    return Converted(s, files, cover_image)


_TALLY_HEAD_RE = re.compile(
    r'<div\b[^>]*>\s*(?:<b>\s*)?<span\b[^>]*>\s*Tally\s*[:：]?\s*</span>\s*(?:</b>\s*)?</div>'
    r'|<div\b[^>]*>\s*Tally\s*[:：]?\s*</div>'
    r'|<h1\b[^>]*>\s*(?:<span\b[^>]*>\s*)?Tally\s*[:：]?\s*(?:</span>\s*)?</h1>')
_MONEY_RE = re.compile(
    r"(?:(?:CHF|NT\$|HK\$|USD|Kč|[¥$€£₩])\s?[\d][\d,]*(?:\.\d+)?"
    r"|[\d][\d,]*(?:\.\d+)?\s?Kč)")


_VOID_TAGS = {"br", "img", "meta", "link", "col", "hr", "input", "source", "wbr"}


def _open_tags_at(text):
    """Return the still-open container tags at the end of `text`, outermost first."""
    stack = []
    for m in re.finditer(r"<(/?)([a-zA-Z][\w-]*)([^>]*?)(/?)>", text):
        closing, tag, _, self_closing = m.group(1), m.group(2).lower(), m.group(3), m.group(4)
        if tag in _VOID_TAGS or self_closing:
            continue
        if closing:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] == tag:
                    del stack[i:]
                    break
        else:
            stack.append((tag, m.group(0)))
    return stack


def split_tally(enml):
    """Split the Tally section out.

    HTML exports wrap the whole note in an outer <div><span>, so the Tally
    heading can sit inside containers that are still open. Close them at the
    end of the guide half (and reopen them in the tally half) so the two parts
    stay independent blocks instead of nesting the tally card in the note card.
    """
    m = _TALLY_HEAD_RE.search(enml)
    if not m:
        return enml, None
    prefix, suffix = enml[:m.start()], enml[m.end():]
    open_tags = _open_tags_at(prefix)
    closers = "".join(f"</{tag}>" for tag, _ in reversed(open_tags))
    openers = "".join(tag for _, tag in open_tags)
    return prefix + closers, openers + suffix


_CHECK_HEAD_RE = re.compile(
    r'<(?:div|h[1-6])\b[^>]*>\s*(?:<[^>]+>\s*)*'
    r'Check\s?list\s*(?:<[^>]+>\s*)*</(?:div|h[1-6])>',
    re.I)
_SECTION_HEAD_RE = re.compile(
    r'<(?:div|h[1-6])\b[^>]*>\s*(?:<[^>]+>\s*)*'
    r'(?:Address|Tally\s*[:：]?)\s*(?:<[^>]+>\s*)*</(?:div|h[1-6])>',
    re.I)


def strip_checklist(html_text):
    """Drop a 'Check list' section; keep any later Address/Tally section."""
    m = _CHECK_HEAD_RE.search(html_text)
    if not m:
        return html_text
    stop = _SECTION_HEAD_RE.search(html_text, m.end())
    head = html_text[:m.start()]
    open_tags = _open_tags_at(head)
    closers = "".join(f"</{tag}>" for tag, _ in reversed(open_tags))
    if not stop:
        return head + closers
    return head + closers + "".join(tag for _, tag in open_tags) + html_text[stop.start():]


def style_tally(html_text):
    s = re.sub(r"<span\b[^>]*>", "", html_text).replace("</span>", "")

    def row(m):
        text = _TAG_RE.sub("", m.group(1)).lstrip().lower()
        if text.startswith("sub-total") or text.startswith("sub total"):
            cls = "subtotal"
        elif text.startswith("total") or text.startswith("payment from "):
            cls = "total-row"
        else:
            return m.group(0)
        return f'<div class="{cls}">{m.group(1)}</div>'

    s = _DIV_RE.sub(row, s)
    parts = re.split(r"(<[^>]+>)", s)
    parts = [p if p.startswith("<") else _MONEY_RE.sub(
        lambda m: f'<span class="money">{m.group(0)}</span>', p) for p in parts]
    return "".join(parts)


@dataclass
class Trip:
    slug: str
    title: str
    place: str
    dates_text: str
    start: date | None
    end: date | None
    days: int | None
    cover: str | None
    fingerprint: str
    note: Note | None = None


SITE_CSS = """\
:root{
  --paper:#e9ece6;
  --surface:#f6f7f3;
  --ink:#14211c;
  --muted:#5d6b64;
  --faint:#8a958e;
  --rule:#c8d0c6;
  --pine:#1b635c;
  --pine-soft:#e2ece8;
  --clay:#a5502f;
  --rail:304px;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{
  margin:0;background:var(--paper);color:var(--ink);
  font:16.5px/1.8 "Noto Serif TC","Songti TC",serif;
  font-variant-numeric:tabular-nums;
}
a{color:var(--pine);text-decoration:none}
:focus-visible{outline:2px solid var(--pine);outline-offset:3px;border-radius:2px}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

/* shell */
.shell{display:grid;grid-template-columns:var(--rail) minmax(0,1fr);height:100vh}

/* rail */
.rail{
  border-right:1px solid var(--rule);
  overflow-y:auto;overscroll-behavior:contain;
  padding:34px 0 60px;
  scrollbar-width:none;
}
.rail::-webkit-scrollbar{display:none}
.brand{padding:0 26px 26px}
.brand h1{
  font:600 20px/1.3 "Newsreader","Noto Serif TC",serif;
  letter-spacing:.01em;margin:0 0 6px;
}
.brand .sub{color:var(--muted);font-size:12.5px;letter-spacing:.02em}
.year{
  display:flex;align-items:baseline;gap:14px;
  margin:30px 26px 6px;
  font:400 30px/1 "Newsreader",Georgia,serif;
  color:var(--ink);letter-spacing:-.01em;
}
.year::after{content:"";flex:1;height:1px;background:var(--rule);transform:translateY(-7px)}
.year:first-of-type{margin-top:6px}
.trip{
  display:block;padding:10px 26px 11px 24px;
  border-left:2px solid transparent;
  color:var(--ink);
}
.trip .row1{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.trip .name{font-size:15.5px;font-weight:600;line-height:1.45}
.trip .days{font-size:12px;color:var(--faint);white-space:nowrap;font-family:"Newsreader",serif}
.trip .dates{display:block;font-size:12.5px;color:var(--muted);margin-top:1px}
.trip:hover{background:rgba(27,99,92,.055)}
.trip[aria-current="true"]{border-left-color:var(--pine);background:var(--surface)}
.trip[aria-current="true"] .name{color:var(--pine)}

/* reading pane */
.pane{overflow-y:auto;overscroll-behavior:contain;background:var(--surface);scrollbar-width:thin}
.pane-head{
  position:sticky;top:0;z-index:2;background:var(--surface);
  border-bottom:1px solid var(--rule);
  padding:26px max(6vw,40px) 20px;
}
.pane-head .eyebrow{display:flex;align-items:baseline;justify-content:space-between;gap:16px}
.pane-head h2{font:600 30px/1.2 "Newsreader","Noto Serif TC",serif;margin:0;letter-spacing:-.005em}
.pane-head .open{font-size:12.5px;color:var(--muted);white-space:nowrap;
  border-bottom:1px solid var(--rule);padding-bottom:1px}
.pane-head .open:hover{color:var(--pine);border-color:var(--pine)}
.pane-head .meta{color:var(--muted);font-size:13.5px;margin-top:6px}

.doc{padding:34px max(6vw,40px) 96px}
.doc > p{max-width:46rem}
.doc p{margin:0 0 14px}
.doc h3{
  font-size:16px;font-weight:700;letter-spacing:.04em;
  margin:40px 0 14px;padding-bottom:8px;border-bottom:1px solid var(--rule);
}
.doc h3:first-child{margin-top:0}
.doc .note{background:none;padding:0;margin:0}
.doc .tally{padding:0;margin:34px 0 0}

/* city / spot structure inside a trip */
.h-city{font:600 24px/1.4 "Newsreader","Noto Serif TC",serif;color:var(--pine);
  margin:46px 0 10px;display:flex;align-items:baseline;gap:12px}
.h-city small{font:400 12.5px/1 "Newsreader",serif;color:var(--faint);letter-spacing:.02em}
.h-spot{font-size:17px;font-weight:700;margin:26px 0 8px}
.h-tip{
  font-size:14.5px;color:#6f5626;background:#f4efdf;
  border-left:3px solid #d9c486;padding:10px 14px;border-radius:2px;
  margin:16px 0;
}

/* data */
.note table{
  display:block;width:100%!important;overflow-x:auto;border-collapse:collapse;
  font-size:14px;margin:16px 0;border-top:2px solid var(--ink);
  -webkit-overflow-scrolling:touch;
}
.note td,.note th{
  padding:9px 12px;text-align:left;vertical-align:top;
  border-bottom:1px solid var(--rule);
}
.note th{font-size:12.5px;font-weight:600;color:var(--muted);letter-spacing:.05em}
.num{text-align:right}
.money{color:var(--clay);font-family:"Newsreader",serif;font-weight:500}

/* independent trip page */
header.hero{background:var(--surface);border-bottom:1px solid var(--rule);padding:34px 20px 26px}
.hero-inner{width:92%;max-width:1366px;margin:0 auto}
.hero h1{font:600 28px/1.25 "Newsreader","Noto Serif TC",serif;margin:10px 0 4px;letter-spacing:-.005em}
.back{color:var(--muted);font-size:13px}
.back:hover{color:var(--pine)}
.meta{color:var(--muted);font-size:13.5px}
.wrap{width:100%;margin:0 auto}
.note{background:var(--surface);padding:28px 20px;margin:0 auto}
.note div{margin:0 0 2px;word-break:break-word}
.note b{font-weight:700}
.note a{color:var(--pine);word-break:break-all}
.note h1{font:600 22px/1.4 "Newsreader","Noto Serif TC",serif;color:var(--pine);margin:32px 0 10px}
.note .img-row{display:block;margin:14px 0 16px;clear:both}
img.note-img{display:inline-block;vertical-align:top;max-width:100%;height:auto;
  border-radius:3px;margin:0 8px 8px 0}
.file-link{display:inline-block;margin:10px 0}
.tally{max-width:1366px;margin:0 auto;padding:0 20px 96px;
  border-top:1px solid var(--rule);padding-top:28px}
.tally .sec-title{font-size:16px;font-weight:700;letter-spacing:.04em;
  margin:0 0 14px;padding-bottom:8px;border-bottom:1px solid var(--rule)}
.subtotal{font-weight:700;border-top:1px solid var(--rule);padding-top:6px;margin:10px 0!important}
.total-row{font-size:17px;font-weight:700;border-top:2px solid var(--ink);padding-top:8px;margin-top:12px!important}
.to-top{position:fixed;
  right:20px;bottom:20px;z-index:3;padding:10px 16px;
  border-radius:999px;background:var(--pine);color:var(--surface);
  font-size:13px;box-shadow:0 2px 10px rgba(20,33,28,.18);
}
.to-top:hover{background:var(--ink)}
.placeholder{color:var(--faint);font-size:14.5px;border:1px dashed var(--rule);padding:22px;border-radius:3px}
.empty{color:var(--muted);padding:34px}
figure{margin:22px 0}
figure img{display:block;width:100%;height:auto;border-radius:3px}
figcaption{font-size:12.5px;color:var(--faint);margin-top:8px}

@media(max-width:959px){
  .shell{display:block;height:auto}
  .pane{display:none}
  .rail{border-right:0;overflow:visible;padding:28px 0 48px}
  .brand{padding:0 20px 20px}
  .year{margin:26px 20px 4px;font-size:26px}
  .trip{padding:13px 20px 14px 18px;border-left-width:0;
    border-bottom:1px solid rgba(200,208,198,.55)}
  .trip[aria-current="true"]{border-left-width:0;background:var(--pine-soft)}
}
@media(min-width:960px){
  .note{padding:40px max(6vw,40px)}
  header.hero{padding:48px 20px 34px}
  .hero-inner{max-width:900px}
  .tally{max-width:900px;padding-left:max(6vw,40px);padding-right:max(6vw,40px)}
  img.note-img{max-width:960px}
}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""


def display_dates(trip):
    text = format_dates(trip.start, trip.end, trip.dates_text)
    if trip.days is not None:
        text += f" · {trip.days} 天"
    return text


def index_order(trips):
    def key(t):
        if t.end is not None:
            return (0, -t.end.toordinal(), "")
        return (1, 0, t.place.lower())
    return sorted(trips, key=key)


_TALLY_BLOCK = ('<section class="tally"><h2 class="sec-title">Tally 帳目</h2>'
                "{}</section>")

FONT_LINKS = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
              '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
              '<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=Noto+Serif+TC:wght@400;600;700&display=swap" rel="stylesheet">')


def render_body_fragment(trip, guide_html, tally_html):
    frag = f'<div class="note">{guide_html}</div>'
    if tally_html is not None:
        frag += _TALLY_BLOCK.format(tally_html)
    return re.sub(r'\b(src|href)="images/',
                  rf'\1="trips/{trip.slug}/images/', frag)


def render_trip_page(trip, guide_html, tally_html):
    place = html.escape(trip.place)
    meta = display_dates(trip)
    meta_html = f'<div class="meta">{html.escape(meta)}</div>' if meta else ""
    tally = ""
    if tally_html is not None:
        tally = _TALLY_BLOCK.format(tally_html)
    return (
        '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{place}</title>"
        + FONT_LINKS +
        '<link rel="stylesheet" href="../../assets/site.css"></head><body>'
        '<header class="hero" id="top"><div class="hero-inner">'
        '<a class="back" href="../../index.html">← 全部行程</a>'
        f"<h1>{place}</h1>{meta_html}</div></header>"
        f'<main class="wrap"><div class="note">{guide_html}</div>'
        + tally +
        '<a class="to-top" href="#top">↑ 回到顶部</a></main></body></html>')


def index_year(trip):
    if trip.end is not None:
        return trip.end.year
    if trip.start is not None:
        return trip.start.year
    return None


def render_index(trips):
    ordered = index_order(trips)
    if not ordered:
        return (
            '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>旅行攻略</title>" + FONT_LINKS +
            '<link rel="stylesheet" href="assets/site.css"></head>'
            '<body><p class="empty">还没有行程</p></body></html>')

    items = []
    current = object()
    for t in ordered:
        year = index_year(t)
        if year != current:
            current = year
            items.append(f'<div class="year">{year if year is not None else "未标日期"}</div>')
        slug = html.escape(t.slug)
        place = html.escape(t.place)
        meta = html.escape(display_dates(t))
        days = f'<span class="days">{t.days} 天</span>' if t.days is not None else ""
        items.append(
            f'<a class="trip" href="trips/{slug}/index.html" data-slug="{slug}"'
            f' data-title="{place}" data-meta="{meta}">'
            f'<span class="row1"><span class="name">{place}</span>{days}</span>'
            f'<span class="dates">{meta}</span></a>')
    rail_items = "".join(items)

    latest = ordered[0]
    latest_slug = html.escape(latest.slug)
    latest_title = html.escape(latest.place)
    latest_meta = html.escape(display_dates(latest))

    return (
        '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>旅行攻略</title>" + FONT_LINKS +
        '<link rel="stylesheet" href="assets/site.css"></head><body>'
        '<div class="shell">'
        '<aside class="rail" aria-label="行程列表">'
        '<div class="brand"><h1>旅行攻略</h1>'
        f'<div class="sub">{len(ordered)} 篇</div></div>'
        f'<nav id="trips">{rail_items}</nav></aside>'
        '<main class="pane" id="pane">'
        '<div class="pane-head"><div class="eyebrow">'
        f'<h2 id="ph-title">{latest_title}</h2>'
        f'<a class="open" id="ph-open" href="trips/{latest_slug}/index.html">在单独页面打开</a>'
        f'</div><div class="meta" id="ph-meta">{latest_meta}</div></div>'
        '<div class="pane-body" id="pane-body">'
        '<p class="placeholder">选择左侧行程阅读。</p></div>'
        "</main></div>"
        + _INDEX_SCRIPT +
        "</body></html>")


_INDEX_SCRIPT = """<script>
(function () {
  var wide = matchMedia("(min-width:960px)");
  var pane = document.getElementById("pane");
  var paneBody = document.getElementById("pane-body");
  var titleEl = document.getElementById("ph-title");
  var metaEl = document.getElementById("ph-meta");
  var openEl = document.getElementById("ph-open");
  var links = [].slice.call(document.querySelectorAll(".trip"));
  var bySlug = {};
  links.forEach(function (a) { bySlug[a.dataset.slug] = a; });
  var ctrl = null;
  var first = true;

  function skeleton() {
    paneBody.innerHTML = '<p class="placeholder">载入中…</p>';
  }

  function fail(slug) {
    paneBody.innerHTML = '<p class="placeholder">这篇行程暂时载入失败。'
      + '<a href="trips/' + slug + '/index.html">在单独页面打开</a></p>';
  }

  function mark(slug) {
    links.forEach(function (a) {
      a.setAttribute("aria-current", a.dataset.slug === slug ? "true" : "false");
    });
    var a = bySlug[slug];
    if (a && first) { a.scrollIntoView({ block: "nearest" }); first = false; }
  }

  function load(slug) {
    if (!wide.matches) return;
    var a = bySlug[slug] || links[0];
    if (!a) return;
    slug = a.dataset.slug;
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();
    var signal = ctrl.signal;

    skeleton();
    fetch("trips/" + slug + "/body.html", { signal: signal })
      .then(function (r) { if (!r.ok) throw 0; return r.text(); })
      .then(function (t) {
        paneBody.innerHTML = '<article class="doc">' + t + '</article>';
        titleEl.textContent = a.dataset.title;
        metaEl.textContent = a.dataset.meta;
        openEl.href = "trips/" + slug + "/index.html";
        document.title = a.dataset.title + " · 旅行攻略";
        mark(slug);
        pane.scrollTop = 0;
        try { history.replaceState(null, "", "#" + slug); } catch (e) {}
      })
      .catch(function (e) {
        if (e && e.name === "AbortError") return;
        fail(slug);
      });
  }

  document.getElementById("trips").addEventListener("click", function (e) {
    var a = e.target.closest(".trip");
    if (!a || !wide.matches) return;
    e.preventDefault();
    load(a.dataset.slug);
  });

  window.addEventListener("hashchange", function () {
    load(location.hash.slice(1));
  });

  wide.addEventListener("change", function () {
    if (wide.matches) load(location.hash.slice(1));
  });

  if (wide.matches) load(location.hash.slice(1));
})();
</script>"""


RESERVED = {"assets", "notes", "tools", "docs", "samples", "trips", ".git"}


def trip_from_note(note):
    split = split_title(note.title)
    if split is None:
        return None
    place, name, dates_text, start, end = split
    days = days_from_body(note.enml)
    if days is None and start is not None and end is not None:
        days = (end - start).days + 1
    slug = trip_slug(name, start)
    return Trip(slug=slug, title=note.title, place=place, dates_text=dates_text,
                start=start, end=end, days=days, cover=None, fingerprint="")


def trip_to_dict(trip):
    return {
        "slug": trip.slug,
        "title": trip.title,
        "place": trip.place,
        "dates_text": trip.dates_text,
        "start": trip.start.isoformat() if trip.start else None,
        "end": trip.end.isoformat() if trip.end else None,
        "days": trip.days,
        "cover": trip.cover,
        "fingerprint": trip.fingerprint,
    }


def _parse_date(value):
    return date.fromisoformat(value) if value else None


def load_manifest(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        trips = {}
        for item in data.get("trips", []):
            trips[item["slug"]] = Trip(
                slug=item["slug"], title=item["title"], place=item["place"],
                dates_text=item["dates_text"],
                start=_parse_date(item.get("start")),
                end=_parse_date(item.get("end")),
                days=item.get("days"), cover=item.get("cover"),
                fingerprint=item["fingerprint"])
        return trips
    except (ValueError, KeyError, TypeError) as e:
        raise BuildError(f"malformed manifest {path}: {e}")


@dataclass
class BuildReport:
    rebuilt: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def _write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _write_json(path, obj):
    _write_atomic(path, json.dumps(obj, ensure_ascii=False, indent=2,
                                   sort_keys=True) + "\n")


def _scan(root, explicit):
    if explicit:
        return list(explicit)
    notes_dir = root / "notes"
    if not notes_dir.is_dir():
        raise BuildError("notes/ directory not found")
    return sorted(list(notes_dir.glob("*.enex")) + list(notes_dir.glob("*.html")))


def _collect_trips(files, fetch=urlopen):
    trips = {}
    skipped = 0
    for path in files:
        for note, fingerprint in load_sources(path, fetch):
            trip = trip_from_note(note)
            if trip is None:
                skipped += 1
                continue
            if trip.slug in trips:
                raise BuildError(
                    f"duplicate slug '{trip.slug}': "
                    f"{trips[trip.slug].title} / {note.title}")
            trip.fingerprint = fingerprint
            trip.note = note
            trips[trip.slug] = trip
    return trips, skipped


def _render_trip(root, trip):
    converted = convert_body(trip.note.enml, {r.md5: r for r in trip.note.resources},
                             "images/")
    guide, tally = split_tally(converted.html)
    guide = strip_checklist(guide)
    tally_html = style_tally(strip_checklist(tally)) if tally is not None else None
    trip.cover = f"images/{converted.cover_image}" if converted.cover_image else None
    return (converted.files, render_trip_page(trip, guide, tally_html),
            render_body_fragment(trip, guide, tally_html))


def _stage(root, trips):
    tmp = Path(tempfile.mkdtemp(prefix=".build-tmp-", dir=root))
    try:
        for slug, trip in trips.items():
            files, page, fragment = _render_trip(root, trip)
            d = tmp / slug
            (d / "images").mkdir(parents=True)
            for name, data in files:
                (d / "images" / name).write_bytes(data)
            (d / "index.html").write_text(page, encoding="utf-8", newline="\n")
            (d / "body.html").write_text(fragment, encoding="utf-8", newline="\n")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return tmp


def build(root, explicit=None, fetch=urlopen):
    root = Path(root)
    files = _scan(root, explicit)
    trips, skipped = _collect_trips(files, fetch)
    manifest = load_manifest(root / "site.json")
    report = BuildReport()

    to_build = {}
    for slug, trip in trips.items():
        old = manifest.get(slug)
        if (explicit or old is None or old.fingerprint != trip.fingerprint
                or not (root / "trips" / slug).is_dir()
                or not (root / "trips" / slug / "body.html").exists()):
            to_build[slug] = trip
            report.rebuilt.append(slug)
        else:
            trip.cover = old.cover
            report.unchanged.append(slug)

    tmp = _stage(root, to_build)
    try:
        for slug in to_build:
            shutil.rmtree(root / "trips" / slug, ignore_errors=True)
            shutil.move(str(tmp / slug), str(root / "trips" / slug))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if skipped:
        print(f"skipped {skipped} note(s) with non-matching title")

    if explicit:
        for slug in sorted(report.rebuilt):
            print(f"rebuilt {slug}")
        return report

    for slug in sorted(manifest):
        if slug not in trips:
            shutil.rmtree(root / "trips" / slug, ignore_errors=True)
            report.removed.append(slug)

    (root / "trips").mkdir(exist_ok=True)
    (root / "assets").mkdir(exist_ok=True)
    _write_atomic(root / "assets" / "site.css", SITE_CSS)
    _write_json(root / "site.json",
                {"version": 1,
                 "trips": [trip_to_dict(trips[s]) for s in sorted(trips)]})
    _write_atomic(root / "index.html", render_index(list(trips.values())))

    for slug in sorted(report.rebuilt):
        print(f"rebuilt {slug}")
    for slug in sorted(report.unchanged):
        print(f"unchanged {slug}")
    for slug in sorted(report.removed):
        print(f"removed {slug}")
    return report


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    root = Path(__file__).resolve().parent.parent
    try:
        if args:
            build(root, explicit=[Path(a) for a in args])
        else:
            build(root)
    except BuildError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())