# Itinerary notes site

Static site generated from Evernote travel exports in `notes/`. Build with
`PYTHONIOENCODING=utf-8 C:/Python314/python tools/build.py`. See the
`travel-guide` skill for the add/update/remove workflow.

## Design skills: who decides what

Two design skills are installed. They overlap on color, typography, and style
direction, so follow this split to avoid them fighting for control.

- `frontend-design` — **owns the visual direction.** Use it when shaping a
  page's look: palette concept, type choice, layout, copy. It is the
  anti-template authority; its brief-first, avoid-the-AI-defaults guidance
  wins.
- `ui-ux-pro-max` — **query tool only.** Do not let it pick the overall style.
  Invoke it for concrete lookups: a specific palette or font pairing, and the
  pre-delivery checklist (contrast 4.5:1, 44x44 touch targets, reduced-motion,
  keyboard focus, alt text). Needs Python 3; run `scripts/search.py` from its
  skill directory.

When both could apply: `frontend-design` sets the direction, `ui-ux-pro-max`
supplies numbers and checks against it. The other skills in that plugin
(`ui-styling`, `design`, `design-system`, `brand`, `banner-design`, `slides`)
are not used for this project.