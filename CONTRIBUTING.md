# Contributing to AEXPack

Thank you for your interest in **AEXPack** (part of the **AEX Ecosystem**)!

## Local Development Setup

AEXPack runs directly on Ubuntu 24.04+ / 26.04+ system Python (no virtualenv needed because GTK4, Libadwaita, and `python3-apt` are native system bindings):

```bash
# Run the native GTK4/Libadwaita GUI in dev mode
./scripts/run-dev.sh

# Run in Bahasa Indonesia
AEXPACK_LANG=id ./scripts/run-dev.sh

# Run headless read-only JSON audit
./scripts/run-dev.sh --audit-json
```

## Verification Checklist (Required Before PRs)

```bash
# 1. Byte-compile all Python modules
/usr/bin/python3 -m compileall -q src tests scripts/compile-po.py

# 2. Compile gettext translations
/usr/bin/python3 scripts/compile-po.py

# 3. Run full test suite with strict ResourceWarning + GTK4 fatal-warnings checks
PYTHONPATH=src /usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v

# 4. Build and inspect native .deb package
./scripts/build-deb.sh && dpkg-deb --info dist/aexpack_*.deb
```

## Engineering & Safety Rules

- **Zero Cairo**: All custom visuals must use native GTK4 `Gtk.Snapshot` (`Gsk`/`Graphene`) — never `Gtk.DrawingArea` or `cairo`.
- **Pango Markup Safety**: Always create Libadwaita rows and groups via `src/aexpack/ui/helpers.py` (`make_action_row`, `make_expander_row`, `make_preferences_group`, etc.) so special characters (`&`, `<`, `>`) never trigger `Gtk-WARNING`.
- **No Arbitrary Shell Execution**: Never use `shell=True` or `os.system()`. Privileged actions must be explicitly allowlisted and fail-closed inside `src/aexpack/helper/aexpack_helper.py`.
- **100% i18n Coverage**: Wrap all user-facing strings in `_("...")` and keep `po/id.po` updated (enforced by unit tests).
- **Stay Focused**: AEXPack is an Installed Package & Maintenance Deck — do not add remote App Store browsing or risky active-app internal `.cache` cleaners.
