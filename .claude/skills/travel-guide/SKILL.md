---
name: travel-guide
description: Use when the user adds, updates, or removes Evernote travel .enex files in notes/ and asks to update the itinerary site ("帮我新增/删除/重建", "I exported a new trip"). Rebuilds only changed trips, summarizes, and commits.
---

# Travel guide site update

Turn changes to `notes/*.enex` into an incrementally rebuilt, committed static site.

## 1. Read state

Run `git status --porcelain notes/` and `git diff --stat notes/`. Classify each `.enex` as added (untracked), modified, or deleted. Read `site.json` to list the trips the site currently has. Never guess intent: if a file appears with an unexpected name or title, ask before acting.

## 2. Rebuild

Run a full incremental build:

```bash
PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py
```

If it exits non-zero, show the error and stop — do not commit. Use explicit-path mode (`tools/build.py <path>...`) only when the user asks to regenerate specific trips; it skips pruning and does not rewrite `site.json`/`index.html`.

## 3. Summarize

From the build output (`rebuilt` / `unchanged` / `removed` lines) plus git, report: trips added, removed, changed; images added or removed; and which slugs were actually rebuilt versus left unchanged.

## 4. Commit

After the user confirms, stage only `notes/`, the affected trip directories, `site.json`, `index.html`, and `assets/`. Re-check `git status` before adding and refuse to stage `samples/` or `cred.json`. Use a commit message that names the trips.

## 5. Push

Push only if `git remote` shows a remote **and** the user explicitly confirms a second time.

## Constraints

- Never touch Evernote tokens or APIs; never fetch lite.evernote.com.
- Never stage ignored paths (`samples/`, `cred.json`).
- Rebuilds are fingerprint-based: an unchanged `.enex` must remain byte-for-byte untouched.