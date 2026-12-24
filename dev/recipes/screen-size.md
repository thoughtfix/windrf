# Recipe: Another screen size or kind of screen

Part of the [vibecoder guide](../../vibecoder_guide.md).

Example: a 640x480 touchscreen.

- Read: design goal 1 in the guide, `windrf/home/web/style.css` (sizes are in pixels, set for 853x480), the top of `app.js` (the
  rail of icons, the status bar, `PAGES`), and how `cli.py` opens Chromium
- Change: prefer CSS rules for the smaller size (a `@media` query, or a setting in Settings) in `style.css` over a second
  copy of the pages. Touch needs bigger targets and no hover-only controls, and must leave keyboard use as it is.
  Touch is done: the `any-pointer: coarse` block at the end of `style.css`, tested on the PocketTerm35. Hover effects go
  inside `@media (hover: hover)`. Every key has a button too (Back for Esc); keep it that way
- Text: messages name the machine with `machine()` in `app.js`, never "the uConsole"
- Also: the terminal screen, `windrf/fud/tui.py`, sizes itself to the terminal. Check it at the new size
- Docs: home README, FEATURES.md (design goals, typical setups), the guide's design goals
