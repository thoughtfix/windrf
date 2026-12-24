# Style, tests, licensing and pull requests

Part of the [vibecoder guide](../vibecoder_guide.md). Read it before writing code or docs, and again before opening a pull request.

## Style

**Code**

- Small files with one job, named for it. A docstring at the top saying what the file is for
- The standard library first. A new dependency needs a reason, a Debian package, and a line in `install.sh`
- A script that changes the system can be run twice and undone: use `install.sh`'s helpers (`apt_get`, `owns`,
  `set_line`, `add_line`, `join_groups`), which record what they change so `./install.sh remove PART` puts it back.
  When an upstream installer drops files no package owns, record those with `note files` (see `planes()`), and check
  the round trip on a clean system: snapshot the packages and `/etc /usr/local /lib/systemd /usr/bin`, add, remove,
  compare
- The window: plain JavaScript, no framework, no build step. The page is drawn by `h()` and `put()` in `app.js`
- Problems the user can act on raise `DeviceError` from `windrf/core`, worded for the user
- Comments say why, not what

**Words**, in docs, messages on screen and commit messages

- Plain words and short sentences. Say what something does, not how clever it is
- Keyboard characters only: no long dashes, curly quotes or other special characters
- The screen says what to do next when something is missing ("no board chosen. Plug in ... then windrf-backpack use")
- Never say that using a radio feature "is legal". Laws differ by place

## Tests

./run-tests             # every part
    ./run-tests fud core    # only these

- Every part has `tests/`, run with `unittest`. No hardware is needed: tests use fakes for serial ports, sockets and
  programs. Keep it that way
- `windrf/core/tests/test_layout.py` checks that every part has a README and tests, that links between documents work,
  and that the core API is documented. A missing doc fails the tests
- Hardware is tested by hand: `bin/windrf-radio-test`, and the list in [field-test.md](../field-test.md)
- All tests pass before a pull request

## Licensing and attribution

- WindRF is GPL-3.0 ([LICENSE](../LICENSE)). Contributions are under the same license
- Code taken from elsewhere must have a license that allows it in a GPL-3.0 program. Add its row to
  [credits.md](../credits.md) in the same commit, saying what was taken and where it went. Ideas and methods read in other
  projects get a row too
- Detection rules come from FUD-Firmware, and part of its signature table from SquachWatch-CYD by Talking Sasquach.
  Keep those credits
- **Language models.** You set your own rules for disclosing their use. We ask that you say in the pull request
  description when a model wrote or changed a significant part of the work, and which. Whatever wrote it, you are the
  author: you read it, tested it and stand behind it
- When using a model, ask it to update the documents in the guide's "Keep the documents true" table, and the guide itself, as part of the same change

## Pull requests

The repository is private for now, and is meant to become public after testing and review. Until then, work is by
people invited to it. The steps are the same either way, except that once it is public you will work from a fork.

1. Start from an up to date `main`, on a branch named for the change: `usb-gps`, `small-screen`
2. One topic per pull request. Unrelated fixes go in their own
3. Before opening it: `./run-tests` passes, the documents in the guide's "Keep the documents true" table are updated, and nothing private is in the
   diff (rule 6 in the guide). Search the diff for MAC addresses, network names, coordinates and home paths
4. Commit messages say what changed for the user, in plain words, like the ones in `git log`
5. Open it against `main` of thoughtfix/windrf, with this description:

```
What it does:
  ...
Why:
  ...
Hardware it was tested on:
  ...  (or "tests only")
Not tested:
  ...
Documents updated:
  ...
Language model used:
  ...  (or "none")
```

6. The owner reviews and merges. Do not push to `main` or tag releases

A model can do steps 1 to 5, using `git` and `gh pr create`, if the person asks it to.
