# Changelog

All notable changes to **AEXPack** are documented in this file.

## [1.0.0] - 2026-12-25

Initial stable release of **AEXPack** — Local-First Package & Maintenance Deck for Ubuntu GNOME Wayland (AEX Ecosystem).

### Highlights
- **AEXDeck Dark-Slate Glass UI**: Native GTK4 + Libadwaita (`AdwNavigationSplitView`) with dark-slate surfaces (`#0D1017` / `#151A24` / `#1F2A3E`), `#38BDF8` → `#4F8CFF` accents, `Ubuntu Mono` metrics, GPU-rendered `Gtk.Snapshot` storage bars (zero Cairo dependency), live *Dark Slate / Follow System* theme switcher, and GNOME keyboard shortcuts (`Ctrl+R/F/E/,/1..5/?`).
- **Snap, APT & Optional Flatpak Maintenance**:
  - Snap disabled revisions (`refresh.retain` control), `/var/lib/snapd/cache` (on-demand privileged scan), saved snapshots, orphaned `~/snap` & `/var/snap` directories, unused base/runtime/content snaps, `/dev/loop` mounts, and running Snap detection.
  - APT unused dependencies (`autoremove`), residual configs (`rc`), `.deb` archive cache, old Linux kernels (retaining active + newest), held/broken `dpkg` detection, and Manual/Apps package filter.
  - Optional pluggable Flatpak adapter (unused runtimes, orphaned `~/.var/app`, updates) with zero overhead when Flatpak is not installed.
- **Safe-by-Default & Hardened Privilege Boundary**:
  - Zero-prompt startup, read-only `apt-get -s` reverse-dependency dry-run simulation with automatic collateral critical-package blocking, Trash-first orphaned user data cleanup with folder inspection, and live streaming progress output.
  - Fail-closed `/usr/libexec/aexpack-helper` with strict JSON allowlist, sanitized `PATH`, 1 MiB / 500-action caps, `--` option separators, disabled-revision & `rc`-only checks, and `/usr/` installation integrity enforcement.
- **History, Optional Monitoring, Export & Localization**:
  - Cumulative cleanup history & stats (`~/.local/share/aexpack/history.json`), Markdown/JSON report export, optional `systemd --user` threshold timer + GNOME notifications, 100%-covered English & Indonesian (`po/id.po`) localization, AppStream metadata, native `.deb` packager, and GitHub Actions CI/Release workflow.
