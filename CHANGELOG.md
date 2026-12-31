# Changelog

All notable changes to **AEXPack** (AEX Ecosystem) are documented in this file.

## [1.0.0] - 2026-12-31

Initial public release of **AEXPack** — a native GTK4/Libadwaita package and storage maintenance deck for Ubuntu GNOME Wayland.

### Added
- **Native Ubuntu / Libadwaita App Center UI**:
  - **Follow System** default theme (plus native **Dark** and **Light** options), global HeaderBar Search (`Ctrl+F` / `Esc`), unified single-HeaderBar Package Detail view, and App Center-style sidebar with bottom **Rescan** and **Menu** rows.
  - **Overview Deck**: `4x1` / `2x2` KPI cards, `/` & `/home` disk partition cards, GPU-rendered `Gtk.Snapshot` segmented storage bars (zero Cairo dependency), Top 6 Largest Packages grid, Snap loop-mount & refresh health, held/broken APT alerts, and `Adw.SpinRow` `system refresh.retain` stepper.
  - **Packages Browser**: Underline category Tab Bar (`All / Apps / Snap / APT / Flatpak / Obsolete / Unused`), sort controls, and **Card Grid / Compact List** switcher.
  - Full English and Indonesian (`id`) gettext localization and GNOME keyboard shortcuts (`Ctrl+R/F/E/,/1..5/?`).
- **Snap, APT & Optional Flatpak Maintenance**:
  - Zero-prompt unprivileged startup reads via `/run/snapd.socket`, `python3-apt`, `dpkg-query`, and optional `flatpak` CLI, with one-click privileged `/var/lib/snapd/cache` inspection.
  - Detects disabled Snap revisions, saved snapshots, orphaned `~/snap` & `/var/snap` directories, unused base/content snaps, `/dev/loop` mounts, APT `autoremove` candidates, residual `rc` configs, `.deb` cache, old Linux kernels, and unused Flatpak runtimes.
- **Safe-by-Default Privilege Boundary**:
  - Read-only `apt-get -s` reverse-dependency guard blocking removal of critical system packages.
  - Fail-closed Polkit helper (`/usr/libexec/aexpack-helper`) with sanitized `PATH`, `1 MiB` payload limit, `--` separators, and Trash-first (`Gio.File.trash`) cleanup for orphaned user directories.
- **Headless CLI, History, Packaging & GitHub Showcase**:
  - `--audit-json`, `--check-threshold --threshold-mb N --notify`, reclaimed-space history (`history.json`), Markdown/JSON audit export, native `.deb` packaging (`scripts/build-deb.sh`), GitHub Actions CI/Pages/Release workflows (`SHA256SUMS.txt`), Dependabot, templates, and interactive GitHub Pages showcase (`site/`).

### Hardened
- Reset active Packages tab to **All** if the **Flatpak** tab hides after removing the last Flatpak package.
- Prevented `Adw.SpinRow` internal title-box lookup from matching label children and hardened responsive minimum widths down to `600px` with zero GTK/Libadwaita warnings.
- Expanded automated tests to enforce zero unused custom `aex-*` CSS classes and cover all 3 theme modes (`system`, `dark`, `light`), HeaderBar search, grid/list switching, and unified detail navigation under `G_DEBUG=fatal-warnings`.
