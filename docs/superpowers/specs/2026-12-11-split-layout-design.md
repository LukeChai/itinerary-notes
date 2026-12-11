# 双栏行程站设计

日期：2026-12-11　状态：待确认

## 意图

站点功能已经够用，问题在视觉和长文可用性。这次把首页改成 PC 双栏阅读器
（左侧年份索引 + 右侧正文），逐步统一整套视觉。手机端保持"列表 → 点进详情"，
不加载双栏逻辑。独立行程页与首页共用同一套样式，一起换新装。

样稿：`docs/mockups/home-split.html`（已确认视觉方向）。

## 目标

- 首页 PC ≥960px：左侧常驻行程索引，右侧就地展示选中行程，切换不整页刷新。
- 视觉统一为"旅行档案册"：冷灰绿纸面、松墨绿主色、赭红仅用于金额。
- 所有页面换字体：正文思源宋体 + 拉丁地名 Newsreader。
- 日期统一 `yyyy/mm/dd – yyyy/mm/dd`（补零、两端都带年份）。
- 手机端保持现有交互：首页列表，点击进入独立行程页。

## 非目标

- 不改构建输入格式（`.enex` / `.html` 解析逻辑不动）。
- 不引入搜索、筛选、标签。
- 行程页内的锚点目录（左栏按城市/日导航）留到下一轮。
- 不做深色模式。

## 方案

### 构建产物

每篇行程在 `trips/<slug>/` 下新增 `body.html`：仅正文片段，包含 `.note` 包装与
Tally 卡片，不含 `<head>`、头图、回顶。

片段内的资源路径必须改写为 `trips/<slug>/images/...`——片段注入根目录首页后，
相对路径以首页 URL 为基准解析。

`index.html` 与 `trips/<slug>/index.html` 照旧生成，保持可分享、可离线直开独立页。

增量构建：`body.html` 缺失的行程也要重建（现有"需要重建"判断要加这一条），
首次切换时跑一次全量构建即可。

### 首页结构

```
<aside class="rail"> 品牌 + 按年份分组的 <a class="trip" href="trips/<slug>/index.html">
<main class="pane">
  <div class="pane-head">sticky：行程名 / 日期 / 在单独页面打开</div>
  <div class="pane-body">注入目标</div>
```

- 每个条目始终是真实链接，JS 在 `matchMedia('(min-width:960px)')` 匹配时才
  `preventDefault` 并改为 fetch 注入；窄屏与禁用 JS 时自然退化为普通跳转。
- 注入流程：`fetch('trips/<slug>/body.html')` → `AbortController` 取消旧请求 →
  写入 `pane-body` → `history.replaceState` 同步 `#<slug>` → 页面滚回顶部。
- 首屏按 hash 选择行程，无 hash 时选最近一次。
- 加载中显示骨架条；失败时在右栏给出可点击的"在单独页面打开"兜底。
- 左栏选中项同步滚动进视野（`scrollIntoView({block:'nearest'})`，仅首次）。

### 布局与样式（`SITE_CSS`）

令牌：

- 纸面 `--paper:#e9ece6`，阅读面 `--surface:#f6f7f3`
- 墨 `--ink:#14211c`，次级 `--muted:#5d6b64`，弱 `--faint:#8a958e`
- 分隔 `--rule:#c8d0c6`，松绿 `--pine:#1b635c`，赭红 `--clay:#a5502f`（仅金额）

版式：`.shell{display:grid;grid-template-columns:304px minmax(0,1fr);height:100vh}`，
两栏各自滚动。左栏滚动条隐藏（`scrollbar-width:none` + `::-webkit-scrollbar{display:none}`），
仍可用滚轮。右栏滚动条保留细条。

正文段落 `max-width:46rem`；表格、图片、城市标题满宽，与 `.pane-head` 内边距对齐。

`<960px`：`.shell` 回到块级，`.pane` 不渲染，`.rail` 变为带分隔线的列表。

独立行程页：沿用 `.hero` 结构，配色字体与新令牌一致；`.note` 去掉卡片阴影，
改为无圆角纸面；表格改为顶粗线 + 行下细线；图片圆角 3px。

### 日期

`format_dates` 改为两位补零、两端完整年份：`2024/09/20 – 2024/10/08`。
失败时仍回退 `dates_text`。

## 约束

- 站点经 GitHub Pages 以 HTTP 提供，`fetch` 可用；但仍保留独立页，避免本地
  `file://` 直接双击时双栏失效。
- 字体来自 Google Fonts，需提供本地回退栈（`"Songti TC", "PingFang TC"` 等）。
- 现有测试（`tools/test_build.py`）要随之更新：新增 `body.html` 断言、
  日期格式断言、片段路径改写断言。

## 待你确认

1. 独立行程页保留"回到顶部"链接与 Tally 卡片分隔方式，仅换皮——还是顺带
   调整结构？
2. 字体通过 Google Fonts 远程加载可以接受吗（断网时回退系统衬线）？