# AGENTS.md — AEXPack (`io.github.ardinal03.AEXPack`)

Concise repository router and non-negotiable invariants for contributors and coding agents.

## Project Summary
- **App ID:** `io.github.ardinal03.AEXPack` (Ubuntu 24.04+ / GNOME Wayland)
- **Stack:** Python 3.11+ (zero pip dependencies), GTK4 + Libadwaita (`python3-gi`), `python3-apt`, `/run/snapd.socket`, optional `flatpak`, Polkit (`pkexec` + `/usr/libexec/aexpack-helper`).

## Non-Negotiable Invariants
1. **Zero-Prompt Startup:** Never invoke `pkexec` or `sudo` during launch or initial read-only storage audit. Only explicit user-triggered privileged actions (root `/var/lib/snapd/cache` scan or system cleanup) may invoke `/usr/libexec/aexpack-helper`.
2. **Fail-Closed Helper & Safety Engine:** Every APT removal must pass read-only `apt-get -s` reverse-dependency simulation and critical-package denylist checks. Keep helper arguments strictly allowlisted with `--` separators and sanitized `PATH`.
3. **Trash-First User Data:** Orphaned `~/snap` and `~/.var/app` directories must default to `Gio.File.trash` and never touch active application `.cache`.
4. **Native Ubuntu GTK4 Discipline:** Keep `G_DEBUG=fatal-warnings` tests green across `system`, `dark`, and `light` themes with zero unused custom `aex-*` CSS classes and zero Cairo dependency (`Gtk.Snapshot` only).
5. **100% i18n Parity:** Keep `po/id.po` in sync whenever user-visible UI strings change and verify with `scripts/compile-po.py`.

## Verification Commands
```bash
# Compile Python sources & gettext translations
/usr/bin/python3 -m compileall -q src tests scripts/compile-po.py
/usr/bin/python3 scripts/compile-po.py

# Unit, security, i18n, and GTK4 fatal-warnings tests
PYTHONPATH=src /usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v

# Build & inspect Ubuntu .deb package
./scripts/build-deb.sh
dpkg-deb --info dist/aexpack_*_all.deb
```

## Key Docs
- [docs/CONTEXT.md](docs/CONTEXT.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/NEXT_RELEASE.md](docs/NEXT_RELEASE.md)
- [SECURITY.md](SECURITY.md)
