# 旅行攻略静态站点 — 设计文档

日期：2026-12-09
状态：待实现

## 1. 意图与原因

用户把每次旅行的攻略写在印象笔记（notebook "Traveling"），一篇笔记一个地方/一次旅行，标题为
`Itinerary&Tally(<place>, <dates>)`。想要：

- 每篇笔记生成一个统一外观的**静态 HTML 页面**，发布到 **GitHub Pages**（公开仓库）。
- 一个 `index.html` 索引列全部行程。
- 行前做攻略、生成页面；**旅途中用手机现查**，也支持电脑打开。
- 一个**可复用的 Claude Code skill**，让以后的新笔记按同一格式生成、commit、发布。

## 2. 目标 / 非目标 / 反目标

**目标**
- 印象笔记导出 **ENEX** → 生成统一页面 → 一个命令完成构建 + commit + push。
- 保留笔记原始内容顺序、段落、图片位置（用户明确要求"保留原样"）。
- 移动优先，桌面端同样好看（响应式加宽）。
- 图片全部保留（照片、地图截图、聊天截图都原样放）。

**非目标**
- 不重建笔记里的"表格"为真表格（该笔记 ENML 里根本没有 `table`，只有 `div` 段落）。
- 不做富文本编辑器、不做后端、不做数据库、不做搜索服务。
- 不解析 PDF、不使用 Evernote API/token、不抓取 lite.evernote.com。

**反目标（即使技术可行也算失败）**
- 页面需要 JS 框架或构建工具才能显示。
- 手机上一次要点很多次才能看到内容。
- 同一篇笔记每次导出得到不同外观。
- 仓库里混入私密内容或凭据（仓库公开）。

## 3. 约束

- 无构建步骤：产出纯 HTML/CSS，GitHub Pages 直接托管。
- 输入只有两种导出之一，本项目固定用 **ENEX**（HTML 导出携带约 1.6MB 随机类名 CSS/字体/SVG 冗余）。
- 公开仓库：不得提交 Evernote token、`cred.json`；`samples/` 试验内容不提交；
  `.enex` 原文可以提交（用户已确认，放 `notes/`）。
- 运行环境：Windows + bash + Python 3.14（`C:/Python314/python`），需 `PYTHONIOENCODING=utf-8`。
- 无 Playwright，无法自动截图；视觉确认由用户在浏览器完成。
- `gh` CLI 未安装，仓库远程需用户手动创建或提供地址。

## 4. 内容模型（已验证）

单篇 ENML 仅含标签 `a, b, br, div, li, ol, span, en-media, en-note`。结构为：

- **前缀标记的标题**：`▲` = 城市，`★` = 景点，`※` = 提示。
- **普通段落**：`<div>…</div>`。
- **图片**：`<en-media type="image/jpeg" hash="…"/>`。
- **Tally 段**：以 `<div><b><span style="font-size: 18px;">Tally</span></b></div>` 开头，到笔记末尾，是干净的尾部区块。

**关键发现**：`<resource>` 块里 base64 解码后字节的 MD5 == `en-media` 的 `hash`。这是把图片正确映射进正文的唯一可靠方式（该笔记里 hash 与资源顺序并不一致）。已在样例上 9/9 验证。

## 5. 页面布局（已由用户确认）

### 5.1 单页一条到底（方案 A）

- 顶部 hero：大标题（如 "Italy / Switzerland / Czech Republic"）+ 元信息（`2017/4/29 – 2017/5/15 · 18 天`）。
- 正文一张白色圆角卡片，按笔记原顺序渲染所有段落与图片。
- 卡片之后一个 `Expense` 小标签 + **Tally 卡片**（同样在页面末尾，滚动即可见）。
- 只有一个可分享链接，无需切换；打印和搜索都是单页。

### 5.2 样式皮肤

从笔记自身抽取的强调色 `#3697B3`（青）。变量化：

- 背景 `#f6f4ef`，卡片白，分隔线 `#e6e1d8`，正文 `#1d2126`，次要文字 `#6b7280`。
- 字体栈：`-apple-system, "Segoe UI", "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif`，`16px/1.75`。
- `▲` 城市标题：20px 粗体、强调色、上方 2px 分隔线。
- `★` 景点标题：17px 粗体。
- `※` 提示：暖色 callout（`#fbf6e9` 底、`#e0c879` 左边框、文字 `#8a6d3b`）。
- 图片：`display:block; width:100%; height:auto; border-radius:10px`，`loading="lazy"`。
- Tally：`Sub-Total` 行做成浅灰圆角条；`Total` 与 `Payment from LCC` 加大加粗；金额 `¥` 用红色 `#e03c1c`。
- 去掉 Evernote 默认黑 `color:rgb(38, 38, 38)` 噪声。

### 5.3 响应式断点（用户要求桌面加宽）

- `<720px`：单栏，卡片铺满，padding 20/18。
- `≥720px`：内容区 760px 居中。
- `≥960px`：内容区加宽至 **1080px**，卡片 padding 32/40，`h1` 28px，**图片最大 860px 居中**。
- 手机端体验完全不受影响。

## 6. 站点结构

```
/                       README.md             项目说明（怎么放 ENEX、怎么重建、站点地址）
/                       index.html            索引（按日期倒序）
/                       site.json             每篇的元数据清单（构建产物）
/italy-2017/index.html  每篇笔记一页
/italy-2017/images/01.jpg …                    该篇的图片
/assets/site.css        共享样式
/notes/*.enex           印象笔记导出原文（可提交，不参与托管）
```

- **每篇一个目录**，`slug` 由标题中的 place 生成：小写、`/` 与空格→`-`，
  **保留全部词**（`Italy/Switzerland/Czech Republic` → `italy-switzerland-czech-republic`）。
- 图片放在该篇目录的 `images/` 下，按 en-media 在正文中出现的顺序重命名为 `01.jpg, 02.jpg…`，
  以 MD5 匹配资源，保证 hash 与文件正确对应。
- **索引页**卡片：标题、日期、天数、封面图（取正文第一张图）、链接。

**标题解析**（括号内 `place, dateRange`）：

- 标题形如 `Itinerary&Tally(<place>, <dates>)`；括号内以**最后一个逗号**切分 place / dates。
- 日期解析容忍 `2017/4/29-2017/5/15`、`2017/4/29 – 2017/5/15`、`2017.4.29 - 2017.5.15`；
  无法解析则保留原字符串，不阻塞构建。
- 天数标签取笔记正文的 `TTL N天`（旅行天数，**可能不等于日期跨度**，以正文为准，
  如 2017/4/29–5/15 显示 18 天）；正文没有则用日期差 +1；都没有则不显示天数。

**我的决定**（实现者可直接执行）：slug 保留全部词；图片按正文出现顺序编号；封面取第一张；
索引排序：能解析日期的按结束日期倒序排在最前，解析不了日期的排在其后按标题字母序；
索引与各页日期统一显示为 `<起始日期> – <结束日期>` 原样格式。

**slug 冲突即报错**：两篇笔记算出同一个 slug，或 slug 撞上保留的顶层目录名
（`assets`、`notes`、`tools`、`docs`、`samples`、`.git`），视为配置错误——
列出冲突的笔记标题并退出，不覆盖、不静默改名。

## 7. 转换器行为

一个 Python 脚本（`tools/build.py`）完成 ENEX → 站点：

1. 解析 ENEX：反复取 `<note>`，每个取 `<title>`、`<content><![CDATA[ENML]]>`、`<resource>`。
   标题不匹配 `Itinerary&Tally(` 的 note 跳过并计数打印。
2. 每个 resource base64 解码 → 计算 MD5 → 建 `hash → bytes` 表。按 `<mime>` 决定扩展名
   （`image/jpeg` → `.jpg` 等），未知 `mime` 按 `bin` 处理。
3. 正文转换：
   - `<en-media … hash="H"/>` → `<img class="note-img" src="images/NN.ext" loading="lazy" alt="">`（NN 按出现顺序）。
     **hash 在资源表里找不到 → 直接报错退出**（列出 hash），不静默丢图。
   - 非图片 resource（PDF、音频等）→ 复制到 `images/` 并在原位输出一个下载链接，
     不当作正文图片。
   - `<br/>` → `<br>`；删除 `color:rgb(38, 38, 38);`。
   - 以 `▲/★/※` 开头的 `div` → `h-city/h-spot/h-tip`；其它标记（如样例里的 `♠︎`）
     保持普通段落，不猜测语义。
   - 若存在 Tally 标题，在其处切分：前面为 guide，后面为 tally，tally 追加为尾部卡片。
4. **Tally 缺失回退**：若找不到 Tally 标题，整篇都当 guide，不生成 Tally 卡片。
5. Tally 样式按内容匹配，不按金额硬编码：
   - 文本以 `Sub-Total` 开头的行 → 浅灰圆角条。
   - `Total` / `Payment from …` 开头的行 → 加大加粗。
   - 正文里的货币符号金额（`¥ $ € £ CHF ₩ Kč …`）→ 红色强调，不区分币种。
6. 输出该篇目录 `index.html` + `images/`，把该篇元数据写入根 `site.json`。
   **该篇目录先整个删除再写入**（只删这个 slug 目录），所以删掉的图片不会留下孤儿文件，
   重复运行结果字节一致。
7. 由 `site.json` **整体重建**根 `index.html`：不追加、不去重、重复运行结果一致；
   删除某篇时移除其目录与清单条目即可，索引自动消失。
8. **增量重建**（默认行为）：扫描 `notes/*.enex`，为每个文件算内容指纹（整文件字节的
   SHA-256），与 `site.json` 中该 slug 记录的指纹比对：
   - slug 在清单里、指纹相同 → **跳过**，该行程目录一个字节都不动。
   - slug 不在清单里，或指纹不同 → 重新生成该篇（删该 slug 目录再写）。
   - 清单里有、但 `notes/` 里已没有对应 `.enex` → 删该 slug 目录，并从清单移除。
   **首次运行 / 清单为空 → 全部生成**（bootstrap）。
   `site.json` 与根 `index.html` 每次运行都整体重写（很便宜、结果确定），这样排序、
   删除、新增都能收敛，但**未变化的行程页面不会被重写**。
   （也可显式传入一个或多个 `.enex` 路径，便于试验。）
   **显式传路径运行不做任何清理，也不重写根 `index.html`/`site.json`**——只强制生成指定的
   那几篇，不改动其它行程目录。
   **顺序**：先把本次要重建的页面生成到临时位置，全部成功后才动真实站点——替换这些 slug
   目录、删除过期 slug、写 `site.json`、重建索引放在最后。任一步出错（hash 找不到、
   slug 冲突等）直接退出，站点保持原样，不做半截更新。
   **判定依据是内容指纹，不是 git 状态**：git 状态只用于给用户汇总「新增/删除/改动了哪几篇」；
   同一文件重新导出但内容没变（或改了 mtime）不会被误重建。

**发布树位置**（用户已确认）：站点即仓库根目录，Pages 从 `main` 分支根发布。
`tools/`、`docs/` 一并提交（无害）；原始 `.enex` **允许提交**，放在 `notes/`
（便于日后重建/追溯）；`samples/`（试验性内容）与 `cred.json` 一律 `.gitignore`。

## 8. Skill

一个 Claude Code skill（`travel-guide`），把"放文件 → 说一句 → 自动更新 → 提交"整条流程封死。
用户的操作只剩三步：把 `.enex` 放进 `notes/`、删除或替换 `notes/` 里的 `.enex`、然后说
"帮我新增"/"帮我删除"（或"更新了 xx，帮我重建"）。

skill 的动作：

1. **读现状**：`git status --porcelain notes/` 与 `git diff --stat notes/`，判断哪些 `.enex`
   是新增（untracked）、修改（modified）、删除（deleted）。同时读 `site.json` 了解当前已生成的行程。
2. **增量重建**：调用 `tools/build.py`。脚本扫描 `notes/*.enex`，按内容指纹（`site.json`
   中记录的 SHA-256）只重建**新增或有改动**的行程；未改动的行程页面原样保留；删掉的 `.enex`
   对应的行程目录被清理。随后整体重写 `site.json` 与根 `index.html`（保证排序与增删收敛）。
   首次运行或清单为空时全部生成。
3. **展示**：用 `git status` 与 `git diff --stat` 汇总给用户看——新增了哪几篇、删掉哪几篇、
   改动了哪几篇、新增/删除多少图片；并说明本次实际重建了哪几篇（未改动的不重建）。
4. **提交**：用户确认后 `git add`（只加 `notes/`、行程目录、`site.json`、`index.html`、
   `assets/`）并 commit；push 需用户再次确认，且只在仓库已有 remote 时执行。

约束：
- ENEX 原文放 `notes/` 后可提交；`samples/`、`cred.json` 永不提交（`.gitignore` 兜底，`git add` 前再查一遍）。
- 不碰 Evernote token，不访问 api.evernote.com，不抓取 lite 页面。
- 新增/删除判断只依据 `notes/` 的 git 状态，不猜测用户意图；出现未知情况先问。

## 8.1 README.md

仓库根一个 `README.md`，给未来的自己（和人）看：

- 这个站是干什么的、线上地址（Pages 启用后补上）。
- 日常流程：在印象笔记写 → 导出 ENEX → 放进 `notes/` → 让 Claude 跑 `travel-guide` skill
  （或手动 `python tools/build.py`）→ 确认 → 提交。
- 删除/改名一篇怎么做。
- 本地预览方式：用 `python -m http.server` 打开根目录。
- 目录结构简表。

## 9. 验证

- 单篇样例（Italy 2017）生成后：9 张图全部正确落位（hash/顺序正确）、7 个城市标题、38 个景点标题、2 个提示、Tally 的 Sub-Total/Total/Payment 样式正确、无残留 `<en-media>`。
- 浏览器手动查看手机宽度与 ≥960px 桌面宽度。
- `index.html` 链接可点开对应页面。

## 10. 留给实现者的选择

- 索引页的确切视觉（沿用同一卡片皮肤即可）。
- 是否在 `index.html` 顶部也放同样的 hero。
- Git 提交信息格式。