# 双栏行程站 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 首页在 PC 上变为左索引 + 右正文的双栏阅读器，全部页面换成新的“旅行档案册”视觉，日期统一补零。

**Architecture:** `tools/build.py` 除现有 `index.html` 与 `trips/<slug>/index.html` 外，再为每篇行程输出 `trips/<slug>/body.html` 正文片段；首页内联少量 JS，在 `matchMedia('(min-width:960px)')` 命中时 fetch 片段注入右栏，否则按普通链接跳转。样式集中在 `SITE_CSS`（构建时写入 `assets/site.css`），以 `docs/mockups/home-split.html` 为视觉基准。

**Tech Stack:** Python 3 标准库、unittest、原生 HTML/CSS/JS、Google Fonts（Newsreader + Noto Serif TC）。

**Spec:** `docs/superpowers/specs/2026-12-11-split-layout-design.md`

## Global Constraints

- 构建命令：`PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py`；测试：`PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`。
- 不改 `.enex` / `.html` 解析逻辑（`parse_enex`、`load_html_note`、`split_title`、`convert_body` 不动）。
- 日期输出格式固定为 `yyyy/mm/dd – yyyy/mm/dd`（月、日均两位补零，两端都带年份）。
- 样式令牌（必须逐字使用）：
  `--paper:#e9ece6` `--surface:#f6f7f3` `--ink:#14211c` `--muted:#5d6b64`
  `--faint:#8a958e` `--rule:#c8d0c6` `--pine:#1b635c` `--pine-soft:#e2ece8`
  `--clay:#a5502f`；赭红 `--clay` 只用于金额。
- 字体：`font:16.5px/1.8 "Noto Serif TC","Songti TC",serif`；拉丁展示字 `"Newsreader"`；远程加载 Google Fonts，配对回退栈 `"Songti TC","PingFang TC",serif`。
- 断点：`max-width:959px` 收起右栏；`≥960px` 启用双栏。
- `assets/site.css` 是 `SITE_CSS` 的生成物，任何 CSS 改动只写在 `tools/build.py`。
- 不新增搜索、筛选、标签、深色模式。

## Review Focus

- 片段注入后图片路径必须以首页 URL 为基准 → `src="images/x"` 改写为 `src="trips/<slug>/images/x"`（`href` 同理），否则首页图片全裂。
- 没有 Tally 的行程 → 片段不得出现空的 `class="tally"`。
- 没有任何图片的行程 → 片段中不应残留 `images/` 前缀改写痕迹。
- 日期未知的行程 → 首页索引仍要出现，不能因分组键为空而崩溃。
- 旧构建产物缺 `body.html` → 增量构建必须重建，否则首页右侧永远 404。
- 窄屏 / 禁用 JS / `file://` 直开 → 每条索引仍是真实 `<a href="trips/<slug>/index.html">`，点击必须能正常跳转。

---

### Task 1: 日期补零

**Files:**
- Modify: `tools/build.py:302-305` (`format_dates`)
- Test: `tools/test_build.py:112-117` (`test_format_dates`)，以及 468、492、518、588 行的期望值

**Interfaces:**
- Consumes: 无
- Produces: `format_dates(start: date | None, end: date | None, fallback: str) -> str`，输出 `YYYY/MM/DD – YYYY/MM/DD`。

- [ ] **Step 1: 更新测试期望**

`test_format_dates` 改为：

```python
def test_format_dates(self):
    d = (date(2017, 4, 29), date(2017, 5, 15))
    self.assertEqual(build.format_dates(*d, fallback="x"),
                     "2017/04/29 – 2017/05/15")
    self.assertEqual(build.format_dates(*(date(2024, 9, 20), date(2024, 10, 8)),
                                        fallback="x"),
                     "2024/09/20 – 2024/10/08")
    self.assertEqual(build.format_dates(None, None, fallback="2017?!"),
                     "2017?!")
```

同时把下列断言里的旧格式换成补零格式：

- `test_trip_page_hero_and_links`（约 492 行）：`"2017/04/29 – 2017/05/15 · 18 天"`
- `test_index_cards_and_empty`（约 518 行）：`"2017/04/29 – 2017/05/15 · 18 天"`
- `test_build_scans_html_and_enex_together`（约 468 行）：`"2024/09/20 – 2024/10/08"`
- `test_explicit_mode_touches_only_named_note`（约 588 行）：`assertIn("2020/01/09", ...)`

- [ ] **Step 2: 运行测试确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestHelpers.test_format_dates -v`
Expected: FAIL，实际值仍是 `2017/4/29 – 2017/5/15`。

- [ ] **Step 3: 实现补零**

```python
def format_dates(start, end, fallback):
    if start is None or end is None:
        return fallback
    return (f"{start.year:04d}/{start.month:02d}/{start.day:02d} – "
            f"{end.year:04d}/{end.month:02d}/{end.day:02d}")
```

- [ ] **Step 4: 运行全部测试确认通过**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: 全部 PASS（Task 4-6 尚未改的渲染断言此时已按补零格式更新）。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "fix: zero-pad dates to yyyy/mm/dd – yyyy/mm/dd"
```

---

### Task 2: 正文片段渲染与路径改写

**Files:**
- Modify: `tools/build.py`（在 `render_trip_page` 之前新增函数；注意 `render_index` 在 `render_trip_page` 之后）
- Test: `tools/test_build.py`（`TestRender` 内新增）

**Interfaces:**
- Consumes: `Trip` dataclass（字段 `slug`）
- Produces: `render_body_fragment(trip: Trip, guide_html: str, tally_html: str | None) -> str`，返回无 `<html>`/`<head>` 的正文片段，资源路径以 `trips/<slug>/images/` 为前缀；Tally 结构为 `<section class="tally"><h2 class="sec-title">Tally 帳目</h2>…</section>`。

- [ ] **Step 1: 写失败测试**

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestRender.test_body_fragment_rewrites_resource_paths -v`
Expected: FAIL，`render_body_fragment` 不存在。

- [ ] **Step 3: 实现**

```python
_TALLY_BLOCK = ('<section class="tally"><h2 class="sec-title">Tally 帳目</h2>'
                "{}</section>")


def render_body_fragment(trip, guide_html, tally_html):
    frag = f'<div class="note">{guide_html}</div>'
    if tally_html is not None:
        frag += _TALLY_BLOCK.format(tally_html)
    return re.sub(r'\b(src|href)="images/',
                  rf'\1="trips/{trip.slug}/images/', frag)
```

- [ ] **Step 4: 运行确认通过**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestRender -v`
Expected: PASS（Task 1 已更新的渲染断言仍通过，因为 `render_trip_page` 未改）。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: render per-trip body fragments with rewritten paths"
```

---

### Task 3: 写出 body.html 并处理增量构建

**Files:**
- Modify: `tools/build.py:703-726` (`_render_trip`, `_stage`)、`tools/build.py:736-745`（增量判断）
- Test: `tools/test_build.py`（`TestBuild` 内新增）

**Interfaces:**
- Consumes: `render_body_fragment`（Task 2）
- Produces: `_render_trip(root, trip) -> tuple[list[tuple[str, bytes]], str, str]`，第三项为片段；`trips/<slug>/body.html` 落盘。

- [ ] **Step 1: 写失败测试**

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestBuild.test_build_writes_body_fragment tools.test_build.TestBuild.test_missing_body_fragment_forces_rebuild -v`
Expected: FAIL（未生成 `body.html`；删除后第二次运行仍是 unchanged）。

- [ ] **Step 3: 实现**

`_render_trip` 增加第三项返回值：

```python
    return (converted.files,
            render_trip_page(trip, guide, tally_html),
            render_body_fragment(trip, guide, tally_html))
```

`_stage` 落盘：

```python
            files, page, fragment = _render_trip(root, trip)
            ...
            (d / "index.html").write_text(page, encoding="utf-8", newline="\n")
            (d / "body.html").write_text(fragment, encoding="utf-8", newline="\n")
```

增量判断追加一条：

```python
        if (explicit or old is None or old.fingerprint != trip.fingerprint
                or not (root / "trips" / slug).is_dir()
                or not (root / "trips" / slug / "body.html").exists()):
```

- [ ] **Step 4: 运行全部测试**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: 全部 PASS，包括原有的“第二次运行不动页面”和 explicit 模式测试。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: emit body.html and rebuild trips missing the fragment"
```

---

### Task 4: 新视觉令牌与共享样式

**Files:**
- Modify: `tools/build.py:477-531` (`SITE_CSS`)
- Test: `tools/test_build.py:478-481` (`TestCss`)

**Interfaces:**
- Consumes: 无
- Produces: `SITE_CSS` 字符串，包含双栏 shell、索引、正文、Tally、独立页 hero 与浮动回顶全部规则。后续 Task 5/6 的渲染依赖这些选择器名。

- [ ] **Step 1: 更新/新增 CSS 测试**

```python
class TestCss(unittest.TestCase):
    def test_shared_design_tokens(self):
        for rule in ("--paper:#e9ece6", "--surface:#f6f7f3", "--ink:#14211c",
                     "--pine:#1b635c", "--clay:#a5502f"):
            self.assertIn(rule, build.SITE_CSS)

    def test_split_shell_layout(self):
        self.assertIn(".shell{display:grid;grid-template-columns:var(--rail) minmax(0,1fr)", build.SITE_CSS)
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
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestCss -v`
Expected: FAIL，旧令牌不含 `--pine` 等。

- [ ] **Step 3: 替换 `SITE_CSS`**

以 `docs/mockups/home-split.html` 的 `<style>` 为基准整体重写，并做以下适配（其余规则照抄样稿，含 `.year`、`.trip`、`.pane`、`.pane-head`、`.doc`、`.h-city`、`.h-spot`、`.h-tip`、表格、`.placeholder`）：

- 根令牌与样稿完全一致，另加 `--rail:304px`。
- 样稿的 `.shell/.rail/.pane/.pane-head/.doc` 等首页规则保留。
- 独立行程页规则（`header.hero`、`.hero-inner`、`.wrap`、`.note`、`.tally`、`.to-top`）新增：
  - `.hero{background:var(--surface);border-bottom:1px solid var(--rule);padding:34px 20px 26px}`；`.hero-inner{width:92%;max-width:1366px;margin:0 auto}`
  - `.back` 小字 `var(--muted)`，hover 转 `var(--pine)`
  - `.note{background:var(--surface);padding:28px 20px;margin:0 auto}`（无圆角、无阴影）
  - `.note table` 保持 `display:block;width:100%!important;overflow-x:auto;border-collapse:collapse;border-top:2px solid var(--ink)`；`.note td,.note th` 保留原选择器，边框改为 `border-bottom:1px solid var(--rule)`、无全框
  - `img.note-img{border-radius:3px;max-width:100%;height:auto}`
  - `.tally{max-width:1366px;margin:0 auto;padding:0 20px 96px;border-top:1px solid var(--rule)}`，`.tally .sec-title` 与 `.doc h3` 同款
  - `.to-top{position:fixed;right:20px;bottom:20px;z-index:3;padding:10px 16px;border-radius:999px;background:var(--pine);color:var(--surface);font-size:13px;box-shadow:0 2px 10px rgba(20,33,28,.18)}`
  - `.subtotal` 与 `.total-row` 改为线框区分（`border-top:1px solid var(--rule)` / 加粗），不使用灰色圆角块。
- `@media(min-width:960px)`：`.note{padding:40px max(6vw,40px)}`、`.hero{padding:48px 20px 34px}`、`.hero-inner{max-width:900px}`。
- 保留 `html{scroll-behavior:smooth}` 与 `@media(prefers-reduced-motion:reduce)`。

- [ ] **Step 4: 运行测试**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestCss -v`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "style: replace site styles with archive-book tokens"
```

---

### Task 5: 独立行程页换结构

**Files:**
- Modify: `tools/build.py:549-569` (`render_trip_page`)，新增 `FONT_LINKS` 常量
- Test: `tools/test_build.py`（`TestRender.test_trip_page_*`）

**Interfaces:**
- Consumes: `SITE_CSS` 中的 `.hero/.note/.tally/.to-top`
- Produces: `FONT_LINKS: str`（共享 `<link>` 片段）；`render_trip_page(trip, guide_html, tally_html) -> str`。

- [ ] **Step 1: 更新测试**

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestRender -v`
Expected: FAIL，缺少字体 link 与 `<section class="tally">`。

- [ ] **Step 3: 实现**

新增常量：

```python
FONT_LINKS = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
              '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
              '<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=Noto+Serif+TC:wght@400;600;700&display=swap" rel="stylesheet">')
```

`render_trip_page` 输出顺序：doctype/head（含 `FONT_LINKS`）→ `<header class="hero" id="top"><div class="hero-inner">` back + h1 + meta → `<main class="wrap"><div class="note">…</div>` → 可选 `<section class="tally"><h2 class="sec-title">Tally 帳目</h2>…</section>` → `<a class="to-top" href="#top">回到顶部 ↑</a></main>`。删除旧的 `.section-label` 与 `.to-top-row` 包装。

- [ ] **Step 4: 运行全部测试**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: restructure trip page with shared archive styling"
```

---

### Task 6: 双栏首页

**Files:**
- Modify: `tools/build.py:541-546`（新增 `index_year`）、`tools/build.py:572-595` (`render_index`)
- Test: `tools/test_build.py`（`TestRender.test_index_cards_and_empty`）

**Interfaces:**
- Consumes: `FONT_LINKS`（Task 5）、`index_order`、`format_dates`、`display_dates`
- Produces: `index_year(trip: Trip) -> int | None`；`render_index(trips: list[Trip]) -> str`，含 `.shell > aside.rail + main.pane`、真实链接、`data-slug/data-title/data-meta`、内联 JS。

- [ ] **Step 1: 更新测试**

```python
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
    self.assertIn('fetch("trips/" + slug + "/body.html")', h)
    self.assertIn("AbortController", h)
    self.assertIn("matchMedia(\"(min-width:960px)\")", h)
    self.assertIn("history.replaceState", h)
    self.assertIn('href="assets/site.css"', h)
    self.assertIn("<script>", h)
    self.assertIn("还没有行程", build.render_index([]))

def test_index_year_groups_by_end_year(self):
    t = trip("russia", start=date(2023, 12, 21), end=date(2024, 1, 2))
    self.assertEqual(build.index_year(t), 2024)
    self.assertIsNone(build.index_year(trip("x", dates_text="unknown")))
```

（最后那条 `self.assertIn('src="assets/site.js"'...) if False else None` 是笔误，落地时不要写；JS 直接内联在 `render_index` 的 `<script>` 里。）

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build.TestRender.test_index_split_layout_and_links -v`
Expected: FAIL，首页仍是 `.trip-card` 网格。

- [ ] **Step 3: 实现**

- `index_year`：`end.year if end else (start.year if start else None)`。
- `render_index` 结构照 `docs/mockups/home-split.html`：`<div class="shell"><aside class="rail">` 品牌（`h1 旅行攻略` + `N 篇`）→ 按 `index_order` 分年，年为 `None` 时标题 `未标日期` → 每条：

```html
<a class="trip" href="trips/SLUG/index.html" data-slug="SLUG"
   data-title="PLACE" data-meta="DATES · N 天">
  <span class="row1"><span class="name">PLACE</span><span class="days">N 天</span></span>
  <span class="dates">DATES</span>
</a>
```

（`days` 为空时省略 `.days` 内容；所有值 `html.escape`。）

- `<main class="pane" id="pane">`：`.pane-head` 内 `h2#ph-title`、`a.open#ph-open`（href=最新一篇）、`div.meta#ph-meta`（最新一篇）；`<div class="pane-body" id="pane-body"><p class="placeholder">选择左侧行程阅读。</p></div>`。空列表时不渲染 `.pane`，只给 `<p class="empty">还没有行程</p>`。
- 内联 `<script>`（无外链文件），要求：
  - `const wide = matchMedia("(min-width:960px)")`；点击 `.trip` 时仅当 `wide.matches` 才 `preventDefault()`，否则交给浏览器跳转。
  - `load(slug)`：`ctrl?.abort(); ctrl = new AbortController()`；先写骨架 `<div class="doc"><p class="placeholder">载入中…</p></div>`；`fetch("trips/" + slug + "/body.html", {signal: ctrl.signal}).then(r => { if (!r.ok) throw 0; return r.text(); }).then(t => { paneBody.innerHTML = '<article class="doc">' + t + '</article>'; })`；失败时写入 `<div class="placeholder">这篇行程暂时载入失败。<a href="trips/SLUG/index.html">在单独页面打开</a></div>`。
  - 成功后更新 `#ph-title`（`data-title`）、`#ph-meta`（`data-meta`）、`#ph-open.href`、`document.title`，给选中链接置 `aria-current="true"`、其余 `"false"`，`pane.scrollTop = 0`，`history.replaceState(null, "", "#" + slug)`。
  - 首屏：`const slug = location.hash.slice(1)`，命中则载入，否则取第一条；`hashchange` 时载入新 hash；`wide.addEventListener("change", ...)` 在切到宽屏时重建右栏。
  - 选中项首次 `scrollIntoView({block:"nearest"})`。
  - 无 JavaScript 时不执行任何上面的逻辑，左栏链接仍可跳转。

- [ ] **Step 4: 运行全部测试**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python -m unittest tools.test_build -v`
Expected: 全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add tools/build.py tools/test_build.py
git commit -m "feat: split-layout homepage with fetch-based pane"
```

---

### Task 7: 全量构建与实机验证

**Files:**
- 无源码改动（除非验证暴露问题）

**Interfaces:**
- Consumes: 前六个任务
- Produces: 可提交的生成产物 `index.html`、`assets/site.css`、各 `trips/<slug>/index.html` 与 `body.html`。

- [ ] **Step 1: 全量构建**

Run: `PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py`
Expected: 26 篇 `rebuilt`，`site.json` 中每个 slug 对应的 `trips/<slug>/body.html` 都存在。

- [ ] **Step 2: 检查产物**

Run: `ls trips/*/body.html | wc -l`
Expected: `26`。

- [ ] **Step 3: 浏览器验证**

在仓库根启动本地 HTTP 服务（例如 `python -m http.server 8000`），逐项确认：

- ≥960px：左栏无滚动条、右栏滚动；点击条目无整页刷新，URL 变为 `#slug`；首屏图片正常显示。
- 从 `#france-2024-09-20` 直接打开能选中法国；未知 hash 落到最新一篇。
- 快速连点不同条目，最终只显示最后点击的一篇。
- 把窗口缩到 <960px，右栏消失，点击条目进入独立行程页。
- 独立行程页：浮动"回到顶部"可点击、Tally 段无卡片阴影、表格为顶粗线 + 行下细线、金额为赭红。
- 断网（DevTools offline）加载字体失败时回退到系统衬线，排版不崩。
- 用 `file://` 直开 `index.html`：左栏链接可跳转（不要求注入）。

- [ ] **Step 4: 提交构建产物**

```bash
git add index.html assets/site.css site.json trips
git commit -m "build: regenerate site with split layout"
```

---

## Self-Review

- Spec 覆盖：body.html（Task 2/3）、路径改写（Task 2）、增量重建（Task 3）、令牌与版式（Task 4）、独立页换结构（Task 5）、双栏首页与 JS 行为（Task 6）、日期（Task 1）、字体（Task 5/6，`FONT_LINKS` 也用于 Task 6 的 `<head>`）、测试更新（各任务）、HTTP/file:// 约束（Task 6 真实链接 + Task 7 验证）。
- 类型一致：`render_body_fragment`、`_render_trip` 三元组、`index_year`、`FONT_LINKS` 在前后任务中命名一致。
- Review Focus 六项分别落到 Task 2（路径、无 tally、无图片）、Task 3（旧产物重建）、Task 6（未知日期分组、真实链接降级）。
- 非目标（搜索/筛选/标签/深色/城市目录）没有对应任务，符合 spec。