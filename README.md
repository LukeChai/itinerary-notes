# 旅行攻略

把印象笔记（Evernote）导出的 `.enex` 行程笔记，生成一个统一外观的静态站点：
首页列出全部行程，每篇行程一页（正文 + 图片 + Tally 账目）。站点即仓库根目录，由 GitHub Pages 直接托管。

线上地址：启用 GitHub Pages 后补上（`https://<用户名>.github.io/itinerary-notes/`）。

## 日常流程

1. 在印象笔记里写好行程，标题格式为 `Itinerary&Tally(地点, 起-止日期)`，
   例如 `Itinerary&Tally(Italy/Switzerland/Czech Republic, 2017/4/29-2017/5/15)`。
2. 导出为 `.enex`，放进仓库的 `notes/` 目录。
3. 在 Claude Code 里说「帮我新增」/「更新了 xx，帮我重建」（会调用 `travel-guide` skill），
   或手动运行：

   ```bash
   PYTHONIOENCODING=utf-8 python tools/build.py
   ```

4. 看构建输出（`rebuilt` / `unchanged` / `removed`），本地确认页面，然后提交。

构建是增量的：以 `site.json` 里记录的源文件 SHA-256 指纹判断，未改动的行程不会重建。

## 删除或改名一篇

- 删除：从 `notes/` 删掉对应的 `.enex`，重新运行构建；对应行程目录会被清理，首页自动更新。
- 改名：用改好的 `.enex` 替换旧文件后重建；旧 slug 目录会被清理。

## 本地预览

在仓库根目录：

```bash
python -m http.server
```

然后打开 <http://localhost:8000>。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `notes/` | Evernote 导出的 `.enex` 原文（可提交） |
| `tools/build.py` | 生成脚本（仅 Python 标准库） |
| `tools/test_build.py` | 单元测试：`python -m unittest tools.test_build` |
| `trips/<slug>/index.html` | 每篇行程生成的页面，图片在 `trips/<slug>/images/` |
| `assets/site.css` | 全站样式 |
| `site.json` | 构建清单（行程元信息 + 内容指纹） |
| `index.html` | 首页 |
| `.claude/skills/travel-guide/` | 增量重建并提交的 skill |

`samples/`（试验内容）与 `cred.json` 一律不提交，已在 `.gitignore` 中忽略。