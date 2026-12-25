# Changelog

All notable changes to **AEXPack** are documented in this file.

## [Unreleased]

### Changed
- **Native Ubuntu / Libadwaita App Center UI Revamp**:
  - Switched default theme to **Follow System** (with native **Dark** & **Light** options in Preferences), deferring primary surfaces, buttons, dropdowns, dialogs, and banners to native Ubuntu Yaru / Libadwaita styling.
  - Replaced the page title bar with a **global HeaderBar SearchBar** (`Ctrl+F` to focus, `Esc` to clear) and unified **Package Detail** drill-down into a single HeaderBar (eliminating double stacked headerbars).
  - Rebuilt the sidebar with uniform `38px` items, consistent 1px Yaru outline icons, and bottom **Rescan** (with inline relative scan status) + **Menu** rows.
  - Upgraded **Overview** with strictly `4×1` / `2×2` interactive KPI cards (semantic colored symbolic icons), side-by-side disk partition cards, Top 6 Largest Packages 2-column card grid, and flush-right Ubuntu-style linked `- / +` steppers (`Adw.SpinRow`).
  - Upgraded **Packages** with a dedicated underline category Tab Bar (`All / Apps / Snap / APT / Flatpak / Obsolete / Unused`) cleanly separated from the count, sort, and **Card Grid / Compact List** control bar, plus a 4-column metadata info strip in **Package Detail**.

### Fixed & Hardened
- Reset active Packages tab cleanly to **All** if the **Flatpak** tab is hidden after removing the last Flatpak package.
- Prevented `Adw.SpinRow` internal title-box lookup from matching label children and hardened responsive minimum widths across all 5 views down to `600px` with zero GTK/Libadwaita warnings.
- Expanded automated hardening tests to enforce zero unused custom `aex-*` CSS classes and exercise all 3 native theme modes (`system`, `dark`, `light`), HeaderBar search, grid/list switching, and unified detail navigation under `G_DEBUG=fatal-warnings`.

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
