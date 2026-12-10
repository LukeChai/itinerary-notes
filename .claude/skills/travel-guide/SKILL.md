---
name: travel-guide
description: Use when the user adds, updates, or removes Evernote travel exports (.enex or newer .html + image folder) in notes/ and asks to update the itinerary site ("帮我新增/删除/重建", "I exported a new trip"). Rebuilds only changed trips, summarizes, and commits.
---

# Travel guide site update

Turn changes to `notes/` into an incrementally rebuilt, committed static site. Two source formats are supported: `.enex`, and the `.html` export newer Evernote clients produce.

## 1. Read state

Run `git status --porcelain notes/` and `git diff --stat notes/`. Classify each source as added (untracked), modified, or deleted, and note whether it is a `.enex` file or an `.html` plus its same-named image folder. Read `site.json` to list the trips the site currently has. Never guess intent: if a file appears with an unexpected name or title, ask before acting.

## 2. Rebuild

Run a full incremental build:

```bash
PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py
```

If it exits non-zero, show the error and stop — do not commit. Use explicit-path mode (`tools/build.py <path>...`) only when the user asks to regenerate specific trips; it skips pruning and does not rewrite `site.json`/`index.html`.

## 3. Summarize

From the build output (`rebuilt` / `unchanged` / `removed` lines) plus git, report: trips added, removed, changed; images added or removed; and which slugs were actually rebuilt versus left unchanged.

## 4. Commit

After the user confirms, stage only `notes/`, the affected trip directories, `site.json`, `index.html`, and `assets/`. HTML exports are normalized in place during the build (image `src` rewritten, remote images downloaded into the same-named folder), so expect the tracked `.html` and its folder to show as modified even if the note content did not change. Re-check `git status` before adding and refuse to stage `samples/` or `cred.json`. Use a commit message that names the trips.

## 5. Push

Push only if `git remote` shows a remote **and** the user explicitly confirms a second time.

## HTML export layout

- The note title is the **file name** (the HTML itself has no note title), e.g. `Itinerary&Tally(France, 20240920-20241008).html`. Dates may be written compactly (`20240920-20241008`).
- Images live in a folder with the same base name as the HTML. If the user exported multiple notes into one `YinXiangBiJi.notes_files/` folder, ask them to rename/split it per note before building.
- Rebuilding rewrites each `<img src>` to `<note-name>/<file>` and, for remote links, downloads the image once into that folder. This is idempotent: a second build with no export changes stays `unchanged`.

## Constraints

- Never touch Evernote tokens or APIs; never fetch lite.evernote.com. (Downloading image URLs that are already embedded in an exported HTML is expected and fine.)
- Never stage ignored paths (`samples/`, `cred.json`).
- Rebuilds are fingerprint-based: an untouched source must stay `unchanged`. HTML fingerprints cover the normalized file plus its image files.