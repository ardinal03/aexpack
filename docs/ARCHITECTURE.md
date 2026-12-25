# AEXPack — Technical Architecture (v1.0.0)

## 1. Architectural Overview

**AEXPack** (`io.github.ardinal03.AEXPack`) is a layered Python 3 + GTK4/Libadwaita desktop application in the **AEX Ecosystem** that strictly separates **UI presentation (AEXDeck Dark-Slate Glass)**, **domain/audit services**, **unprivileged read-only backend adapters**, and a **narrowly scoped, fail-closed privileged helper** invoked via PolicyKit (`pkexec`).

```mermaid
flowchart TD
    UI["GTK4 / Libadwaita UI (AEXDeck Dark-Slate Glass + Gtk.Snapshot)"]
    VM["AEXPackWindow (NavigationSplitView + ThreadPool + Mutexes)"]
    DOM["Services: AuditService, SafetyEngine (apt-get -s), History, Settings, Monitor, Export"]
    SNAP_R["Snap Read Adapter (/run/snapd.socket + /proc + ~/snap + /var/snap)"]
    APT_R["APT Read Adapter (python3-apt + dpkg-query + /var/cache/apt/archives)"]
    FP_R["Optional Flatpak Read Adapter (flatpak CLI + ~/.var/app)"]
    TRASH["User-Space Actions (Gio.File.trash for ~/snap & ~/.var/app, user Flatpak)"]
    EXEC["PrivilegedClient (pkexec + integrity check + streaming JSON)"]
    HELPER["/usr/libexec/aexpack-helper (Sanitized Env + Allowlist + Fail-Closed Guards)"]
    SYS["System Targets: snapd CLI, apt-get/dpkg, flatpak, /var/lib/snapd/cache, /var/snap"]

    UI --> VM
    VM --> DOM
    DOM --> SNAP_R
    DOM --> APT_R
    DOM --> FP_R
    VM --> TRASH
    VM --> EXEC
    EXEC --> HELPER
    HELPER --> SYS
```

### Verified Host Capabilities (Ubuntu 26.04.1 LTS & CI Ubuntu 24.04 LTS)
- **GTK / Libadwaita**: `Gtk 4.22.4`, `Adw 1.9.1`, `python3-gi`, `python3-apt` natively available. **Zero `python3-gi-cairo` dependency** — custom visuals use pure GTK4 GPU `Gtk.Snapshot` (`Gsk.RoundedRect` + `Graphene.Rect`).
- **Unprivileged Read Access**:
  - `/run/snapd.socket` (`0666 root:root`) responds `200 OK` without root for `/v2/snaps?select=all`, `/v2/snapshots`, `/v2/connections`, `/v2/system-info`, and `/v2/find?select=refresh`.
  - `/proc/mounts` (Snap loop mounts) and `/proc/<pid>/{cgroup,cmdline}` (running Snap apps) are readable unprivileged.
  - `/var/snap` (`0755`) and `/var/cache/apt/archives` (`0755`) are readable unprivileged.
  - `python3-apt`, `dpkg-query`, and `apt-get -s` (simulation) run read-only without root.
- **Root-Only Directories (`0700 root:root`)**:
  - `/var/lib/snapd/cache` requires on-demand `aexpack-helper` (`probe_snap_cache`) via `pkexec` to measure and clean (preserving zero-prompt startup).
  - `/var/lib/snapd/snapshots` filesystem is `0700`, while metadata and sizes are read unprivileged via `GET /v2/snapshots`.

---

## 2. Repository & Module Layout

```text
AEXPack/
├── .github/workflows/ci.yml               # CI tests (xvfb + fatal-warnings) & tag .deb release
├── CHANGELOG.md                           # Clean v1.0.0 release notes
├── CONTRIBUTING.md                        # Dev setup & safety/i18n/UI rules
├── LICENSE                                # MIT License
├── README.md                              # AEX Ecosystem showcase & usage guide
├── SECURITY.md                            # Threat model & vulnerability disclosure
├── pyproject.toml
├── docs/
│   ├── CONTEXT.md
│   └── ARCHITECTURE.md
├── src/
│   └── aexpack/
│       ├── __init__.py                    # APP_ID (io.github.ardinal03.AEXPack), APP_VERSION (1.0.0)
│       ├── __main__.py                    # `python3 -m aexpack` entrypoint
│       ├── main.py                        # Adw.Application, shortcuts, --audit-json, --check-threshold
│       ├── i18n.py                        # GNU gettext loader (AEXPACK_LANG & settings override)
│       ├── utils/
│       │   └── formatting.py              # format_bytes & symlink-safe dir_size_safe
│       ├── models/
│       │   ├── package.py                 # PackageRecord, PackageKind, RevisionInfo, StorageBreakdown
│       │   ├── cleanup.py                 # CleanupCategory, CleanupItem, DryRunPlan, DiskPartitionInfo, AuditReport
│       │   └── update.py                  # UpdateItem
│       ├── backends/
│       │   ├── base.py                    # Abstract BackendAdapter
│       │   ├── snap_socket.py             # Pure-stdlib AF_UNIX HTTP client for /run/snapd.socket
│       │   ├── snap_backend.py            # Snap revisions, snapshots, orphan graph, loop mounts, running apps
│       │   ├── apt_backend.py             # python3-apt, autoremove, rc, cache, old kernels, held/broken
│       │   └── flatpak_backend.py         # Optional pluggable Flatpak adapter (LC_ALL=C)
│       ├── services/
│       │   ├── audit_service.py           # GTK-free coordinator + disk partition stats
│       │   ├── safety_engine.py           # Critical denylist, apt-get -s simulation, DryRunPlan builder
│       │   ├── trash_service.py           # Strict path validation + Gio.File.trash for ~/snap & ~/.var/app
│       │   ├── privileged_client.py       # Helper integrity verification, pkexec batching, live event stream
│       │   ├── history_service.py         # Persistent ~/.local/share/aexpack/history.json & stats
│       │   ├── settings_service.py        # Persistent ~/.config/aexpack/settings.json (theme, lang, monitor)
│       │   ├── monitor_service.py         # Optional systemd --user timer & GNOME desktop notifications
│       │   └── export_service.py          # AuditReport exporter to Markdown (.md) & JSON (.json)
│       ├── helper/
│       │   └── aexpack_helper.py          # Privileged root helper (/usr/libexec/aexpack-helper)
│       └── ui/
│           ├── helpers.py                 # Pango markup-safe Adw row/group builders (centralized)
│           ├── style.css                  # AEXDeck Dark-Slate Glass palette & semantic badges
│           ├── window.py                  # AEXPackWindow, NavigationSplitView, theme, actions, mutexes
│           ├── views/
│           │   ├── overview_view.py       # Metrics, disk partitions, storage bar, health, Top 5, retain
│           │   ├── cleanup_view.py        # Categorized audit, protected banner, folder inspect, Review badges
│           │   ├── packages_view.py       # Unified list, Manual/Apps filter, sorting, NavigationView
│           │   ├── package_detail.py      # Full breakdown, revisions, Running/Held banners, actions
│           │   ├── updates_view.py        # Snap/APT/Flatpak updates, APT refresh age, Running warnings
│           │   └── history_view.py        # All-time reclaimed stats & expandable run logs
│           └── widgets/
│               ├── storage_bar.py         # Pure GTK4 Gtk.Snapshot segmented bar & legend dots
│               ├── dry_run_dialog.py      # Itemized preview, collateral warnings, blocked items
│               ├── progress_dialog.py     # Animated pulse bar, spinner, elapsed timer, live log view
│               └── preferences_dialog.py  # Adw.PreferencesDialog (theme, language, timer, threshold, trash)
├── data/
│   ├── io.github.ardinal03.AEXPack.desktop.in
│   ├── io.github.ardinal03.AEXPack.metainfo.xml
│   ├── io.github.ardinal03.AEXPack.policy.in
│   └── icons/io.github.ardinal03.AEXPack.svg
├── po/
│   └── id.po                              # Complete Indonesian translation catalog (100% coverage)
├── debian/                                # Native Debian packaging metadata
├── scripts/
│   ├── run-dev.sh                         # Local dev launcher (auto-compiles po/locale/)
│   ├── compile-po.py                      # Pure-Python GNU gettext .po -> .mo compiler
│   └── build-deb.sh                       # Dependency-free dpkg-deb packager (strict 0755/0644)
└── tests/
    ├── test_snap_backend.py
    ├── test_apt_and_safety.py
    ├── test_phase2_features.py
    ├── test_v030_features.py
    └── test_hardening.py                  # Security, static audit, i18n coverage, XML, Gtk.Snapshot, fatal-warnings
```

---

## 3. Security & Privilege Architecture

### Defense-in-Depth Privilege Boundary
1. **Strict Helper Resolution (`privileged_client.py`)**:
   - When installed under `/usr/`, `AEXPACK_DEV_MODE` is ignored and ONLY `/usr/libexec/aexpack-helper` (non-symlink, owned by `root:root`, not group/world-writable) is executed via `pkexec`.
   - In local dev mode, the dev helper must be owned by the current user or root and must not be world-writable.
2. **Allowlisted, Fail-Closed Root Helper (`aexpack_helper.py`)**:
   - Reads JSON from `stdin` capped at **1 MiB** and **500 actions per batch**.
   - Runs all subprocesses with `stdin=subprocess.DEVNULL` and a minimal sanitized environment (`PATH=/usr/sbin:/usr/bin:/sbin:/bin`, `LC_ALL=C`, `HOME=/root`, stripping `LD_PRELOAD` and untrusted env vars).
   - Uses `--` end-of-options separators on every package/ref invocation and strict regex validation rejecting leading `-` and `..`.
   - Enforces the Critical Package Denylist independently of the UI (`apt_remove_packages`, `apt_purge_rc`, `snap_remove_package`).
   - Fail-closed state checks before destructive actions:
     - `snap_remove_revision`: queries `snap list --all` and refuses unless the target revision has `disabled` status.
     - `remove_orphan_system_snap_dir`: queries `snap list --all` (fails closed on error) and verifies non-symlink under `/var/snap/`.
     - `apt_purge_rc`: queries `dpkg-query` (fails closed on error) and refuses unless every package is strictly in `config-files` (`rc`) state.
     - `probe_snap_cache` & `snap_clean_cache`: refuse symlinks and only unlink regular files directly inside `/var/lib/snapd/cache`.
   - Uses non-interactive APT options (`DEBIAN_FRONTEND=noninteractive`, `-o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o Acquire::Retries=3`).
3. **Live Streaming Protocol**:
   - `aexpack-helper` streams newline-delimited JSON events (`progress`, `log`, `item_done`, `error`, `finished`) to `stdout`, rendered live in `ProgressDialog` with an animated pulse bar, spinner, and elapsed timer.

---

## 4. AEXDeck Visual Design System & UI Safety

- **Theme Tokens (`ui/style.css`)**:
  - Default **AEXDeck Dark Slate** (`Adw.ColorScheme.FORCE_DARK` + `.aex-dark-slate` class): `#0D1017` background with radial soft-blue ambient glow, `#111622` sidebar/headerbar, `rgba(21, 26, 36, 0.88)` cards with `#1F2A3E` rim border, `#38BDF8` → `#4F8CFF` accents, `#10B981` / `#F59E0B` / `#EF4444` semantic status pills, and `Ubuntu Mono` tabular numeric readouts.
  - Live **Follow GNOME System** option in `PreferencesDialog` (`Adw.ColorScheme.DEFAULT`).
- **Zero Cairo**: `StorageBar` uses `Gtk.Widget.do_snapshot` with `Gsk.RoundedRect` + `Graphene.Rect` (hardware-accelerated on Wayland, never requires `python3-gi-cairo`).
- **Centralized Pango Markup Safety (`ui/helpers.py`)**: Every `Adw.*Row` sets `set_use_markup(False)` before assigning titles/subtitles; `Adw.PreferencesGroup` and `Adw.AboutDialog` escape text via `GLib.markup_escape_text`. Enforced by static and `G_DEBUG=fatal-warnings` regression tests.
- **Concurrency & Lifecycle**: Background scans and privileged batches execute on a bounded `ThreadPoolExecutor` with all GTK mutations marshalled through `GLib.idle_add`, guarded by `_scan_running`, `_scan_queued`, `_op_running`, and `_closing`.

---

## 5. Testing, Packaging & CI

- **Test Suite (`unittest`)**: Run via `PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v`.
- **Native `.deb` Packaging**: `./scripts/build-deb.sh` compiles `po/id.po` via `scripts/compile-po.py`, stages all files with strict `0755`/`0644 root:root` permissions, and outputs `dist/aexpack_1.0.0_all.deb`.
- **CI/CD (`.github/workflows/ci.yml`)**: Runs byte-compilation, translation compilation, `xvfb-run` tests with `-W default`, `.deb` packaging on every push/PR, and publishes `.deb` release artifacts automatically on `v*` tags.
