# 旅行攻略

把印象笔记（Evernote）导出的 `.enex` 或 `.html` 行程笔记，生成一个统一外观的静态站点：
首页列出全部行程，每篇行程一页（正文 + 图片 + Tally 账目）。站点即仓库根目录，由 GitHub Pages 直接托管。

线上地址：启用 GitHub Pages 后补上（`https://<用户名>.github.io/itinerary-notes/`）。

## 日常流程

1. 在印象笔记里写好行程，标题格式为 `Itinerary&Tally(地点, 起-止日期)`，
   例如 `Itinerary&Tally(Italy/Switzerland/Czech Republic, 2017/4/29-2017/5/15)`。

   中文地点名要能生成英文 URL，就在地点和日期之间再加一个英文名（逗号分隔）；
   页面上仍显示中文地点：

   ```
   Itinerary&Tally(九寨沟, Jiuzhaigou, 2023/9/30-2023/10/6)
   Itinerary&Tally(长沙郴州, Changsha-Chenzhou, 2023/9/2-2023/9/5)
   ```

   生成的目录是 `trips/<英文名>-<起始日期>/`，如 `trips/jiuzhaigou-2023-09-30/`。
   同一地点去多次，URL 靠日期区分，不会撞名。
   标题没有英文名、地点又不是纯英文时，构建会报错并提示补英文名。
   地点和日期之间漏写逗号（用空格分隔）也能解析。
2. 导出后放进仓库的 `notes/` 目录，两种格式都支持：
   - 旧的 `.enex`：直接放进去即可。
   - 新版印象笔记只能导出 HTML：把 `.html` **连同它的同名图片文件夹**一起放进
     `notes/`（导出时图片默认落在 `YinXiangBiJi.notes_files/`，手动把文件夹改成
     和 HTML 同名，如 `Itinerary&Tally(France, 20240920-20241008)/`）。

     HTML 里没有笔记名，标题从**文件名**解析（日期可写成连写的 `20240920-20241008`）。
     图片引用路径由构建自动修正成真实文件夹名——构建会就地改写这份 HTML，
     所以本地双击打开导出文件也能正常显示图片。

     图片若是远程链接（`public.www.evernote.com/...`），构建会一次性下载到同名
     文件夹并存进仓库，之后离线也能重建；引用的本地图片找不到会直接报错。
3. 在 Claude Code 里说「帮我新增」/「更新了 xx，帮我重建」（会调用 `travel-guide` skill），
   或手动运行：

   ```bash
   PYTHONIOENCODING=utf-8 python tools/build.py
   ```

4. 看构建输出（`rebuilt` / `unchanged` / `removed`），本地确认页面，然后提交。

构建是增量的：以 `site.json` 里记录的源文件 SHA-256 指纹判断，未改动的行程不会重建。

笔记末尾的 `Check list` / `Checklist` 行李清单不会生成到页面上（连同其后内容一起省略；
若清单后面还有 `Address` / `Tally` 段则保留）。

## 删除或改名一篇

- 删除：从 `notes/` 删掉对应的源文件（`.enex`；如果是 HTML，连同同名图片文件夹一起删），
  重新运行构建；对应行程目录会被清理，首页自动更新。
- 改名：用改好的源文件替换旧文件后重建；旧 slug 目录会被清理。

## 本地预览

在仓库根目录：

```bash
python -m http.server
```

然后打开 <http://localhost:8000>。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `notes/` | Evernote 导出的原文：`.enex`，或新版 `.html` + 同名图片文件夹（可提交） |
| `tools/build.py` | 生成脚本（仅 Python 标准库） |
| `tools/test_build.py` | 单元测试：`python -m unittest tools.test_build` |
| `trips/<slug>/index.html` | 每篇行程生成的页面，图片在 `trips/<slug>/images/` |
| `assets/site.css` | 全站样式 |
| `site.json` | 构建清单（行程元信息 + 内容指纹） |
| `index.html` | 首页 |
| `.claude/skills/travel-guide/` | 增量重建并提交的 skill |

`samples/`（试验内容）与 `cred.json` 一律不提交，已在 `.gitignore` 中忽略。